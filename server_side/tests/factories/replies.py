"""Factories for rows of the `replies` feature with invented data."""

from datetime import UTC, datetime
from uuid import UUID

from app.features.replies.constants import (
    ChatAnswerBasis,
    ChatKind,
    ChatMessageErrorCode,
    ChatMessageStatus,
    ChatSenderRole,
    GenerationStatus,
    ReplyPreviewErrorCode,
)
from app.features.replies.models import LetterChatMessage, ReplyPreview
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE

INVENTED_TEXT_CHANGED_AT = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)


def build_reply_preview_column_values(
    letter_id: UUID,
    generation_status: str = GenerationStatus.QUEUED,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a Bengali preview with invented data.

    The values fit the status: a failed preview has an error code, and a ready
    one has its text, its open questions and the time of the text.

    Args:
        letter_id: The id of a saved letter.
        generation_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this status needs.
    """
    is_failed = generation_status == GenerationStatus.FAILED
    is_ready = generation_status == GenerationStatus.READY
    invented_column_values: dict[str, object] = {
        "letter_id": letter_id,
        "generation_status": generation_status,
        "error_code": ReplyPreviewErrorCode.INTERNAL_ERROR if is_failed else None,
        "bengali_preview_encrypted": INVENTED_ENCRYPTED_VALUE if is_ready else None,
        "open_questions_encrypted": INVENTED_ENCRYPTED_VALUE if is_ready else None,
        "text_changed_at": INVENTED_TEXT_CHANGED_AT if is_ready else None,
    }
    return invented_column_values | column_values


def build_reply_preview(
    letter_id: UUID,
    generation_status: str = GenerationStatus.QUEUED,
    **column_values: object,
) -> ReplyPreview:
    """Build a new, unsaved `ReplyPreview` with invented data.

    Args:
        letter_id: The id of a saved letter.
        generation_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The preview. Add it to a session to save it.
    """
    return ReplyPreview(
        **build_reply_preview_column_values(
            letter_id, generation_status, **column_values
        )
    )


def build_chat_message_column_values(
    letter_id: UUID,
    sender_role: str = ChatSenderRole.USER,
    processing_status: str = ChatMessageStatus.READY,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a chat message with invented data.

    The values fit the role and the status: a ready message has its text, a
    ready answer also has its basis, and a failed answer has an error code.

    Args:
        letter_id: The id of a saved letter.
        sender_role: Who wrote the message.
        processing_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this message needs.
    """
    is_failed = processing_status == ChatMessageStatus.FAILED
    is_ready = processing_status == ChatMessageStatus.READY
    is_ready_answer = is_ready and sender_role == ChatSenderRole.ASSISTANT
    invented_column_values: dict[str, object] = {
        "letter_id": letter_id,
        "sender_role": sender_role,
        "chat_kind": ChatKind.REPLY,
        "message_text_encrypted": INVENTED_ENCRYPTED_VALUE if is_ready else None,
        "processing_status": processing_status,
        "error_code": ChatMessageErrorCode.INTERNAL_ERROR if is_failed else None,
        "preview_was_updated": False,
        "answer_basis": ChatAnswerBasis.LETTER if is_ready_answer else None,
        "source_references": [],
    }
    return invented_column_values | column_values


def build_chat_message(
    letter_id: UUID,
    sender_role: str = ChatSenderRole.USER,
    processing_status: str = ChatMessageStatus.READY,
    **column_values: object,
) -> LetterChatMessage:
    """Build a new, unsaved `LetterChatMessage` with invented data.

    Args:
        letter_id: The id of a saved letter.
        sender_role: Who wrote the message.
        processing_status: The state of the background work.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The message. Add it to a session to save it.
    """
    return LetterChatMessage(
        **build_chat_message_column_values(
            letter_id, sender_role, processing_status, **column_values
        )
    )
