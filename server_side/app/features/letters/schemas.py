"""Request and response schemas of the `letters` feature (API_DESIGN §4.5).

No response has a storage path, a user id or the id of a transaction: they are
internal (SECURITY §7).
"""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, WithJsonSchema

from app.core.hidden_values_model import HiddenValuesModel
from app.core.schema_validators import require_iso_date_text
from app.features.letters.constants import (
    EARLIEST_USER_DEADLINE,
    LATEST_USER_DEADLINE,
    AuthorityRecognitionConfidence,
    ExplanationConfidenceLevel,
    LetterErrorCode,
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
    LetterProcessingStep,
    LetterReadability,
    ReferenceNumberKind,
)
from app.integrations.llm.answers import LlmAnswer

# A class with a field `date` cannot use the type `date` by its own name.
DateOfDeadline = date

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
            `None` when there is no version yet. A draft is not a version.
        is_sent: Whether the user has sent exactly this newest version. An
            older version that was sent does not count.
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


class LetterHeaderSender(HiddenValuesModel):
    """The sender in a letter header, without the name of the authority.

    The authority changes only with its own action (PRD E-09).

    Attributes:
        department: The part of the authority.
        officer_name: The person who works on the case.
        phone: The phone number as printed.
        email: The email address.
        address: The postal address with its line breaks.
    """

    department: str | None
    officer_name: str | None
    phone: str | None
    email: str | None
    address: str | None


class LetterHeaderReceiver(HiddenValuesModel):
    """The receiver in a letter header.

    Attributes:
        name: The name of the person.
        address: The postal address with its line breaks.
    """

    name: str | None
    address: str | None


class LetterHeaderDeadline(HiddenValuesModel):
    """One deadline of a letter.

    Attributes:
        date: The last day.
        quote: The German words of the letter that name this day.
    """

    date: DateOfDeadline
    quote: str


class LetterHeaderReferenceNumber(HiddenValuesModel):
    """One reference number of a letter.

    Attributes:
        kind: The kind of the number.
        label: The label as printed.
        value: The number as printed.
    """

    kind: ReferenceNumberKind
    label: str
    value: str


class LetterHeader(HiddenValuesModel):
    """The header of a letter, as a header version stores it (DATA_MODEL §3.5).

    Attributes:
        sender: Who wrote the letter.
        receiver: Who got the letter.
        letter_date: The date on the letter, or `None` when it is not known.
        deadlines: The deadlines in the order of the letter.
        reference_numbers: The numbers in the order of the letter.
    """

    sender: LetterHeaderSender
    receiver: LetterHeaderReceiver
    letter_date: date | None
    deadlines: tuple[LetterHeaderDeadline, ...]
    reference_numbers: tuple[LetterHeaderReferenceNumber, ...]


class LetterReadingResult(HiddenValuesModel):
    """What we know about a letter after all checks (RAG §7.5, §8.1).

    Attributes:
        extracted_text: The text of all pages. Empty when nothing is readable.
        sender_authority_name: The name of the authority, only for its
            recognition. It is no part of the stored header.
        header: The header with only the values that passed the checks.
        detected_topic: What the letter is about.
        search_queries: At most three queries. Nobody has cleaned them yet.
        readability: How well the pages could be read.
        dropped_deadline_count: How many deadlines did not pass the checks.
            Above 0, the user is asked to check the letter.
        dropped_reference_number_count: The same for the reference numbers.
    """

    extracted_text: str
    sender_authority_name: str | None
    header: LetterHeader
    detected_topic: str | None
    search_queries: tuple[str, ...]
    readability: LetterReadability
    dropped_deadline_count: int
    dropped_reference_number_count: int

    @property
    def is_unreadable(self) -> bool:
        """Whether no text was found, so the letter needs better photos."""
        return not self.extracted_text


class LetterTranslationSegment(HiddenValuesModel):
    """One piece of a translated paragraph.

    Attributes:
        text: The Bengali text with its spaces, or a reference number.
        reference_value: The German number when the piece is one, else `None`.
            The frontend shows such a piece in bold (PRD E-13).
    """

    text: str
    reference_value: str | None


class LetterTranslationParagraph(HiddenValuesModel):
    """One paragraph of a translation.

    Attributes:
        segments: The pieces in their order. Together they are the paragraph.
    """

    segments: tuple[LetterTranslationSegment, ...]


