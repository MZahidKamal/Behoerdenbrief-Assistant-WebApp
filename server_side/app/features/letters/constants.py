"""Fixed values of the `letters` feature (DATA_MODEL §3.5, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/letters/`).
"""

from collections.abc import Mapping
from datetime import date, timedelta
from enum import StrEnum
from types import MappingProxyType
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

# The header with the random key of an upload or of a letter from a case
# (API_DESIGN §4.5). A second request with the same key gets the letter of the
# first one.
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


class LetterHeaderVersionSource(StrEnum):
    """Who made a header version (DATA_MODEL §3.5).

    `EXTRACTED` comes from the AI, `USER` is a correction of the user, and
    `CASE` is the first version of a composed letter.
    """

    EXTRACTED = "extracted"
    USER = "user"
    CASE = "case"


class LettersErrorCode(StrEnum):
    """The own error codes of the letter routes (API_DESIGN §3.3, §4.5)."""

    HEADER_ALREADY_CONFIRMED = "header_already_confirmed"
    HEADER_VERSION_LIMIT_REACHED = "header_version_limit_reached"


class ReferenceNumberKind(StrEnum):
    """The kind of a reference number in the header (API_DESIGN §1.12)."""

    AKTENZEICHEN = "aktenzeichen"
    KUNDENNUMMER = "kundennummer"
    BG_NUMMER = "bg_nummer"
    VERSICHERTENNUMMER = "versichertennummer"
    OTHER = "other"


# The label of a number that has none on the letter. A header without a label
# could not be saved again by the user.
DEFAULT_REFERENCE_NUMBER_LABELS: Final[Mapping[ReferenceNumberKind, str]] = (
    MappingProxyType(
        {
            ReferenceNumberKind.AKTENZEICHEN: "Aktenzeichen",
            ReferenceNumberKind.KUNDENNUMMER: "Kundennummer",
            ReferenceNumberKind.BG_NUMMER: "BG-Nummer",
            ReferenceNumberKind.VERSICHERTENNUMMER: "Versichertennummer",
            ReferenceNumberKind.OTHER: "Nummer",
        }
    )
)


class LetterReadability(StrEnum):
    """How well the AI could read the pages (RAG §7.5)."""

    GOOD = "good"
    PARTIAL = "partial"
    POOR = "poor"


# The limits of the letter header (API_DESIGN §1.12). The header of the AI and
# the header that a user saves have the same ones, so a user can always save
# the header of the AI again.
MAX_DEPARTMENT_CHARACTERS: Final = 100
MAX_OFFICER_NAME_CHARACTERS: Final = 100
MAX_PHONE_CHARACTERS: Final = 30
MIN_HEADER_EMAIL_CHARACTERS: Final = 3
MAX_HEADER_EMAIL_CHARACTERS: Final = 254
MAX_HEADER_ADDRESS_CHARACTERS: Final = 200
MAX_HEADER_ADDRESS_LINES: Final = 6
MAX_REFERENCE_NUMBERS: Final = 10
MAX_REFERENCE_NUMBER_LABEL_CHARACTERS: Final = 50
MAX_REFERENCE_NUMBER_VALUE_CHARACTERS: Final = 50
MAX_RECEIVER_NAME_CHARACTERS: Final = 100
MAX_DEADLINE_QUOTE_CHARACTERS: Final = 300
# For the deadlines and for the reference numbers of one answer. Each entry is
# searched in the whole letter, so thousands of them would block a worker. The
# entries after these are not checked and count as dropped.
MAX_CHECKED_HEADER_ENTRIES: Final = 50
# The API returns all versions of a header at once, so their number has a limit.
MAX_HEADER_VERSIONS: Final = 100

# A full page of an official letter has about 3,000 to 5,000 characters. So 10
# full pages fit with a reserve.
MAX_EXTRACTED_TEXT_CHARACTERS: Final = 60_000
# Only for the recognition of the authority and for the later steps.
MAX_SENDER_AUTHORITY_NAME_CHARACTERS: Final = 200
MAX_DETECTED_TOPIC_CHARACTERS: Final = 200
MAX_LETTER_SEARCH_QUERIES: Final = 3

