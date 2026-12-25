"""Fixed values of the `letters` feature (DATA_MODEL §3.5, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/letters/`).
"""

from enum import StrEnum


class LetterKind(StrEnum):
    """How a letter came into the app (PRD U-08, C-04).

    An `UPLOADED` letter has pages that the AI reads. A `COMPOSED` letter is
    made from a case, so it has no pages and is ready at once.
    """

    UPLOADED = "uploaded"
    COMPOSED = "composed"


class LetterProcessingStatus(StrEnum):
    """The state of the background work on a letter (DATA_MODEL §11)."""

    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class LetterProcessingStep(StrEnum):
    """What the background work does at this moment (ARCHITECTURE §7.1).

    A failed letter can still have its last step. So the step has a meaning only
    while the status is `PROCESSING`.
    """

    SCANNING = "scanning"
    READING = "reading"
    TRANSLATING = "translating"
    ANALYSING = "analysing"


class AuthorityRecognitionConfidence(StrEnum):
    """How sure the AI is about the authority of a letter (RAG §7.9)."""

    HIGH = "high"
    LOW = "low"


class LetterErrorCode(StrEnum):
    """Why the work on a letter failed (API_DESIGN §3.4).

    `INTERNAL_ERROR` has the same value as in `CommonErrorCode`: the background
    work stores it when no other code fits (MEMORY D-273).
    """

    MALWARE_DETECTED = "malware_detected"
    LETTER_UNREADABLE = "letter_unreadable"
    AUTHORITY_NOT_SUPPORTED = "authority_not_supported"
    TRANSACTION_LIMIT_REACHED = "transaction_limit_reached"
    INVALID_LLM_OUTPUT = "invalid_llm_output"
    LLM_UNAVAILABLE = "llm_unavailable"
    INTERNAL_ERROR = "internal_error"


class LetterPageContentType(StrEnum):
    """The type of a stored page, as the browser gets it (DATA_MODEL §3.5)."""

    JPEG = "image/jpeg"
    PNG = "image/png"
    HEIC = "image/heic"
    PDF = "application/pdf"


class ExplanationConfidenceLevel(StrEnum):
    """How sure the AI is about its explanation of a letter (RAG §8.2)."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
