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
