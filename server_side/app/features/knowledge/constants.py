"""Fixed values of the `knowledge` feature (DATA_MODEL §3.3, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/knowledge/`).
"""

from enum import StrEnum

# How many numbers one embedding has. This is no setting, because the column of
# the database has the same size: another value needs a migration and a new
# index of all sources (DATA_MODEL §6, MEMORY D-218).
EMBEDDING_DIMENSION = 768


class KnowledgeSourceType(StrEnum):
    """Where the text of a source comes from (RAG §3).

    `PDF` is an uploaded file, `TEXT` is a text block that an admin wrote, and
    `URL` is a web page that the worker reads again and again.
    """

    PDF = "pdf"
    TEXT = "text"
    URL = "url"


class IndexingStatus(StrEnum):
    """The state of the background work on a source (DATA_MODEL §11).

    The search uses only sources that are `INDEXED` (RAG §6.1).
    """

    PENDING = "pending"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class KnowledgeSourceErrorCode(StrEnum):
    """Why a source could not be indexed (RAG §4, API_DESIGN §3.4).

    `INTERNAL_ERROR` has the same value as in `CommonErrorCode`: the background
    work stores it when no other code fits (MEMORY D-273).
    """

    ROBOTS_DISALLOWED = "robots_disallowed"
    FETCH_FAILED = "fetch_failed"
    NO_TEXT_LAYER = "no_text_layer"
    EMPTY_CONTENT = "empty_content"
    EMBEDDING_FAILED = "embedding_failed"
    INTERNAL_ERROR = "internal_error"


# How often the worker reads a web page again, in days (API_DESIGN §5.4). The
# default holds until an admin saves a value for the first time.
RECRAWL_INTERVAL_SETTING_KEY = "recrawl_interval_days"
RECRAWL_INTERVAL_DEFAULT_DAYS = 30
RECRAWL_INTERVAL_MIN_DAYS = 1
RECRAWL_INTERVAL_MAX_DAYS = 365

# The longest PDF of a source. Official brochures are much longer than a
# letter, which has at most 10 pages (API_DESIGN §5.3, MEMORY D-220).
MAX_KNOWLEDGE_SOURCE_PDF_PAGES = 500


class KnowledgeErrorCode(StrEnum):
    """The own error codes of the admin routes (API_DESIGN §5.3)."""

    KNOWLEDGE_SOURCE_URL_EXISTS = "knowledge_source_url_exists"
    FIELD_NOT_ALLOWED_FOR_SOURCE_TYPE = "field_not_allowed_for_source_type"
    KNOWLEDGE_SOURCE_PDF_TOO_LONG = "knowledge_source_pdf_too_long"
