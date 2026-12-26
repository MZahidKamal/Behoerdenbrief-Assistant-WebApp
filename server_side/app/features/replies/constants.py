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
