"""Database access of the `replies` feature (ARCHITECTURE §7.1).

The tables of a reply have no user id. So every read for one user takes the
subquery of `letters/ownership_service.py`, which gives the letter only to its
owner: a reply of another user is never even loaded (API_DESIGN §2.3).
"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import ScalarSelect, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.features.replies.constants import ChatKind, ChatSenderRole, GenerationStatus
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


async def list_reply_chat_messages(
    database_session: AsyncSession, own_letter_id: ScalarSelect[UUID]
) -> list[LetterChatMessage]:
    """Load the reply chat of one letter of a user, the oldest message first.

    Args:
        database_session: The session to read with.
        own_letter_id: The letter with its owner, from `select_own_letter_id`.

    Returns:
        The messages. A question and its answer have the same time, so only
        `message_sequence` gives the order.
    """
    messages = await database_session.scalars(
        select(LetterChatMessage)
        .where(
            LetterChatMessage.letter_id == own_letter_id,
            LetterChatMessage.chat_kind == ChatKind.REPLY,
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
