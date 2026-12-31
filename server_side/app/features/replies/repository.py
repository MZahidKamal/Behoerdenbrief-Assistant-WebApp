"""Database access of the `replies` feature (ARCHITECTURE §7.1).

The tables of a reply have no user id. So every read for one user takes the
subquery of `letters/ownership_service.py`, which gives the letter only to its
owner: a reply of another user is never even loaded (API_DESIGN §2.3).
"""

from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    ScalarSelect,
    Subquery,
    func,
    not_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.core.key_rotation import (
    FoundFile,
    OldFile,
    RowWithFile,
    find_window_end,
    has_other_key_version,
)
from app.features.replies.constants import (
    ChatKind,
    ChatMessageStatus,
    ChatSenderRole,
    DocumentStatus,
    GenerationStatus,
)
from app.features.replies.models import LetterChatMessage, ReplyDocument, ReplyPreview


async def list_latest_versions(
    database_session: AsyncSession, letter_ids: Collection[UUID]
) -> dict[UUID, tuple[int, str]]:
    """Read the newest locked version of letters with one query.

    Args:
        database_session: The session to read with.
        letter_ids: The letters.

    Returns:
        The highest version number and the status of exactly this version, per
        letter id. A letter with no reply, or with only a draft, is missing.
    """
    # `DISTINCT ON` keeps the first row of each letter, so the one with the
    # highest number. A draft has no number.
    rows = await database_session.execute(
        select(
            ReplyDocument.letter_id,
            ReplyDocument.version_number,
            ReplyDocument.document_status,
        )
        .ext(distinct_on(ReplyDocument.letter_id))
        .where(
            ReplyDocument.letter_id.in_(letter_ids),
            ReplyDocument.version_number.is_not(None),
        )
        .order_by(ReplyDocument.letter_id, ReplyDocument.version_number.desc())
    )
    return {
        letter_id: (version_number, document_status)
        for letter_id, version_number, document_status in rows
        if version_number is not None
    }


async def count_locked_versions_by_user(
    database_session: AsyncSession, letters_of_users: Subquery
) -> dict[UUID, int]:
    """Count the locked reply versions of several users with one query.

    Args:
        database_session: The session to read with.
        letters_of_users: The letters with their users, from
            `letters/ownership_service.py`.

    Returns:
        The number by user id. A user without a locked version is missing.
    """
    letters = letters_of_users
    rows = await database_session.execute(
        select(letters.c.user_id, func.count())
        .join(ReplyDocument, ReplyDocument.letter_id == letters.c.letter_id)
        # Only a locked or sent version has a number, a draft has none.
        .where(ReplyDocument.version_number.is_not(None))
        .group_by(letters.c.user_id)
    )
    return {user_id: version_count for user_id, version_count in rows}


async def find_reply_preview(
    database_session: AsyncSession, own_letter_id: ScalarSelect[UUID]
) -> ReplyPreview | None:
    """Load the preview of one letter of a user.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.

    Returns:
        The preview in every state, or `None` when the letter has none or
        belongs to another user.
    """
    return await database_session.scalar(
        select(ReplyPreview).where(ReplyPreview.letter_id == own_letter_id)
    )


async def has_ready_preview(
    database_session: AsyncSession, own_letter_id: ScalarSelect[UUID]
) -> bool:
    """Tell whether one letter of a user has a finished preview.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.

    Returns:
        `True` only for a preview with a text.
    """
    preview_id = await database_session.scalar(
        select(ReplyPreview.id).where(
            ReplyPreview.letter_id == own_letter_id,
            ReplyPreview.generation_status == GenerationStatus.READY,
        )
    )
    return preview_id is not None


async def list_chat_messages(
    database_session: AsyncSession,
    own_letter_id: ScalarSelect[UUID],
    chat_kind: ChatKind,
) -> list[LetterChatMessage]:
    """Load one chat of one letter of a user, the oldest message first.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.
        chat_kind: The chat to load. The other one is never part of the result.

    Returns:
        The messages. A question and its answer have the same time, so only
        `message_sequence` gives the order.
    """
    messages = await database_session.scalars(
        select(LetterChatMessage)
        .where(
            LetterChatMessage.letter_id == own_letter_id,
            LetterChatMessage.chat_kind == chat_kind,
        )
        .order_by(LetterChatMessage.message_sequence)
    )
    return list(messages)