class LetterTranslationResult(HiddenValuesModel):
    """The checked translation, exactly as it is stored (DATA_MODEL §3.5).

    Attributes:
        paragraphs: The paragraphs in the order of the letter.
    """

    paragraphs: tuple[LetterTranslationParagraph, ...]


class AuthorityRecognitionResult(HiddenValuesModel):
    """The checked answer about the authority of a letter (RAG §7.9).

    Attributes:
        authority_id: An id that `list_authorities` gave, or `None` when no
            supported authority wrote the letter.
        confidence_level: How sure the model is. It has a meaning only with an
            authority.
        reason: Why the model chose this, only for the evaluation. It is never
            stored, logged or shown.
    """

    authority_id: UUID | None
    confidence_level: AuthorityRecognitionConfidence
    reason: str | None


class LetterRequiredAction(HiddenValuesModel):
    """One thing that the user must do (API_DESIGN §4.5).

    Attributes:
        action: What to do, in Bengali.
        needed_documents: The documents for it.
        due_date: Until when, only when the letter prints this date.
    """

    action: str
    needed_documents: tuple[str, ...]
    due_date: DateOfDeadline | None


class LetterExplanationResult(HiddenValuesModel):
    """The checked explanation of a letter (RAG §7.5, §8.1).

    Attributes:
        summary: What the letter says, in simple Bengali.
        required_actions: At most 20 actions in the order of the model.
        deadline: The deadline with its German quote, or `None`.
        reply_needed: Whether the letter wants a reply.
        reply_needed_reason: Why a reply is needed or not.
        confidence_level: How sure the explanation is. The checks can only make
            it lower.
        uncertainty_note: What is not clear.
        used_knowledge_ids: The chunks that the explanation is based on, in the
            order in which the model got them.
        is_deadline_dropped: Whether the model gave a deadline that the letter
            does not prove. Then the user is asked to check the letter.
        dropped_due_date_count: How many dates of actions the letter does not
            print. The actions themselves stay.
    """

    summary: str
    required_actions: tuple[LetterRequiredAction, ...]
    deadline: LetterHeaderDeadline | None
    reply_needed: bool
    reply_needed_reason: str | None
    confidence_level: ExplanationConfidenceLevel
    uncertainty_note: str | None
    used_knowledge_ids: tuple[UUID, ...]
    is_deadline_dropped: bool
    dropped_due_date_count: int


# The classes below are the form that the model must write. Their docstrings
# and descriptions go to the model inside the JSON schema.

# The model must always write these values, so the schema allows no `null`. If
# it does so anyway, only this one entry is dropped and not the whole letter.
_RequiredText = Annotated[str | None, WithJsonSchema({"type": "string"})]


class SenderAnswer(LlmAnswer):
    """Who wrote the letter."""

    authority_name: str | None = Field(
        default=None, description="Name of the authority as printed, or null."
    )
    department: str | None = Field(
        default=None, description="Department or team as printed, or null."
    )
    officer_name: str | None = Field(
        default=None, description="Name of the officer as printed, or null."
    )
    phone: str | None = Field(
        default=None, description="Phone number of the sender as printed, or null."
    )
    email: str | None = Field(
        default=None, description="Email address of the sender as printed, or null."
    )
    address: str | None = Field(
        default=None,
        description="Postal address of the sender with its line breaks, or null.",
    )


class ReceiverAnswer(LlmAnswer):
    """Who got the letter."""

    name: str | None = Field(
        default=None, description="Name of the receiver as printed, or null."
    )
    address: str | None = Field(
        default=None,
        description="Postal address of the receiver with its line breaks, or null.",
    )


class DeadlineAnswer(LlmAnswer):
    """One deadline with a printed date."""

    date: _RequiredText = Field(
        default=None, description="The printed date in the form YYYY-MM-DD."
    )
    quote: _RequiredText = Field(
        default=None,
        description="The exact German words of the letter that name this date.",
    )


class ReferenceNumberAnswer(LlmAnswer):
    """One reference number."""

    kind: Annotated[
        str | None,
        WithJsonSchema(
            {"type": "string", "enum": [kind.value for kind in ReferenceNumberKind]}
        ),
    ] = Field(
        default=None, description="Kind of the number; other when none of them fits."
    )
    label: _RequiredText = Field(
        default=None, description="The printed label in front of the number."
    )
    value: _RequiredText = Field(
        default=None, description="The number exactly as printed."
    )


