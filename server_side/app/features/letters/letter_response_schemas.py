"""The whole letter as a response (API_DESIGN §4.5).

A module of its own: the letter shows its chat, and the schemas of the chat are
in the `replies` feature. That feature uses `letters/schemas.py`, so both in one
module would be a circle.
"""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from app.features.letters.constants import (
    AuthorityRecognitionConfidence,
    LetterErrorCode,
    LetterKind,
    LetterProcessingStatus,
    LetterProcessingStep,
)
from app.features.letters.schemas import (
    LetterAuthorityResponse,
    LetterDeadlineResponse,
    LetterPageResponse,
)
from app.features.replies.schemas import ReplyChatResponse


class LetterResponse(BaseModel):
    """One letter of the user (API_DESIGN §4.5).

    Attributes:
        id: The letter id.
        authority: The authority, or `None` until the AI has recognised it.
        transaction_number: The number that the user sees, for example
            `TX-2026-000123`.
        processing_status: The state of the background work.
        processing_step: What the work does now; only while the status is
            `processing`.
        error_code: Why the work failed; only for a failed letter.
        is_retryable: Whether the user can start the work again.
        authority_recognition_confidence: How sure the AI is, or `None` until
            it has recognised the authority.
        authority_changed_by_user_at: When the user chose another authority.
        letter_kind: Uploaded, or made from a case.
        letter_date: The date on the letter, or `None` when it is not known.
        is_header_confirmed: Whether a confirmed header version exists.
        deadline: The three dates of the deadline.
        pages: The uploaded files in their order.
        explanation_chat: The chat about the letter. It is `None` for a letter
            that is not ready and for a letter made from a case, because nobody
            can ask there.
        created_at: When the letter was uploaded.
    """

    id: UUID
    authority: LetterAuthorityResponse | None
    transaction_number: str
    processing_status: LetterProcessingStatus
    processing_step: LetterProcessingStep | None
    error_code: LetterErrorCode | None
    is_retryable: bool
    authority_recognition_confidence: AuthorityRecognitionConfidence | None
    authority_changed_by_user_at: datetime | None
    letter_kind: LetterKind
    letter_date: date | None
    is_header_confirmed: bool
    deadline: LetterDeadlineResponse
    pages: list[LetterPageResponse]
    explanation_chat: ReplyChatResponse | None
    created_at: datetime
