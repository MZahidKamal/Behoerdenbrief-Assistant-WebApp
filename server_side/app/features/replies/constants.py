"""Fixed values of the `replies` feature (DATA_MODEL §3.6, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/replies/`).
"""

from enum import StrEnum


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


class ChatMessageErrorCode(StrEnum):
    """Why the work on a chat answer failed (API_DESIGN §3.4)."""

    INVALID_LLM_OUTPUT = "invalid_llm_output"
    LLM_UNAVAILABLE = "llm_unavailable"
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