class HeaderAnswer(LlmAnswer):
    """The facts at the top of the letter."""

    sender: SenderAnswer = Field(description="Who wrote the letter.")
    receiver: ReceiverAnswer = Field(description="Who got the letter.")
    letter_date: str | None = Field(
        default=None,
        description="Date of the letter in the form YYYY-MM-DD, or null.",
    )
    deadlines: list[DeadlineAnswer] = Field(
        description="Every deadline that has a printed date; empty when none."
    )
    reference_numbers: list[ReferenceNumberAnswer] = Field(
        description="Every reference number of the letter; empty when none."
    )


class LetterReadingAnswer(LlmAnswer):
    """The text and the facts of one letter."""

    extracted_text: str = Field(
        description="All text of all pages with its line breaks; empty when no "
        "text is readable."
    )
    header: HeaderAnswer = Field(description="The facts at the top of the letter.")
    detected_topic: str | None = Field(
        default=None, description="Topic of the letter in a few German words, or null."
    )
    search_queries: list[str] = Field(
        default_factory=list,
        description="2 to 3 German search queries about the topic, without "
        "personal data.",
    )
    readability: Annotated[
        str | None,
        WithJsonSchema(
            {"type": "string", "enum": [level.value for level in LetterReadability]}
        ),
    ] = Field(default=None, description="How well the pages can be read.")


class TranslationSegmentAnswer(LlmAnswer):
    """One piece of a paragraph."""

    text: str = Field(
        description="Bengali text with its spaces, or one reference number exactly "
        "as printed."
    )
    reference_value: str | None = Field(
        default=None,
        description="The same reference number when the piece is one, else null.",
    )


class TranslationParagraphAnswer(LlmAnswer):
    """One paragraph of the letter."""

    segments: list[TranslationSegmentAnswer] = Field(
        description="The pieces of the paragraph in their order."
    )


class LetterTranslationAnswer(LlmAnswer):
    """The complete Bengali translation of one letter."""

    paragraphs: list[TranslationParagraphAnswer] = Field(
        description="All paragraphs in the order of the letter."
    )


class AuthorityRecognitionAnswer(LlmAnswer):
    """Which supported authority wrote the letter."""

    # No default value: `null` ends the letter for good, so a missing value must
    # never look like `null`.
    authority_id: str | None = Field(
        description="An id from the result of list_authorities, or null when no "
        "authority of the list wrote the letter."
    )
    confidence_level: Annotated[
        str | None,
        WithJsonSchema(
            {
                "type": "string",
                "enum": [level.value for level in AuthorityRecognitionConfidence],
            }
        ),
    ] = Field(
        default=None,
        description="low when two authorities of the list still fit, else high.",
    )
    reason: str | None = Field(
        default=None,
        description="One short sentence: which name or topic decided it.",
    )


class RequiredActionAnswer(LlmAnswer):
    """One thing that the reader must do."""

    action: _RequiredText = Field(
        default=None, description="What to do, in one or two short Bengali sentences."
    )
    needed_documents: list[str] = Field(
        default_factory=list,
        description="The documents that are needed for it; empty when none.",
    )
    due_date: str | None = Field(
        default=None,
        description="Until when, in the form YYYY-MM-DD, only when the letter "
        "prints this date; else null.",
    )


class LetterExplanationAnswer(LlmAnswer):
    """The Bengali explanation of one letter."""

    summary: str = Field(
        description="What the letter says and wants, in simple Bengali."
    )
    # No default values: a model that forgets one of these three fields has not
    # said "no action", "no deadline" or "no reply".
    required_actions: list[RequiredActionAnswer] = Field(
        description="What the reader must do; empty when nothing."
    )
    deadline: DeadlineAnswer | None = Field(
        description="The most important deadline with a printed date, or null."
    )
    reply_needed: bool = Field(description="Whether the letter wants a reply.")
    reply_needed_reason: str | None = Field(
        default=None, description="Why a reply is needed or not, in Bengali."
    )
    confidence_level: Annotated[
        str | None,
        WithJsonSchema(
            {
                "type": "string",
                "enum": [level.value for level in ExplanationConfidenceLevel],
            }
        ),
    ] = Field(default=None, description="How sure you are about the explanation.")
    uncertainty_note: str | None = Field(
        default=None, description="What is not clear, in Bengali, or null."
    )
    used_knowledge_ids: list[str] = Field(
        default_factory=list,
        description="The ids of the knowledge blocks that you used; empty when none.",
    )