# A date on a letter outside this range is a reading error.
EARLIEST_LETTER_DATE: Final = EARLIEST_USER_DEADLINE
LATEST_LETTER_DATE: Final = LATEST_USER_DEADLINE

# How many of 100 letters of a text for the user must be Bengali. The limit is
# low, because names, addresses and official terms stay German. It finds an
# answer that is German or English as a whole.
MIN_BENGALI_LETTER_PERCENT: Final = 20

# The request for the letter reading (RAG §7.3).
MAX_LETTER_PAGE_IMAGES: Final = 10
LETTER_READING_TEMPERATURE: Final = 0.1
# The largest text has 60,000 characters, about 20,000 tokens of German. The
# rest is for the header, the signs of JSON and the hidden thinking, which
# counts too. T-150 measures it with a real model.
LETTER_READING_MAX_OUTPUT_TOKENS: Final = 32_000

# The translation (RAG §7.3, §8.1). Bengali needs about as many characters as
# German, and the meanings in brackets come on top. So twice the largest letter
# is enough for every real translation. A longer one repeats itself or adds
# something. It is refused and never cut, because a cut one looks complete.
MAX_TRANSLATION_CHARACTERS: Final = 2 * MAX_EXTRACTED_TEXT_CHARACTERS
# Different reference numbers in one translation. Each one is searched in the
# whole letter, so thousands of them would block a worker.
MAX_MARKED_REFERENCE_NUMBERS: Final = 50
TRANSLATION_TEMPERATURE: Final = 0.1
# Bengali needs more tokens than German: estimated 0.4 to 1 token for each
# character. A normal letter of 3 pages (10,000 characters) then needs at most
# 12,000 tokens. The largest letter (about 70,000 Bengali characters) needs
# 28,000 to 70,000 and the signs of JSON, so it can be too long. Then the answer
# is not complete and counts as invalid. 64,000 is a value that current models
# allow. T-150 and T-151 measure it with real models.
TRANSLATION_MAX_OUTPUT_TOKENS: Final = 64_000

# The recognition of the authority (RAG §7.8, §7.9). Without exactly these two
# tools, the model could not find out which authorities the app supports.
AUTHORITY_RECOGNITION_TOOL_NAMES: Final = frozenset(
    {"list_authorities", "get_authority_details"}
)
# One or two short sentences. Nobody shows, stores or logs them.
MAX_RECOGNITION_REASON_CHARACTERS: Final = 300
AUTHORITY_RECOGNITION_TEMPERATURE: Final = 0.1
# The answer itself has less than 300 tokens. The rest is for the hidden
# thinking of one round, which counts too.
AUTHORITY_RECOGNITION_MAX_OUTPUT_TOKENS: Final = 8_000

# The explanation (RAG §7.5, §8.1). A summary with more than about one and a
# half pages is no summary, and an action is one or two sentences.
MAX_SUMMARY_CHARACTERS: Final = 4_000
MAX_ACTION_CHARACTERS: Final = 500
MAX_NEEDED_DOCUMENT_CHARACTERS: Final = 200
MAX_UNCERTAINTY_NOTE_CHARACTERS: Final = 1_000
MAX_REPLY_NEEDED_REASON_CHARACTERS: Final = 500
# No real letter asks for so many things. When an answer has more, the user
# would not see all of them, so the explanation counts as not sure.
MAX_REQUIRED_ACTIONS: Final = 20
MAX_NEEDED_DOCUMENTS: Final = 20
EXPLANATION_TEMPERATURE: Final = 0.2
# A normal explanation has 1,000 to 4,000 Bengali characters, at most 4,000
# tokens. The rest is for many actions and for the hidden thinking, which counts
# too. An answer with all fields at their limits would not fit, and no letter
# needs it. T-150 and T-151 measure it with real models.
EXPLANATION_MAX_OUTPUT_TOKENS: Final = 16_000


class ExplanationConfidenceLevel(StrEnum):
    """How sure the AI is about its explanation of a letter (RAG §8.2)."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
