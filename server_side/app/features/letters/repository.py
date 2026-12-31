"""Database queries of the `letters` feature (ARCHITECTURE §5).

The functions take the session of the caller and never commit (RULES §4.2).
Every read for a user has the user id in the query, so a letter of another user
is never even loaded (API_DESIGN §2.3).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, func, not_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.key_rotation import FoundFile, OldFile, RowWithFile, find_window_end
from app.features.letters.constants import (
    LONGEST_UPLOAD_DURATION,
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
)
from app.features.letters.models import Letter, LetterExplanation, LetterPage

# The date of the user counts before the one of the AI (PRD E-07).
_EFFECTIVE_DEADLINE: Final = func.coalesce(
    Letter.user_deadline, Letter.extracted_deadline
)


@dataclass(frozen=True, kw_only=True)
class NewLetterPage:
    """One file of a new letter, before it is stored."""

    storage_path: str
    file_key_version: int
    content_type: LetterPageContentType


@dataclass(frozen=True, kw_only=True)
class ExplanationWithLetterFacts:
    """The explanation of a letter with two facts that the letter itself has.

    Attributes:
        explanation: The row with its encrypted values.
        effective_deadline: The date of the user, else the one of the AI.
        reply_needed: Whether the letter wants a reply.
    """

    explanation: LetterExplanation = field(repr=False)
    effective_deadline: date | None
    reply_needed: bool | None


async def add_uploaded_letter(
    database_session: AsyncSession, user_id: UUID, upload_key: UUID
) -> UUID | None:
    """Insert a letter that waits for the background work.

    The unique index decides about the key. When another request is saving the
    same key at this moment, the insert waits for its transaction. It raises no
    error for a taken key, because an error text of Postgres shows the key.

    Args:
        database_session: The session of the current request.
        user_id: The user who uploads.
        upload_key: The key of the upload.

    Returns:
        The id of the new letter, or `None` when this user already has a letter
        with this key.
    """
    return await _add_letter_with_key(
        database_session,
        user_id=user_id,
        upload_key=upload_key,
        letter_kind=LetterKind.UPLOADED,
        processing_status=LetterProcessingStatus.QUEUED,
    )


async def add_composed_letter(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    upload_key: UUID,
    authority_id: UUID,
) -> UUID | None:
    """Insert a letter that the user writes from a case. It is ready at once.

    The column `upload_key` holds the key of this request too, so one key of a
    user gives only one letter of any kind. `files_stored_at` stays empty: the
    letter has no files.

    Args:
        database_session: The session of the current request.
        user_id: The user who writes the letter.
        upload_key: The key of the request.
        authority_id: The authority of the case.

    Returns:
        The id of the new letter, or `None` when this user already has a letter
        with this key.
    """
    return await _add_letter_with_key(
        database_session,
        user_id=user_id,
        upload_key=upload_key,
        letter_kind=LetterKind.COMPOSED,
        processing_status=LetterProcessingStatus.READY,
        authority_id=authority_id,
    )


async def _add_letter_with_key(
    database_session: AsyncSession, **column_values: object
) -> UUID | None:
    return await database_session.scalar(
        insert(Letter)
        .values(**column_values)
        .on_conflict_do_nothing(
            index_elements=[Letter.user_id, Letter.upload_key],
            index_where=Letter.upload_key.is_not(None),
        )
        .returning(Letter.id)
    )


async def find_letter_with_upload_key(
    database_session: AsyncSession, user_id: UUID, upload_key: UUID
) -> tuple[Letter, bool] | None:
    """Load the letter of this user that has this upload key.

    Args:
        database_session: The session of the current request.
        user_id: The user who uploads.
        upload_key: The key of the upload.

    Returns:
        The letter, and whether it is older than the longest possible upload.
        `None` when this user has no letter with this key.
    """
    result = await database_session.execute(
        select(Letter, _is_older_than_longest_upload())
        .where(Letter.user_id == user_id, Letter.upload_key == upload_key)
        .execution_options(populate_existing=True)
    )
    row = result.one_or_none()
    return None if row is None else (row[0], row[1])


async def release_key_of_dead_upload(
    database_session: AsyncSession, user_id: UUID, upload_key: UUID
) -> None:
    """Take the key from a letter whose upload can no longer be running.

    The conditions are in the UPDATE itself. Of two requests at the same
    moment, the second one waits and then finds no key any more. A composed
    letter has no files either, but it is complete and keeps its key.

    Args:
        database_session: The session of the current request.
        user_id: The user who uploads.
        upload_key: The key of the upload.
    """
    await database_session.execute(
        update(Letter)
        .where(
            Letter.user_id == user_id,
            Letter.upload_key == upload_key,
            Letter.letter_kind == LetterKind.UPLOADED,
            Letter.files_stored_at.is_(None),
            _is_older_than_longest_upload(),
        )
        .values(upload_key=None)
        .execution_options(synchronize_session=False)
    )


async def release_upload_key(database_session: AsyncSession, letter_id: UUID) -> None:
    """Take the key from a letter, so a new upload can use it.

    Args:
        database_session: The session of the caller.
        letter_id: The letter. An unknown id changes nothing.
    """
    await database_session.execute(
        update(Letter)
        .where(Letter.id == letter_id)
        .values(upload_key=None)
        .execution_options(synchronize_session=False)
    )


async def set_files_stored(
    database_session: AsyncSession, letter_id: UUID, upload_key: UUID
) -> Letter | None:
    """Save that all files of a letter are stored, when it still has its key.

    Args:
        database_session: The session of the current request.
        letter_id: The letter.
        upload_key: The key of the upload.

    Returns:
        The letter after the change. `None` when the letter was deleted, or
        when a new upload has taken over its key.
    """
    return await database_session.scalar(
        update(Letter)
        .where(Letter.id == letter_id, Letter.upload_key == upload_key)
        .values(files_stored_at=func.now())
        .returning(Letter)
        .execution_options(synchronize_session=False, populate_existing=True)
    )


def _is_older_than_longest_upload() -> ColumnElement[bool]:
    # The database set `created_at`, so its own clock measures the age.
    return Letter.created_at < func.now() - LONGEST_UPLOAD_DURATION


async def add_letter_pages(
    database_session: AsyncSession, letter_id: UUID, new_pages: Sequence[NewLetterPage]
) -> None:
    """Insert the pages of a new letter. The first one gets the number 1.

    Args:
        database_session: The session of the current request.
        letter_id: The letter.
        new_pages: The files in the order of the upload.
    """
    database_session.add_all(
        LetterPage(
            letter_id=letter_id,
            page_number=page_number,
            storage_path=new_page.storage_path,
            file_key_version=new_page.file_key_version,
            content_type=new_page.content_type,
        )
        for page_number, new_page in enumerate(new_pages, start=1)
    )
    await database_session.flush()


async def delete_letter(database_session: AsyncSession, letter_id: UUID) -> None:
    """Delete a letter. The database deletes its pages with it.

    Args:
        database_session: The session of the caller.
        letter_id: The letter. An unknown id changes nothing.
    """
    await database_session.execute(delete(Letter).where(Letter.id == letter_id))


async def lock_letters_for_deletion(
    database_session: AsyncSession, user_id: UUID, letter_id: UUID | None = None
) -> list[UUID]:
    """Lock letters of this user that the caller will delete.

    After the lock, nobody can save anything for these letters any more: also a
    new row that only refers to a letter waits.

    Args:
        database_session: The session that also deletes the letters.
        user_id: The user who must own the letters.
        letter_id: Only this letter. `None` locks all letters of the user.

    Returns:
        The locked letters. A letter of another user is never in it.
    """
    statement = (
        select(Letter.id)
        .where(Letter.user_id == user_id)
        # Always the same order, so two transactions never wait for each other.
        .order_by(Letter.id)
        .with_for_update()
    )
    if letter_id is not None:
        statement = statement.where(Letter.id == letter_id)
    return list(await database_session.scalars(statement))


async def list_page_paths(
    database_session: AsyncSession, letter_ids: Sequence[UUID]
) -> list[str]:
    """Read where the page files of several letters are.

    Args:
        database_session: The session that holds the lock on the letters.
        letter_ids: The letters. The caller has checked their owner.

    Returns:
        The paths in the bucket `letters`.
    """
    storage_paths = await database_session.scalars(
        select(LetterPage.storage_path).where(LetterPage.letter_id.in_(letter_ids))
    )
    return list(storage_paths)


async def delete_letters(
    database_session: AsyncSession, letter_ids: Sequence[UUID]
) -> None:
    """Delete letters. The database deletes everything that belongs to them.

    The record of the transaction stays without its letter (DATA_MODEL §4).

    Args:
        database_session: The session that holds the lock on the letters.
        letter_ids: The letters. The caller has checked their owner.
    """
    await database_session.execute(
        delete(Letter)
        .where(Letter.id.in_(letter_ids))
        .execution_options(synchronize_session=False)
    )


async def find_letter_of_user(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> Letter | None:
    """Load one letter of this user.

    Args:
        database_session: The session of the current request.
        letter_id: The letter.
        user_id: The user who asks.

    Returns:
        The letter as the database has it now, or `None` when this user has no
        letter with this id.
    """
    # The session may still hold an older copy of the row.
    return await database_session.scalar(
        select(Letter)
        .where(Letter.id == letter_id, Letter.user_id == user_id)
        .execution_options(populate_existing=True)
    )


async def find_processing_status_of_user(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> str | None:
    """Read only the status of one letter of this user.

    Args:
        database_session: The session of the caller.
        letter_id: The letter.
        user_id: The user who asks.

    Returns:
        The status, or `None` when this user has no letter with this id.
    """
    return await database_session.scalar(
        select(Letter.processing_status).where(
            Letter.id == letter_id, Letter.user_id == user_id
        )
    )


async def lock_letter_of_user(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> str | None:
    """Lock one letter of this user and read its status.

    The lock lasts until the caller's transaction ends. A second caller and the
    deletion of the letter wait for it. A new row that only refers to the letter
    does not wait.

    Args:
        database_session: The session of the caller.
        letter_id: The letter.
        user_id: The user who must own the letter.

    Returns:
        The status after the wait, or `None` when this user has no letter with
        this id.
    """
    return await database_session.scalar(
        select(Letter.processing_status)
        .where(Letter.id == letter_id, Letter.user_id == user_id)
        # `FOR NO KEY UPDATE`
        .with_for_update(key_share=True)
    )


async def has_letter_text(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> bool:
    """Tell whether one letter of this user has the text of its pages.

    Args:
        database_session: The session of the caller.
        letter_id: The letter.
        user_id: The user who must own the letter.

    Returns:
        False also for a letter of another user. The text itself is not loaded.
    """
    found_id = await database_session.scalar(
        select(Letter.id).where(
            Letter.id == letter_id,
            Letter.user_id == user_id,
            Letter.extracted_text_encrypted.is_not(None),
        )
    )
    return found_id is not None


async def find_letter_with_source_references(
    database_session: AsyncSession, letter_id: UUID
) -> tuple[Letter, list[dict[str, Any]]] | None:
    """Load a letter and the sources of its explanation for the worker.

    There is no user in the query: the worker knows only the id of a row whose
    owner was checked when it was saved. Never call it for a request.

    Args:
        database_session: The session of the worker.
        letter_id: The letter.

    Returns:
        The letter and its `source_references`, or `None` when it is gone. The
        list is empty for a letter without an explanation.
    """
    result = await database_session.execute(
        select(Letter, LetterExplanation.source_references)
        .outerjoin(LetterExplanation, LetterExplanation.letter_id == Letter.id)
        .where(Letter.id == letter_id)
    )
    row = result.one_or_none()
    return None if row is None else (row[0], row[1] or [])


async def find_explanation_of_user(
    database_session: AsyncSession, letter_id: UUID, user_id: UUID
) -> ExplanationWithLetterFacts | None:
    """Load the explanation of one letter of this user.

    One query checks both ids and reads both tables, so the values fit.

    Args:
        database_session: The session of the caller.
        letter_id: The letter.
        user_id: The user who must own the letter.

    Returns:
        The explanation, still encrypted, or `None` when the letter has none or
        belongs to another user.
    """
    result = await database_session.execute(
        select(LetterExplanation, _EFFECTIVE_DEADLINE, Letter.reply_needed)
        .join(Letter, Letter.id == LetterExplanation.letter_id)
        .where(Letter.id == letter_id, Letter.user_id == user_id)
    )
    row = result.one_or_none()
    if row is None:
        return None
    return ExplanationWithLetterFacts(
        explanation=row[0], effective_deadline=row[1], reply_needed=row[2]
    )


async def set_user_deadline_of_ready_letter(
    database_session: AsyncSession,
    *,
    letter_id: UUID,
    user_id: UUID,
    user_deadline: date | None,
) -> bool:
    """Set the deadline of the user, but only in a ready letter of this user.

    The conditions are in the UPDATE itself. So a letter whose work starts
    again at the same moment is never changed.

    Args:
        database_session: The session of the current request.
        letter_id: The letter.
        user_id: The user who asks.
        user_deadline: The new date, or `None` to remove it.

    Returns:
        `True` when the letter was changed.
    """
    changed_letter_id = await database_session.scalar(
        update(Letter)
        .where(
            Letter.id == letter_id,
            Letter.user_id == user_id,
            Letter.processing_status == LetterProcessingStatus.READY,
        )
        .values(user_deadline=user_deadline)
        .returning(Letter.id)
        .execution_options(synchronize_session=False)
    )
    return changed_letter_id is not None


async def list_locked_deadlines_after(
    database_session: AsyncSession, user_id: UUID, day: date
) -> dict[UUID, date]:
    """Read the valid deadlines of a user after one day and keep these letters.

    The lock only stops a deletion, because a reminder of a letter that is gone
    would be refused. A normal change of a letter does not wait for it.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        day: Only deadlines after this day count.

    Returns:
        The valid deadline of each letter, by the letter id.
    """
    result = await database_session.execute(
        select(Letter.id, _EFFECTIVE_DEADLINE)
        .where(Letter.user_id == user_id, _EFFECTIVE_DEADLINE > day)
        # Always the same order, so two transactions never wait for each other.
        .order_by(Letter.id)
        # `FOR KEY SHARE`
        .with_for_update(read=True, key_share=True)
    )
    return {letter_id: deadline for letter_id, deadline in result}


async def find_letter_with_page_of_user(
    database_session: AsyncSession,
    *,
    letter_page_id: UUID,
    letter_id: UUID,
    user_id: UUID,
) -> tuple[Letter, LetterPage] | None:
    """Load one page together with its letter, when both belong to this user.

    One query checks all three ids. So nobody can forget one of them, and the
    status of the letter fits the page.

    Args:
        database_session: The session of the current request.
        letter_page_id: The page.
        letter_id: The letter that must have this page.
        user_id: The user who asks.

    Returns:
        The letter and the page, or `None` when one of the ids does not fit.
    """
    result = await database_session.execute(
        select(Letter, LetterPage)
        .join(LetterPage, LetterPage.letter_id == Letter.id)
        .where(
            LetterPage.id == letter_page_id,
            Letter.id == letter_id,
            Letter.user_id == user_id,
        )
    )
    row = result.one_or_none()
    return None if row is None else (row[0], row[1])


async def find_page_with_old_key(
    database_session: AsyncSession, current_key_version: int, after_id: UUID | None
) -> FoundFile:
    """Look in the next window for a page whose file has another key.

    There is no user in the query: only the job for a new encryption key calls
    it, and it needs the pages of all users.

    Args:
        database_session: The session of the job.
        current_key_version: The version of the current key.
        after_id: The `last_id` of the search before, or `None`.

    Returns:
        The page. It is in use while its upload can still run, because a failed
        upload deletes only the paths that it knows.
    """
    window_end = await find_window_end(database_session, LetterPage.id, after_id)
    if window_end is None:
        return FoundFile()
    statement = (
        select(
            LetterPage.id,
            LetterPage.storage_path,
            and_(
                Letter.files_stored_at.is_(None), not_(_is_older_than_longest_upload())
            ),
        )
        .join(Letter, Letter.id == LetterPage.letter_id)
        .where(
            LetterPage.id <= window_end,
            # An unknown version counts as old too.
            LetterPage.file_key_version.is_distinct_from(current_key_version),
        )
        .order_by(LetterPage.id)
        .limit(1)
    )
    if after_id is not None:
        statement = statement.where(LetterPage.id > after_id)
    row = (await database_session.execute(statement)).one_or_none()
    if row is None:
        return FoundFile(last_id=window_end)
    return FoundFile(
        last_id=row[0],
        old_file=OldFile(
            row=RowWithFile(row_id=row[0], storage_path=row[1]), is_in_use=row[2]
        ),
    )


async def lock_page_file(
    database_session: AsyncSession, letter_page_id: UUID
) -> RowWithFile | None:
    """Lock a page, and first its letter.

    A deletion locks the letter before it reads the paths. So it either sees the
    new path, or this function finds no page any more.

    Args:
        database_session: The session of the job.
        letter_page_id: The page.

    Returns:
        The page as it is now, or `None` when it is gone.
    """
    await database_session.execute(
        select(Letter.id)
        .join(LetterPage, LetterPage.letter_id == Letter.id)
        .where(LetterPage.id == letter_page_id)
        # `FOR KEY SHARE`: other changes of the letter do not wait for it.
        .with_for_update(read=True, key_share=True, of=Letter)
    )
    storage_path = await database_session.scalar(
        select(LetterPage.storage_path)
        .where(LetterPage.id == letter_page_id)
        # `FOR NO KEY UPDATE`
        .with_for_update(key_share=True)
    )
    if storage_path is None:
        return None
    return RowWithFile(row_id=letter_page_id, storage_path=storage_path)


async def save_new_page_file(
    database_session: AsyncSession,
    old_row: RowWithFile,
    new_row: RowWithFile,
    key_version: int,
) -> None:
    """Save the new path of a page and the key version of its file.

    Args:
        database_session: The session that holds the lock on the page.
        old_row: The page as it is. The UPDATE checks its path again.
        new_row: The page with the new path.
        key_version: The key of the new file.
    """
    await database_session.execute(
        update(LetterPage)
        .where(
            LetterPage.id == old_row.row_id,
            LetterPage.storage_path == old_row.storage_path,
        )
        .values(storage_path=new_row.storage_path, file_key_version=key_version)
        .execution_options(synchronize_session=False)
    )


async def count_letters_of_user(
    database_session: AsyncSession, user_id: UUID, upload_key: UUID | None = None
) -> int:
    """Count the letters of this user.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        upload_key: Count only the letter with this key and all its files.

    Returns:
        The number of letters, in every status.
    """
    result = await database_session.execute(
        select(func.count())
        .select_from(Letter)
        .where(*_build_history_conditions(user_id, upload_key))
    )
    return result.scalar_one()


def _build_history_conditions(
    user_id: UUID, upload_key: UUID | None
) -> list[ColumnElement[bool]]:
    if upload_key is None:
        return [Letter.user_id == user_id]
    # Without all files the upload can still fail, and then the letter is gone.
    return [
        Letter.user_id == user_id,
        Letter.upload_key == upload_key,
        Letter.files_stored_at.is_not(None),
    ]


async def list_letters_of_user(
    database_session: AsyncSession,
    user_id: UUID,
    upload_key: UUID | None = None,
    *,
    offset: int,
    limit: int,
) -> list[Letter]:
    """Load one page of the letters of this user, the newest first.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        upload_key: Load only the letter with this key and all its files.
        offset: How many letters to skip.
        limit: How many letters to load at most.

    Returns:
        The letters. The id decides between two letters of the same moment, so
        no letter is on two pages.
    """
    letters = await database_session.scalars(
        select(Letter)
        .where(*_build_history_conditions(user_id, upload_key))
        .order_by(Letter.created_at.desc(), Letter.id)
        .offset(offset)
        .limit(limit)
    )
    return list(letters)


async def list_letter_pages(
    database_session: AsyncSession, letter_id: UUID
) -> list[LetterPage]:
    """Load the pages of a letter in their order.

    The caller has checked before that the letter belongs to the user.

    Args:
        database_session: The session of the current request.
        letter_id: The letter.

    Returns:
        The pages. Empty for a composed letter.
    """
    letter_pages = await database_session.scalars(
        select(LetterPage)
        .where(LetterPage.letter_id == letter_id)
        .order_by(LetterPage.page_number)
    )
    return list(letter_pages)
