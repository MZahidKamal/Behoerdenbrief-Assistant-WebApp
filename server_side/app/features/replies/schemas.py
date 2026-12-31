"""Schemas of the `replies` feature: API answers, and the answers of the model.

First come the API answers (API_DESIGN §4.6), then the checked results of the
model, and then the forms that the model must write (RAG §7.5). `repr` shows no
value of them (SECURITY §15).

No API answer has a storage path, the German text, the number that orders the
messages or a count of tokens: they are internal.
"""

import unicodedata
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, ConfigDict, Field, WithJsonSchema
from pydantic_core import PydanticCustomError

from app.core.exceptions import FieldErrorCode
from app.core.hidden_values_model import HiddenValuesModel
from app.features.letters.answer_checks import has_visible_text
from app.features.replies.constants import (
    REPLY_CHAT_MESSAGE_MAX_CHARACTERS,
    ChatAnswerBasis,
    ChatMessageErrorCode,
    ChatMessageStatus,
    ChatSenderRole,
    DeliveryMethod,
    DocumentStatus,
    EmailDeliveryStatus,
    GenerationStatus,
    GermanLetterPlaceholder,
    ReplyDocumentErrorCode,
    ReplyPreviewErrorCode,
)
from app.integrations.llm.answers import LlmAnswer
from app.integrations.llm.prompt_building import remove_dangerous_characters


def clean_question_text(message_text: str) -> str:
    """Clean the question of a user and check its length (RAG §8.3).

    The length counts after the cleaning, so hidden characters neither fill the
    limit nor make an empty question look like a real one (MEMORY D-075).

    Args:
        message_text: The text as the user has sent it.

    Returns:
        The text without hidden characters and without spaces around it.

    Raises:
        PydanticCustomError: `invalid_format`: the text has half of a character.
            `too_short`: nobody would see anything of it. `too_long`: it has
            more than 1,000 characters.
    """
    # Half of a surrogate pair (`Cs`) cannot be encoded, so it cannot be saved.
    if any(unicodedata.category(sign) == "Cs" for sign in message_text):
        raise PydanticCustomError(
            FieldErrorCode.INVALID_FORMAT, "The message has a broken character."
        )
    cleaned_text = remove_dangerous_characters(message_text).strip()
    if not has_visible_text(cleaned_text):
        raise PydanticCustomError(
            FieldErrorCode.TOO_SHORT, "The message must have a visible character."
        )
    if len(cleaned_text) > REPLY_CHAT_MESSAGE_MAX_CHARACTERS:
        raise PydanticCustomError(FieldErrorCode.TOO_LONG, "The message is too long.")
    return cleaned_text


class ReplyChatMessageCreateRequest(HiddenValuesModel):
    """A new question in the reply chat or in the letter chat.

    Attributes:
        message_text: The question, cleaned and checked.
    """

    model_config = ConfigDict(extra="forbid")

    message_text: Annotated[
        str,
        AfterValidator(clean_question_text),
        # The validator checks the limits, so the API description names them here.
        WithJsonSchema(
            {
                "type": "string",
                "minLength": 1,
                "maxLength": REPLY_CHAT_MESSAGE_MAX_CHARACTERS,
            }
        ),
    ]


class ReplyPreviewResponse(HiddenValuesModel):
    """The Bengali preview of a reply.

    Attributes:
        generation_status: The state of the background work.
        error_code: Why the work failed; only for a failed preview.
        preview_text: The text, or `None` while there is none.
        open_questions: What only the user knows; empty without a text.
        updated_at: When the text changed, or `None` while there is none.
    """

    generation_status: GenerationStatus
    error_code: ReplyPreviewErrorCode | None
    preview_text: str | None
    open_questions: list[str]
    updated_at: datetime | None


class UsedSourceResponse(HiddenValuesModel):
    """One official source of an answer.

    Attributes:
        title: The title when the answer was written.
        url: The link, or `None` for a source without one.
        is_still_available: `False` when the source has changed since then or
            is gone. The app then shows "source updated".
    """

    title: str
    url: str | None
    is_still_available: bool


class ReplyChatMessageResponse(HiddenValuesModel):
    """One message of the reply chat or of the letter chat.

    Attributes:
        id: The message id.
        sender_role: Who wrote it.
        message_text: The text, or `None` while the answer is not ready.
        processing_status: The state of the answer. A question is always ready.
        error_code: Why the work failed; only for a failed answer.
        preview_was_updated: Whether this answer changed the preview. In the
            letter chat it is always `False`.
        answer_basis: What a ready answer is based on, else `None`.
        sources: The official sources of a ready answer.
        created_at: When the message was sent.
    """

    id: UUID
    sender_role: ChatSenderRole
    message_text: str | None
    processing_status: ChatMessageStatus
    error_code: ChatMessageErrorCode | None
    preview_was_updated: bool
    answer_basis: ChatAnswerBasis | None
    sources: list[UsedSourceResponse]
    created_at: datetime


class ReplyChatResponse(HiddenValuesModel):
    """One chat of a letter: the reply chat or the letter chat.

    Attributes:
        user_messages_used: The questions of the user in both chats of the
            letter. They count together.
        user_message_limit: The limit of the plan, or `None` for a read-only
            account, which has no plan now.
        is_usage_limit_reached: Whether this letter has used all the AI work
            that it may use. Then no question and no retry is possible any more.
            The preview and the German letter still work.
        messages: The messages of this chat, the oldest first.
    """

    user_messages_used: int
    user_message_limit: int | None
    is_usage_limit_reached: bool
    messages: list[ReplyChatMessageResponse]


