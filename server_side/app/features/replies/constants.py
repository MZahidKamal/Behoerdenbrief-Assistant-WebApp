"""Fixed values of the `replies` feature (DATA_MODEL §3.6, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/replies/`).
"""

from enum import StrEnum
from typing import Final


class GenerationStatus(StrEnum):
    """The state of the work on a preview or a German letter (DATA_MODEL §11)."""

    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class ReplyPreviewErrorCode(StrEnum):
    """Why the work on a Bengali preview failed (API_DESIGN §3.4).

    `INTERNAL_ERROR` has the same value as in `CommonErrorCode`: the background
    work stores it when no other code fits (MEMORY D-273).
    """

    INVALID_LLM_OUTPUT = "invalid_llm_output"
    LLM_UNAVAILABLE = "llm_unavailable"
    INTERNAL_ERROR = "internal_error"


class ChatSenderRole(StrEnum):
    """Who wrote a chat message."""

    USER = "user"
    ASSISTANT = "assistant"


class ChatKind(StrEnum):
    """Which chat a message belongs to (MEMORY D-254).

    `EXPLANATION` is the letter chat next to the translation (PRD E-14).
    `REPLY` is the chat next to the Bengali preview (PRD R-02).
    """

    EXPLANATION = "explanation"
    REPLY = "reply"


class ChatMessageStatus(StrEnum):
    """The state of the work on a chat answer (DATA_MODEL §11).

    A message of the user is always `READY`, because nothing works on it.
    """

    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class ChatAnswerBasis(StrEnum):
    """What a chat answer is based on (RAG §7.5)."""

    OFFICIAL_SOURCES = "official_sources"
    LETTER = "letter"
    BOTH = "both"
    NOT_FOUND = "not_found"


class RepliesErrorCode(StrEnum):
    """Error codes of the API answers of this feature (API_DESIGN §3.3)."""

    CHAT_MESSAGE_LIMIT_REACHED = "chat_message_limit_reached"
    LETTER_USAGE_LIMIT_REACHED = "letter_usage_limit_reached"
    HEADER_NOT_CONFIRMED = "header_not_confirmed"
    RECIPIENT_ADDRESS_MISSING = "recipient_address_missing"


class ChatMessageErrorCode(StrEnum):
    """Why the work on a chat answer failed (API_DESIGN §3.4)."""

    INVALID_LLM_OUTPUT = "invalid_llm_output"
    LLM_UNAVAILABLE = "llm_unavailable"
    # The answer has a new preview, but the old one is not the same any more.
    PREVIEW_CHANGED = "preview_changed"
    # The letter has used its AI work while this answer was waiting.
    LETTER_USAGE_LIMIT_REACHED = "letter_usage_limit_reached"
    INTERNAL_ERROR = "internal_error"


class DocumentStatus(StrEnum):
    """The state of a German letter: `draft` → `locked` → `sent`, no way back.

    `LOCKED` means that the user downloaded the letter or got it by email.
    `SENT` means that the user entered the sending date (PRD R-10).
    """

    DRAFT = "draft"
    LOCKED = "locked"
    SENT = "sent"


class DeliveryMethod(StrEnum):
    """How the user got a version for the first time. This locked it."""

    DOWNLOAD = "download"
    EMAIL = "email"


class EmailDeliveryStatus(StrEnum):
    """The state of the email with a version (DATA_MODEL §11).

    There is no `processing`: the row stays `QUEUED` while the email is sent.
    """

    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"


class ReplyDocumentErrorCode(StrEnum):
    """Why the work on a German letter failed (API_DESIGN §3.4)."""

    INVALID_LLM_OUTPUT = "invalid_llm_output"
    LLM_UNAVAILABLE = "llm_unavailable"
    PDF_RENDERING_FAILED = "pdf_rendering_failed"
    INTERNAL_ERROR = "internal_error"


