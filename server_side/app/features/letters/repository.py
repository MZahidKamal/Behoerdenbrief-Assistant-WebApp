"""Database queries of the `letters` feature (ARCHITECTURE §5).

The functions take the session of the caller and never commit (RULES §4.2).
Every read for a user has the user id in the query, so a letter of another user
is never even loaded (API_DESIGN §2.3).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.letters.constants import (
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
)
from app.features.letters.models import Letter, LetterPage


@dataclass(frozen=True, kw_only=True)
class NewLetterPage:
    """One file of a new letter, before it is stored."""

    storage_path: str
    content_type: LetterPageContentType


async def add_uploaded_letter(database_session: AsyncSession, user_id: UUID) -> Letter:
    """Insert a letter that waits for the background work.

    Args:
        database_session: The session of the current request.
        user_id: The user who uploads.

    Returns:
        The new letter with the values of the database.
    """
    letter = Letter(
        user_id=user_id,
        letter_kind=LetterKind.UPLOADED,
        processing_status=LetterProcessingStatus.QUEUED,
    )
    database_session.add(letter)
    await database_session.flush()
    return letter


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


async def count_letters_of_user(database_session: AsyncSession, user_id: UUID) -> int:
    """Count all letters of this user.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.

    Returns:
        The number of letters, in every status.
    """
    result = await database_session.execute(
        select(func.count()).select_from(Letter).where(Letter.user_id == user_id)
    )
    return result.scalar_one()


async def list_letters_of_user(
    database_session: AsyncSession, user_id: UUID, *, offset: int, limit: int
) -> list[Letter]:
    """Load one page of the letters of this user, the newest first.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        offset: How many letters to skip.
        limit: How many letters to load at most.

    Returns:
        The letters. The id decides between two letters of the same moment, so
        no letter is on two pages.
    """
    letters = await database_session.scalars(
        select(Letter)
        .where(Letter.user_id == user_id)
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