class ReplyDraftResponse(HiddenValuesModel):
    """The current draft of the German letter, without its text.

    Attributes:
        id: The document id.
        generation_status: The state of the background work.
        error_code: Why the work failed; only for a failed draft.
        is_outdated: Whether the preview changed after this draft was asked for.
        generation_requested_at: When the user asked for this draft.
    """

    id: UUID
    generation_status: GenerationStatus
    error_code: ReplyDocumentErrorCode | None
    is_outdated: bool
    generation_requested_at: datetime


class ReplyVersionResponse(HiddenValuesModel):
    """One locked version of the German letter.

    Attributes:
        id: The document id.
        version_number: The number, from 1.
        document_status: `locked`, or `sent` with a sending date.
        delivery_method: How the user got the version for the first time.
        locked_at: When this was.
        email_delivery_status: The state of an email, or `None` without one.
        sent_on: The sending date that the user entered.
    """

    id: UUID
    version_number: int
    document_status: DocumentStatus
    delivery_method: DeliveryMethod
    locked_at: datetime
    email_delivery_status: EmailDeliveryStatus | None
    sent_on: date | None


class ReplyStateResponse(HiddenValuesModel):
    """Everything about the reply to one letter (API_DESIGN §4.6).

    Attributes:
        preview: The preview, or `None` when nobody has asked for one.
        chat: The reply chat.
        draft: The current draft, or `None` without one.
        versions: The locked versions by their number.
    """

    preview: ReplyPreviewResponse | None
    chat: ReplyChatResponse
    draft: ReplyDraftResponse | None
    versions: list[ReplyVersionResponse]


class ReplyPreviewResult(HiddenValuesModel):
    """The checked Bengali preview of a reply.

    Attributes:
        preview_text: What the reply will say, with its line breaks.
        open_questions: What only the user knows, at most 10 questions.
    """

    preview_text: str
    open_questions: tuple[str, ...]


class ReplyChatAnswerResult(HiddenValuesModel):
    """The checked answer of a chat. Both chats of a letter use it.

    Attributes:
        answer_text: The answer in Bengali, without the list of what has changed.
            Only together with a new preview, it can be empty. The user gets the text
            of `build_complete_answer_text`, never this one alone.
        answer_basis: What the answer is based on.
        used_knowledge_ids: The chunks behind the answer. Filled exactly when
            the basis is `official_sources` or `both`.
    """

    answer_text: str
    answer_basis: ChatAnswerBasis
    used_knowledge_ids: tuple[UUID, ...]


class GermanLetterResult(HiddenValuesModel):
    """The checked German letter without the parts of the template (RAG §7.6).

    Attributes:
        subject: The subject on one line.
        body_paragraphs: The paragraphs, each on one line.
        attachments: The names of the attachments; empty when there are none.
        used_placeholders: The placeholders that stand in these texts. Our code
            finds them; the model does not name them.
    """

    subject: str
    body_paragraphs: tuple[str, ...]
    attachments: tuple[str, ...]
    used_placeholders: tuple[GermanLetterPlaceholder, ...]


class LetterSenderTexts(HiddenValuesModel):
    """The texts about the sender, each on one line (SECURITY §9.1).

    The template prints them, and the same texts replace the placeholders, so
    the two can never differ. They are not escaped for HTML.

    Attributes:
        full_name: The first name, one space and the last name.
        street_line: The street and the number.
        city_line: The postal code, one space and the city.
        address: Both lines of the address on one line, with a comma.
        city_and_date: The place and the date, such as "Berlin, 03.12.2026".
    """

    full_name: str
    street_line: str
    city_line: str
    address: str
    city_and_date: str


class FilledGermanLetter(HiddenValuesModel):
    """The German letter with the data of the sender, ready for the template.

    Attributes:
        sender: The texts of the sender block, of the line with the place and the
            date, and of the name under the closing.
        subject: The subject on one line.
        body_paragraphs: The paragraphs, each on one line; never empty.
        attachments: The names of the attachments; empty when there are none.
    """

    sender: LetterSenderTexts
    subject: str
    body_paragraphs: tuple[str, ...]
    attachments: tuple[str, ...]


# The classes below are the form that the model must write. Their docstrings
# and descriptions go to the model inside the JSON schema. A field without a
# default value must be there: a forgotten list does not mean "none".


class ReplyPreviewAnswer(LlmAnswer):
    """The Bengali preview of one reply."""

    preview_text: str = Field(
        description="The complete preview in Bengali with its three sections."
    )
    open_questions: list[str] = Field(
        description="Short Bengali questions about what only the user knows; empty "
        "when nothing is missing."
    )


class ReplyChatAnswer(LlmAnswer):
    """One answer in the chat about a letter."""

    answer_text: str = Field(description="The answer in simple Bengali.")
    answer_basis: Annotated[
        str,
        WithJsonSchema(
            {"type": "string", "enum": [basis.value for basis in ChatAnswerBasis]}
        ),
    ] = Field(description="What the answer is based on.")
    used_knowledge_ids: list[str] = Field(
        default_factory=list,
        description="The ids of the knowledge blocks and search results that you "
        "used; empty when none.",
    )


class GermanLetterAnswer(LlmAnswer):
    """The subject and the body of one German letter."""

    subject: str = Field(description="The German subject on one line.")
    body_paragraphs: list[str] = Field(
        description="The German paragraphs in their order, without salutation and "
        "closing."
    )
    attachments: list[str] = Field(
        description="The German names of the attachments; empty when none."
    )