class GermanLetterPlaceholder(StrEnum):
    """The only placeholders of a German letter (SECURITY §9.1).

    The model never gets the data of the user. It writes one of these instead,
    and the backend fills it in.
    """

    SENDER_FULL_NAME = "{{SENDER_FULL_NAME}}"
    SENDER_ADDRESS = "{{SENDER_ADDRESS}}"
    CITY_AND_DATE = "{{CITY_AND_DATE}}"


# The Bengali preview (RAG §7.5, §8.1). A page of a letter has about 3,000
# characters, and a reply to an authority needs at most two pages. A longer text
# is refused and never cut: the user would not see that its end is missing.
MAX_REPLY_PREVIEW_CHARACTERS: Final = 6_000
# More questions would scare the user away, and one question is one sentence.
MAX_OPEN_QUESTIONS: Final = 10
MAX_OPEN_QUESTION_CHARACTERS: Final = 300
REPLY_PREVIEW_TEMPERATURE: Final = 0.2
# The largest preview with all questions has 9,000 Bengali characters, at most
# 9,000 tokens. The rest is for the hidden thinking, which counts too. T-150 and
# T-151 measure all three values with real models.
REPLY_PREVIEW_MAX_OUTPUT_TOKENS: Final = 16_000
# The full name of the task in `tasks.py`. A service sends it by this name,
# because it must not import a task.
CREATE_REPLY_PREVIEW_TASK_NAME: Final = (
    "app.features.replies.tasks.create_reply_preview"
)

# The reply chat (RAG §7.5, §7.8). Exactly these tools: without one of them the
# model could not do what its prompt says.
REPLY_CHAT_TOOL_NAMES: Final = frozenset(
    {"search_official_sources", "get_letter_details", "update_reply_preview"}
)
# The letter chat never changes the reply, so it has no tool for that. The length,
# the temperature and the output limit below count for both chats.
EXPLANATION_CHAT_TOOL_NAMES: Final = frozenset(
    {"search_official_sources", "get_letter_details"}
)
# A question of the user, counted after the cleaning (RAG §8.3). It is a part of
# the API contract, so it is no setting.
REPLY_CHAT_MESSAGE_MAX_CHARACTERS: Final = 1_000
# The full name of the task in `tasks.py`. A service sends it by this name,
# because it must not import a task. One task works for both chats.
ANSWER_CHAT_MESSAGE_TASK_NAME: Final = "app.features.replies.tasks.answer_chat_message"
# As long as the longest summary of a letter. A chat answer is much shorter.
MAX_CHAT_ANSWER_CHARACTERS: Final = 4_000
REPLY_CHAT_TEMPERATURE: Final = 0.4
# One round writes an answer (4,000 tokens) or a tool call with the largest
# preview and all questions (9,000 tokens). The rest is for the hidden thinking.
REPLY_CHAT_MAX_OUTPUT_TOKENS: Final = 16_000

# The German letter (RAG §7.6, §8.1). A subject has at most two printed lines.
MAX_GERMAN_SUBJECT_CHARACTERS: Final = 150
# German can be a third longer than the largest preview. The PDF then has about
# three pages.
MAX_GERMAN_BODY_CHARACTERS: Final = 8_000
# Many tiny paragraphs would fill many pages and still be under the limit above.
MAX_GERMAN_BODY_PARAGRAPHS: Final = 40
MAX_GERMAN_ATTACHMENTS: Final = 20
MAX_GERMAN_ATTACHMENT_CHARACTERS: Final = 200
# A shorter reference number, such as "12", would be found by chance in a date
# or in an amount.
MIN_CHECKED_REFERENCE_NUMBER_SIGNS: Final = 5
GERMAN_LETTER_TEMPERATURE: Final = 0.2
# The largest letter has 12,000 German characters, about 4,000 tokens. The rest
# is for the hidden thinking.
GERMAN_LETTER_MAX_OUTPUT_TOKENS: Final = 12_000