async def count_user_messages(
    database_session: AsyncSession, own_letter_id: ScalarSelect[UUID]
) -> int:
    """Count the questions in both chats of one letter of a user.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.

    Returns:
        The number that counts against the chat limit of the plan.
    """
    result = await database_session.execute(
        select(func.count())
        .select_from(LetterChatMessage)
        .where(
            LetterChatMessage.letter_id == own_letter_id,
            LetterChatMessage.sender_role == ChatSenderRole.USER,
        )
    )
    return result.scalar_one()


async def list_reply_documents(
    database_session: AsyncSession, own_letter_id: ScalarSelect[UUID]
) -> list[ReplyDocument]:
    """Load the draft and the versions of one letter of a user.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.

    Returns:
        The versions by their number, then the draft. The German text and the
        path of the PDF are not loaded, and reading them raises an error.
    """
    documents = await database_session.scalars(
        select(ReplyDocument)
        .where(ReplyDocument.letter_id == own_letter_id)
        .options(
            defer(ReplyDocument.german_text_encrypted, raiseload=True),
            defer(ReplyDocument.pdf_storage_path, raiseload=True),
        )
        # The draft has no number, and Postgres sorts it last.
        .order_by(ReplyDocument.version_number)
    )
    return list(documents)


async def is_draft_being_generated(
    database_session: AsyncSession, own_letter_id: ScalarSelect[UUID]
) -> bool:
    """Tell whether the German letter of one letter is being written now.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.

    Returns:
        `True` while the draft waits or is worked on.
    """
    draft_id = await database_session.scalar(
        select(ReplyDocument.id).where(
            ReplyDocument.letter_id == own_letter_id,
            ReplyDocument.document_status == DocumentStatus.DRAFT,
            ReplyDocument.generation_status.in_(
                [GenerationStatus.QUEUED, GenerationStatus.PROCESSING]
            ),
        )
    )
    return draft_id is not None


