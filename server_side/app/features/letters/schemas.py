"""Request and response schemas of the `letters` feature (API_DESIGN §4.5).

No response has a storage path, a user id or the id of a transaction: they are
internal (SECURITY §7).
"""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.core.schema_validators import require_iso_date_text
from app.features.letters.constants import (
    EARLIEST_USER_DEADLINE,
    LATEST_USER_DEADLINE,
    AuthorityRecognitionConfidence,
    LetterErrorCode,
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
    LetterProcessingStep,
)

# A date in the past is allowed: the user can correct an old letter.
UserDeadline = Annotated[
    date,
    Field(ge=EARLIEST_USER_DEADLINE, le=LATEST_USER_DEADLINE),
    BeforeValidator(require_iso_date_text),
]


class LetterUpdateRequest(BaseModel):
    """The changes of a letter. A missing field changes nothing.

    Attributes:
        user_deadline: The date of the user, from 2000-01-01 to 2100-12-31.
            `null` removes it, so the date of the AI is valid again.
    """

    model_config = ConfigDict(extra="forbid")

    user_deadline: UserDeadline | None = None


class LetterAuthorityResponse(BaseModel):
    """The authority of a letter.

    Attributes:
        id: The authority id.
        display_name: The name of the authority.
    """

    id: UUID
    display_name: str


class LetterDeadlineResponse(BaseModel):
    """The deadline of a letter (PRD E-07).

    Attributes:
        extracted_deadline: The date that the AI found, or `None`.
        user_deadline: The date that the user set, or `None`.
        effective_deadline: The valid date: the one of the user, else the one
            of the AI.
    """

    extracted_deadline: date | None
    user_deadline: date | None
    effective_deadline: date | None


class LetterPageResponse(BaseModel):
    """One uploaded file of a letter.

    Attributes:
        id: The page id.
        page_number: The place in the upload, from 1. A PDF is one entry, also
            when it has more than one page.
        content_type: The real type of the file.
    """

    id: UUID
    page_number: int
    content_type: LetterPageContentType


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
        deadline: The three dates of the deadline.
        pages: The uploaded files in their order.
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
    deadline: LetterDeadlineResponse
    pages: list[LetterPageResponse]
    created_at: datetime


class LetterListItemResponse(BaseModel):
    """One letter in the history (API_DESIGN §4.5).

    Attributes:
        id: The letter id.
        authority: The authority, or `None` until the AI has recognised it.
        transaction_number: The number that the user sees.
        processing_status: The state of the background work.
        effective_deadline: The valid date: the one of the user, else the one
            of the AI.
        reply_needed: Whether the letter wants a reply, or `None` when it is
            not known yet.
        latest_version_number: The number of the newest reply version, or
            `None` when there is no reply.
        is_sent: Whether the user has sent the reply.
        created_at: When the letter was uploaded.
    """

    id: UUID
    authority: LetterAuthorityResponse | None
    transaction_number: str
    processing_status: LetterProcessingStatus
    effective_deadline: date | None
    reply_needed: bool | None
    latest_version_number: int | None
    is_sent: bool
    created_at: datetime
