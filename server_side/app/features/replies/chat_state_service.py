"""One chat of a letter as the pages show it (API_DESIGN §4.5, §4.6).

Both chats have the same form, and both show the same counter, because the plan
counts their questions together (PRD R-12).

This module must not import `letters/service.py`: the page of the letter uses it
too. So the caller checks first that the letter exists and is ready.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys, decrypt_text_column_value
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.billing import service as billing_service
from app.features.knowledge.source_reference_service import (
    UsedSource,
    build_used_sources,
)
from app.features.letters.ownership_service import select_own_letter_id
from app.features.replies import repository
from app.features.replies.constants import ChatKind
from app.features.replies.models import LetterChatMessage
from app.features.replies.schemas import (
    ReplyChatMessageResponse,
    ReplyChatResponse,
    UsedSourceResponse,
)
from app.features.transactions import service as transactions_service


# `repr=False`: the rows hold the texts of the user (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ChatRows:
    """The stored values of one chat.

    Attributes:
        user_message_limit: What the plan allows; `None` without a plan.
        user_messages_used: The questions in both chats together.
        is_usage_limit_reached: Whether the letter may cost nothing more.
        messages: The messages of this chat, the oldest first.
        used_sources: The sources of each message, in the order of the messages.
    """

    user_message_limit: int | None
    user_messages_used: int
    is_usage_limit_reached: bool
    messages: list[LetterChatMessage]
    used_sources: Sequence[Sequence[UsedSource]]


async def read_chat_rows(
    session: AsyncSession,
    *,
    chat_kind: ChatKind,
    user_id: UUID,
    letter_id: UUID,
    is_letter_ready: bool,
    now: datetime,
    letter_usage_limit: LetterUsageLimit,
) -> ChatRows:
    """Read one chat of a letter. The number of queries never grows with the rows.

    Args:
        session: The session of the caller. It is only read.
        chat_kind: The chat to read.
        user_id: The user who asks.
        letter_id: The letter.
        is_letter_ready: Without a ready letter, there are no messages.
        now: The current time, for the limit of the plan.
        letter_usage_limit: How much AI work the letter may use.

    Returns:
        The rows. The texts are still encrypted.
    """
    own_letter_id = select_own_letter_id(letter_id, user_id)
    subscription = await billing_service.get_current_subscription(session, user_id, now)
    user_messages_used = await repository.count_user_messages(session, own_letter_id)
    messages: list[LetterChatMessage] = []
    if is_letter_ready:
        messages = await repository.list_chat_messages(
            session, own_letter_id, chat_kind
        )
    used_sources = await build_used_sources(
        session, [message.source_references for message in messages]
    )
    return ChatRows(
        user_message_limit=(
            None if subscription is None else subscription.chat_message_limit_per_letter
        ),
        user_messages_used=user_messages_used,
        is_usage_limit_reached=(
            await transactions_service.is_usage_limit_of_letter_reached(
                session,
                user_id=user_id,
                letter_id=letter_id,
                letter_usage_limit=letter_usage_limit,
            )
        ),
        messages=messages,
        used_sources=used_sources,
    )


def build_chat(
    chat_rows: ChatRows, encryption_keys: EncryptionKeys
) -> ReplyChatResponse:
    """Decrypt the messages and build the answer. It needs no database.

    Args:
        chat_rows: The rows of `read_chat_rows`.
        encryption_keys: The keys for the texts.

    Returns:
        The chat. No id of a source is in it.

    Raises:
        DecryptionFailedError: One stored text cannot be read.
    """
    return ReplyChatResponse(
        user_messages_used=chat_rows.user_messages_used,
        user_message_limit=chat_rows.user_message_limit,
        is_usage_limit_reached=chat_rows.is_usage_limit_reached,
        messages=[
            _build_message(message, sources, encryption_keys)
            for message, sources in zip(
                chat_rows.messages, chat_rows.used_sources, strict=True
            )
        ],
    )


def _build_message(
    message: LetterChatMessage,
    sources: Sequence[UsedSource],
    encryption_keys: EncryptionKeys,
) -> ReplyChatMessageResponse:
    return ReplyChatMessageResponse.model_validate(
        {
            "id": message.id,
            "sender_role": message.sender_role,
            "message_text": decrypt_text_column_value(
                message.message_text_encrypted,
                LetterChatMessage.__tablename__,
                "message_text_encrypted",
                message.id,
                encryption_keys,
            ),
            "processing_status": message.processing_status,
            "error_code": message.error_code,
            "preview_was_updated": message.preview_was_updated,
            "answer_basis": message.answer_basis,
            "sources": [
                UsedSourceResponse.model_validate(source, from_attributes=True)
                for source in sources
            ],
            "created_at": message.created_at,
        }
    )
