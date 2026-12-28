"""The state of the reply to one letter, for its page (API_DESIGN §4.6).

A module of its own: it asks the `letters` feature for the letter, and
`letters/service.py` calls `replies/service.py`. Both in one module would be a
circle.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_read_only_snapshot
from app.core.encryption import (
    EncryptionKeys,
    decrypt_json_column_value,
    decrypt_text_column_value,
)
from app.core.letter_usage_limit import LetterUsageLimit
from app.features.billing import service as billing_service
from app.features.knowledge.source_reference_service import (
    UsedSource,
    build_used_sources,
)
from app.features.letters import service as letters_service
from app.features.letters.ownership_service import select_own_letter_id
from app.features.replies import repository
from app.features.replies.constants import DocumentStatus, GenerationStatus
from app.features.replies.models import LetterChatMessage, ReplyDocument, ReplyPreview
from app.features.replies.schemas import (
    ReplyChatMessageResponse,
    ReplyChatResponse,
    ReplyDraftResponse,
    ReplyPreviewResponse,
    ReplyStateResponse,
    ReplyVersionResponse,
    UsedSourceResponse,
)
from app.features.transactions import service as transactions_service


async def get_reply_state(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: UUID,
    letter_id: UUID,
    now: datetime,
    letter_usage_limit: LetterUsageLimit,
    encryption_keys: EncryptionKeys,
) -> ReplyStateResponse:
    """Read the preview, the chat, the draft and the versions of one letter.

    The page asks again and again while the background work runs. So all
    queries see one picture of the database: an answer that says "I changed the
    preview" never comes with the old preview. Nothing is locked, and the number
    of queries does not grow with the rows.

    Args:
        session_factory: Opens the short transaction that reads. The caller
            must hold no other connection, or one request would need two.
        user_id: The user who asks.
        letter_id: The letter.
        now: The current time, for the limit of the plan.
        letter_usage_limit: How much AI work the letter may use.
        encryption_keys: The keys for the texts.

    Returns:
        The state. A letter that is not ready has an empty one.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        DecryptionFailedError: One stored text cannot be read. Then there is no
            answer at all, because a missing text would look like an empty one.
    """
    async with open_read_only_snapshot(session_factory) as session:
        reply_rows = await _read_reply_rows(
            session,
            user_id=user_id,
            letter_id=letter_id,
            now=now,
            letter_usage_limit=letter_usage_limit,
        )
    # The connection is free again, and only the memory is needed from here.
    return _build_state(reply_rows, encryption_keys)


async def get_reply_state_after_change(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    now: datetime,
    letter_usage_limit: LetterUsageLimit,
    encryption_keys: EncryptionKeys,
) -> ReplyStateResponse:
    """Read the state in the transaction that has just changed it.

    A request saves with one transaction, and this one is not committed yet. So
    only its own session sees the change (RULES §4.2). The caller has locked the
    letter, so no second request changes the reply between the queries.

    Args:
        database_session: The session of the request, after its flush.
        user_id: The user who asks.
        letter_id: The letter.
        now: The current time, for the limit of the plan.
        letter_usage_limit: How much AI work the letter may use.
        encryption_keys: The keys for the texts.

    Returns:
        The state with the change.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        DecryptionFailedError: One stored text cannot be read.
    """
    reply_rows = await _read_reply_rows(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        now=now,
        letter_usage_limit=letter_usage_limit,
    )
    return _build_state(reply_rows, encryption_keys)


# `repr=False`: the rows hold the texts of the user (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class _ReplyRows:
    user_message_limit: int | None
    user_messages_used: int
    is_usage_limit_reached: bool
    preview: ReplyPreview | None
    messages: list[LetterChatMessage]
    # The sources of each message, in the order of the messages.
    used_sources: Sequence[Sequence[UsedSource]]
    documents: list[ReplyDocument]


async def _read_reply_rows(
    session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    now: datetime,
    letter_usage_limit: LetterUsageLimit,
) -> _ReplyRows:
    is_letter_ready = await letters_service.is_letter_ready(
        session, user_id=user_id, letter_id=letter_id
    )
    subscription = await billing_service.get_current_subscription(session, user_id, now)
    own_letter_id = select_own_letter_id(letter_id, user_id)
    user_messages_used = await repository.count_user_messages(session, own_letter_id)

    preview: ReplyPreview | None = None
    messages: list[LetterChatMessage] = []
    documents: list[ReplyDocument] = []
    if is_letter_ready:
        preview = await repository.find_reply_preview(session, own_letter_id)
        messages = await repository.list_reply_chat_messages(session, own_letter_id)
        documents = await repository.list_reply_documents(session, own_letter_id)
    used_sources = await build_used_sources(
        session, [message.source_references for message in messages]
    )
    return _ReplyRows(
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
        preview=preview,
        messages=messages,
        used_sources=used_sources,
        documents=documents,
    )


def _build_state(
    reply_rows: _ReplyRows, encryption_keys: EncryptionKeys
) -> ReplyStateResponse:
    preview = reply_rows.preview
    draft = next(
        (
            document
            for document in reply_rows.documents
            if document.document_status == DocumentStatus.DRAFT
        ),
        None,
    )
    return ReplyStateResponse(
        preview=None if preview is None else _build_preview(preview, encryption_keys),
        chat=ReplyChatResponse(
            user_messages_used=reply_rows.user_messages_used,
            user_message_limit=reply_rows.user_message_limit,
            is_usage_limit_reached=reply_rows.is_usage_limit_reached,
            messages=[
                _build_message(message, sources, encryption_keys)
                for message, sources in zip(
                    reply_rows.messages, reply_rows.used_sources, strict=True
                )
            ],
        ),
        draft=None if draft is None else _build_draft(draft, preview),
        versions=[
            ReplyVersionResponse.model_validate(document, from_attributes=True)
            for document in reply_rows.documents
            if document.document_status != DocumentStatus.DRAFT
        ],
    )


async def read_ready_preview_text(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> str | None:
    """Read the stored preview of a letter of this user, if it can be changed.

    Args:
        database_session: The session of the caller. It is only read.
        user_id: The user who must own the letter.
        letter_id: The letter.
        encryption_keys: The keys for the text.

    Returns:
        The text, or `None` when there is no finished preview, also for a letter
        of another user.

    Raises:
        DecryptionFailedError: The stored text cannot be read.
    """
    preview = await repository.find_reply_preview(
        database_session, select_own_letter_id(letter_id, user_id)
    )
    if preview is None or preview.generation_status != GenerationStatus.READY:
        return None
    return decrypt_text_column_value(
        # A finished preview always has a text.
        cast(bytes, preview.bengali_preview_encrypted),
        ReplyPreview.__tablename__,
        "bengali_preview_encrypted",
        preview.id,
        encryption_keys,
    )


def _build_preview(
    preview: ReplyPreview, encryption_keys: EncryptionKeys
) -> ReplyPreviewResponse:
    open_questions = decrypt_json_column_value(
        preview.open_questions_encrypted,
        ReplyPreview.__tablename__,
        "open_questions_encrypted",
        preview.id,
        encryption_keys,
    )
    return ReplyPreviewResponse.model_validate(
        {
            "generation_status": preview.generation_status,
            "error_code": preview.error_code,
            "preview_text": decrypt_text_column_value(
                preview.bengali_preview_encrypted,
                ReplyPreview.__tablename__,
                "bengali_preview_encrypted",
                preview.id,
                encryption_keys,
            ),
            # No list is stored while there is no text.
            "open_questions": [] if open_questions is None else open_questions,
            "updated_at": preview.text_changed_at,
        }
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


def _build_draft(
    draft: ReplyDocument, preview: ReplyPreview | None
) -> ReplyDraftResponse:
    text_changed_at = None if preview is None else preview.text_changed_at
    return ReplyDraftResponse.model_validate(
        {
            "id": draft.id,
            "generation_status": draft.generation_status,
            "error_code": draft.error_code,
            "is_outdated": (
                text_changed_at is not None
                and text_changed_at > draft.generation_requested_at
            ),
            "generation_requested_at": draft.generation_requested_at,
        }
    )