async def find_newest_chat_message(
    database_session: AsyncSession,
    own_letter_id: ScalarSelect[UUID],
    chat_kind: ChatKind,
) -> LetterChatMessage | None:
    """Load the last message of one chat of a letter.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.
        chat_kind: Which of the two chats.

    Returns:
        The message as it is in the database now, or `None` for an empty chat.
    """
    return await database_session.scalar(
        select(LetterChatMessage)
        .where(
            LetterChatMessage.letter_id == own_letter_id,
            LetterChatMessage.chat_kind == chat_kind,
        )
        .order_by(LetterChatMessage.message_sequence.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )


async def has_chat_message(
    database_session: AsyncSession,
    own_letter_id: ScalarSelect[UUID],
    chat_kind: ChatKind,
    chat_message_id: UUID,
) -> bool:
    """Tell whether one chat of a letter has a message with this id.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.
        chat_kind: Which of the two chats.
        chat_message_id: The message.

    Returns:
        False also for a message of another letter or of the other chat.
    """
    found_id = await database_session.scalar(
        select(LetterChatMessage.id).where(
            LetterChatMessage.id == chat_message_id,
            LetterChatMessage.letter_id == own_letter_id,
            LetterChatMessage.chat_kind == chat_kind,
        )
    )
    return found_id is not None


_OPEN_ANSWER_UNIQUE_INDEX_NAME = "uq_letter_chat_messages_open_answer"


async def save_messages_with_open_answer(
    database_session: AsyncSession, messages: Sequence[LetterChatMessage]
) -> bool:
    """Save messages one after the other, the last one is a waiting answer.

    One flush for each message: the database numbers them in this order, and
    this number orders the chat (MEMORY D-336).

    Args:
        database_session: The session of the request.
        messages: New messages, or a stored answer that waits again.

    Returns:
        `False` when the chat already has an open answer. Then the transaction
        is broken, and the caller must end the request with an error.

    Raises:
        IntegrityError: Another rule of the table fails.
    """
    try:
        for message in messages:
            database_session.add(message)
            await database_session.flush()
    except IntegrityError as error:
        # `error.orig` holds only the database message. Neither text is logged.
        if _OPEN_ANSWER_UNIQUE_INDEX_NAME not in str(error.orig):
            raise
        return False
    return True


# The worker knows only the id of a row whose owner was checked when it was
# saved. Never call the functions below for a request.


async def find_chat_message(
    database_session: AsyncSession, chat_message_id: UUID
) -> LetterChatMessage | None:
    """Load one message for the worker.

    Args:
        database_session: The session of the worker.
        chat_message_id: The message.

    Returns:
        The message, or `None` when it is gone.
    """
    return await database_session.scalar(
        select(LetterChatMessage).where(LetterChatMessage.id == chat_message_id)
    )


async def list_ready_messages_before(
    database_session: AsyncSession, answer: LetterChatMessage, message_limit: int
) -> list[LetterChatMessage]:
    """Load the newest finished messages before an answer, for the worker.

    Args:
        database_session: The session of the worker.
        answer: The answer that is being written.
        message_limit: How many messages to load at most.

    Returns:
        The messages of the same chat, the oldest first. The last one is the
        question of the answer. An answer that failed has no text and is left
        out.
    """
    messages = await database_session.scalars(
        select(LetterChatMessage)
        .where(
            LetterChatMessage.letter_id == answer.letter_id,
            LetterChatMessage.chat_kind == answer.chat_kind,
            LetterChatMessage.message_sequence < answer.message_sequence,
            LetterChatMessage.processing_status == ChatMessageStatus.READY,
        )
        .order_by(LetterChatMessage.message_sequence.desc())
        .limit(message_limit)
    )
    return list(messages)[::-1]


async def find_preview(
    database_session: AsyncSession, reply_preview_id: UUID
) -> ReplyPreview | None:
    """Load one preview for the worker, without a lock.

    Args:
        database_session: The session of the worker.
        reply_preview_id: The preview.

    Returns:
        The preview, or `None` when it is gone.
    """
    return await database_session.scalar(
        select(ReplyPreview).where(ReplyPreview.id == reply_preview_id)
    )


async def find_preview_of_letter(
    database_session: AsyncSession, letter_id: UUID
) -> ReplyPreview | None:
    """Load the preview of a letter for the worker, without a lock.

    Args:
        database_session: The session of the worker.
        letter_id: The letter.

    Returns:
        The preview in every state, or `None` when the letter has none.
    """
    return await database_session.scalar(
        select(ReplyPreview).where(ReplyPreview.letter_id == letter_id)
    )


async def list_pdf_paths(
    database_session: AsyncSession, letter_ids: Collection[UUID]
) -> list[str]:
    """Read where the PDFs of several letters are: the draft and every version.

    Args:
        database_session: The session that also deletes the letters.
        letter_ids: The letters. The caller has checked their owner.

    Returns:
        The paths in the bucket `replies`. A document without a PDF has none.
    """
    pdf_storage_paths = await database_session.scalars(
        select(ReplyDocument.pdf_storage_path).where(
            ReplyDocument.letter_id.in_(letter_ids),
            ReplyDocument.pdf_storage_path.is_not(None),
        )
    )
    return [path for path in pdf_storage_paths if path is not None]


async def find_document_with_old_key(
    database_session: AsyncSession, current_key_version: int, after_id: UUID | None
) -> FoundFile:
    """Look in the next window for a document whose text and PDF have another key.

    Both always change together, so the version in the text is also the one of
    the PDF (MEMORY D-336). There is no user in the query: only the job for a
    new encryption key calls it.

    Args:
        database_session: The session of the job.
        current_key_version: The version of the current key.
        after_id: The `last_id` of the search before, or `None`.

    Returns:
        The document. It is in use while a new text is being generated.
    """
    window_end = await find_window_end(database_session, ReplyDocument.id, after_id)
    if window_end is None:
        return FoundFile()
    statement = (
        select(
            ReplyDocument.id,
            ReplyDocument.german_text_encrypted,
            ReplyDocument.pdf_storage_path,
            _is_document_in_use(),
        )
        .where(
            ReplyDocument.id <= window_end,
            has_other_key_version(
                ReplyDocument.german_text_encrypted, current_key_version
            ),
        )
        .order_by(ReplyDocument.id)
        .limit(1)
    )
    if after_id is not None:
        statement = statement.where(ReplyDocument.id > after_id)
    row = (await database_session.execute(statement)).one_or_none()
    if row is None:
        return FoundFile(last_id=window_end)
    old_row = RowWithFile(
        row_id=row[0],
        text_encrypted=row[1],
        storage_path=row[2],  # type: ignore[arg-type]  # A text has a PDF (CHECK).
    )
    return FoundFile(last_id=row[0], old_file=OldFile(row=old_row, is_in_use=row[3]))


async def find_letter_id_of_document(
    database_session: AsyncSession, reply_document_id: UUID
) -> UUID | None:
    """Read which letter a document belongs to. This never changes.

    Args:
        database_session: The session of the job.
        reply_document_id: The document.

    Returns:
        The letter, or `None` when the document is gone.
    """
    return await database_session.scalar(
        select(ReplyDocument.letter_id).where(ReplyDocument.id == reply_document_id)
    )


async def lock_document_file(
    database_session: AsyncSession, reply_document_id: UUID
) -> RowWithFile | None:
    """Lock a document for a change of its text and its PDF.

    Args:
        database_session: The session that holds the lock on the letter.
        reply_document_id: The document.

    Returns:
        The document as it is now. `None` when it is gone, or when a new text
        is being generated since it was found.
    """
    result = await database_session.execute(
        select(ReplyDocument.german_text_encrypted, ReplyDocument.pdf_storage_path)
        .where(
            ReplyDocument.id == reply_document_id,
            ReplyDocument.pdf_storage_path.is_not(None),
            not_(_is_document_in_use()),
        )
        # `FOR NO KEY UPDATE`
        .with_for_update(key_share=True)
    )
    row = result.one_or_none()
    if row is None:
        return None
    return RowWithFile(
        row_id=reply_document_id,
        text_encrypted=row[0],
        storage_path=row[1],  # type: ignore[arg-type]  # The query asks for a path.
    )


async def save_new_document_file(
    database_session: AsyncSession, old_row: RowWithFile, new_row: RowWithFile
) -> None:
    """Save the text and the path of the PDF with a new key, in one UPDATE.

    The trigger of a locked version allows exactly this change and no other.

    Args:
        database_session: The session that holds the lock on the document.
        old_row: The document as it is. The UPDATE checks both values again.
        new_row: The document with the new values.
    """
    await database_session.execute(
        update(ReplyDocument)
        .where(
            ReplyDocument.id == old_row.row_id,
            ReplyDocument.german_text_encrypted == old_row.text_encrypted,
            ReplyDocument.pdf_storage_path == old_row.storage_path,
        )
        .values(
            german_text_encrypted=new_row.text_encrypted,
            pdf_storage_path=new_row.storage_path,
        )
        .execution_options(synchronize_session=False)
    )


def _is_document_in_use() -> ColumnElement[bool]:
    return ReplyDocument.generation_status.in_(
        [GenerationStatus.QUEUED, GenerationStatus.PROCESSING]
    )


async def lock_preview_of_letter(
    database_session: AsyncSession, letter_id: UUID
) -> ReplyPreview | None:
    """Lock the preview of a letter and load it as it is after the wait.

    Args:
        database_session: The session that also saves the new preview.
        letter_id: The letter.

    Returns:
        The preview in every state, or `None` when the letter has none.
    """
    return await database_session.scalar(
        select(ReplyPreview)
        .where(ReplyPreview.letter_id == letter_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def lock_preview(
    database_session: AsyncSession, reply_preview_id: UUID
) -> ReplyPreview | None:
    """Lock exactly one preview and load it as it is after the wait.

    Another authority deletes the preview, and the letter then gets a new one.
    So the worker never looks for its row by the letter.

    Args:
        database_session: The session that also saves the text.
        reply_preview_id: The preview.

    Returns:
        The preview, or `None` when it is gone.
    """
    return await database_session.scalar(
        select(ReplyPreview)
        .where(ReplyPreview.id == reply_preview_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def lock_chat_message(
    database_session: AsyncSession, chat_message_id: UUID
) -> LetterChatMessage | None:
    """Lock one message and load it as it is after the wait.

    Args:
        database_session: The session that also saves the answer.
        chat_message_id: The message.

    Returns:
        The message, or `None` when it is gone.
    """
    return await database_session.scalar(
        select(LetterChatMessage)
        .where(LetterChatMessage.id == chat_message_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
