"""Fixed values of the `knowledge` feature (DATA_MODEL §3.3, §10).

The values match the CHECK constraints of the tables. Tests compare them with
the database (`tests/integration/features/knowledge/`).
"""

from datetime import timedelta
from enum import StrEnum
from typing import Final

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

    The status alone never hides a source from the search: its good chunks stay
    while it is read again, and after most failures (RAG §6.1).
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
    PDF_NOT_READABLE = "pdf_not_readable"
    MALWARE_DETECTED = "malware_detected"
    EMPTY_CONTENT = "empty_content"
    EMBEDDING_FAILED = "embedding_failed"
    INTERNAL_ERROR = "internal_error"


# How often the worker reads a web page again, in days (API_DESIGN §5.4). The
# default holds until an admin saves a value for the first time.
RECRAWL_INTERVAL_SETTING_KEY = "recrawl_interval_days"
RECRAWL_INTERVAL_DEFAULT_DAYS = 30
RECRAWL_INTERVAL_MIN_DAYS = 1
RECRAWL_INTERVAL_MAX_DAYS = 365

# How old the text of a web page may be in the search. The limit is the larger
# of the first value and "re-crawl interval + the second value". So a healthy
# page never disappears, and a broken one has some weeks for new tries. PDF and
# text sources have no limit, because only an admin changes them (RAG §6.1).
MIN_WEB_PAGE_AGE_LIMIT: Final = timedelta(days=60)
WEB_PAGE_AGE_RESERVE: Final = timedelta(days=30)

# The longest query that a model or an MCP client can send to the search tool.
# It is a security rule and no setting, and the model reads it in the JSON
# schema of the tool (SECURITY §10a, MEMORY D-333).
TOOL_SEARCH_QUERY_MAX_CHARACTERS: Final = 500

# How long the search tool waits for a lock when it saves its paid tokens. A
# caller that holds a lock on the transaction row waits for the tool itself, so
# without this limit both would wait for ever (MEMORY D-333).
TOKEN_USAGE_LOCK_TIMEOUT: Final = timedelta(seconds=5)

# The longest PDF of a source. Official brochures are much longer than a
# letter, which has at most 10 pages (API_DESIGN §5.3, MEMORY D-220).
MAX_KNOWLEDGE_SOURCE_PDF_PAGES = 500

# The one task for all types of sources (ARCHITECTURE §7.3). The routes send it
# by this name, because the API never imports a task (MEMORY D-330).
INDEX_KNOWLEDGE_SOURCE_TASK_NAME: Final = (
    "app.features.knowledge.tasks.index_knowledge_source"
)

# One vector needs about 24 KB of memory while the worker holds it, so 5,000
# chunks need about 120 MB.
MAX_CHUNKS_PER_SOURCE: Final = 5_000

# All embeddings of one source together. When they take longer, the source
# fails, and it is not tried again, because a second try costs the money again.
MAX_EMBEDDING_SECONDS: Final = 600.0

# The time limit of the task. The longest way is a web page: the crawl with the
# work between its documents (600 seconds, its clock runs on during a scan), the
# last document (185 for its scan and 50 for its text), the embeddings (600) and
# the save (120). Together these are 1,555 seconds.
INDEXING_TIMEOUT_SECONDS: Final = 1_700

# A linked PDF that fails again and again for a short time keeps its old chunks
# only so long. After that its content is too old to trust (RAG §4).
MAX_KEPT_DOCUMENT_AGE: Final = timedelta(days=30)

# When a web page is read again after a final failure. When the run has used
# tokens or failed at the embeddings, every new try can cost money, so it waits
# longer (RAG §10).
RECRAWL_WAIT_AFTER_FAILURE: Final = timedelta(days=1)
RECRAWL_WAIT_AFTER_COSTLY_FAILURE: Final = timedelta(days=7)

# How many web pages one run of the hourly job starts. One crawl can hold a
# worker process for many minutes, and letters must not wait behind it.
MAX_RECRAWLS_PER_RUN: Final = 5

# A file without a source is deleted only when it is older than this. A younger
# one can belong to an upload that has not saved its row yet (SECURITY §7).
MIN_UNUSED_FILE_AGE: Final = timedelta(hours=24)

# The safety brake of the cleaning job. More files without a source than this
# look like a wrong database or a wrong storage, so nothing is deleted then.
MAX_UNUSED_FILES: Final = 20
MAX_UNUSED_FILE_SHARE: Final = 0.5
MIN_FILES_FOR_SHARE_CHECK: Final = 4


class KnowledgeErrorCode(StrEnum):
    """The own error codes of the admin routes (API_DESIGN §5.3)."""

    KNOWLEDGE_SOURCE_URL_EXISTS = "knowledge_source_url_exists"
    FIELD_NOT_ALLOWED_FOR_SOURCE_TYPE = "field_not_allowed_for_source_type"
    KNOWLEDGE_SOURCE_PDF_TOO_LONG = "knowledge_source_pdf_too_long"
