"""Factories for rows of the `replies` feature with invented data."""

from datetime import UTC, datetime
from uuid import UUID

from app.features.replies.constants import GenerationStatus, ReplyPreviewErrorCode
from app.features.replies.models import ReplyPreview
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
