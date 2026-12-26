"""Fixed values of the `letters` feature (DATA_MODEL §3.5, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/letters/`).
"""

from datetime import date, timedelta
from enum import StrEnum
from typing import Final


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


# The user can start the work again after these errors (API_DESIGN §3.4). After
# the others, the same pages would fail again.
RETRYABLE_LETTER_ERROR_CODES: Final = frozenset(
    {
        LetterErrorCode.INVALID_LLM_OUTPUT,
        LetterErrorCode.LLM_UNAVAILABLE,
        LetterErrorCode.INTERNAL_ERROR,
    }
)

# The work reaches these steps and errors only when every page has passed the
# malware scan. `INTERNAL_ERROR` and `LETTER_UNREADABLE` are not here on purpose:
# they can come before or during the scan. Only `is_letter_scanned` uses them.
STEPS_AFTER_MALWARE_SCAN: Final = frozenset(
    {
        LetterProcessingStep.READING,
        LetterProcessingStep.TRANSLATING,
        LetterProcessingStep.ANALYSING,
    }
)
ERROR_CODES_AFTER_MALWARE_SCAN: Final = frozenset(
    {
        LetterErrorCode.AUTHORITY_NOT_SUPPORTED,
        LetterErrorCode.TRANSACTION_LIMIT_REACHED,
        LetterErrorCode.INVALID_LLM_OUTPUT,
        LetterErrorCode.LLM_UNAVAILABLE,
    }
)

# A deadline of the user outside this range is a typing error, for example the
# year 0226.
EARLIEST_USER_DEADLINE: Final = date(2000, 1, 1)
LATEST_USER_DEADLINE: Final = date(2100, 12, 31)

# The only field of the upload form (API_DESIGN §4.5).
LETTER_PAGES_FIELD_NAME: Final = "pages"

# The time for the whole body of an upload, from the first read. A slow client
# keeps one of the few upload places, but never longer than this.
LETTER_BODY_TIMEOUT_SECONDS: Final = 120.0

# The time to encrypt and store all files of one upload together. The adapter
# has its own limit per file, and ten slow files would add up.
LETTER_STORAGE_TIMEOUT_SECONDS: Final = 120.0

# The header with the random key of an upload (API_DESIGN §4.5). A second
# request with the same key gets the letter of the first one.
UPLOAD_KEY_HEADER_NAME: Final = "Idempotency-Key"

# A letter without its files is older than this only when the server died during
# the upload. A running upload needs at most 2 minutes to store its files and 1
# minute to delete them after a failure; 1 minute is in reserve.
LONGEST_UPLOAD_DURATION: Final = timedelta(minutes=4)

# The full name of the background task. The service cannot import it from
# `tasks.py`, because that module imports the worker.
PROCESS_LETTER_TASK_NAME: Final = "app.features.letters.tasks.process_letter"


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
