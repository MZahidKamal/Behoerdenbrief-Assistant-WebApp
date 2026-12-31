"""Background tasks of the `knowledge` feature (ARCHITECTURE §7.3).

Beat sends the two periodic jobs. Their times are in `BEAT_SCHEDULE`
(`app/worker/celery_app.py`).
"""

import logging
from functools import partial
from http import HTTPStatus
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkKind
from app.core.config import Settings, get_settings
from app.core.date_and_time import SystemClock
from app.features.knowledge import upkeep_service
from app.features.knowledge.constants import (
    INDEX_KNOWLEDGE_SOURCE_TASK_NAME,
    INDEXING_TIMEOUT_SECONDS,
    IndexingStatus,
    KnowledgeSourceErrorCode,
)
from app.features.knowledge.document_reading import DocumentNotUsableError
from app.features.knowledge.ingestion_service import (
    IngestionTools,
    finish_failed_source,
    index_source,
)
from app.features.knowledge.models import KnowledgeSource
from app.features.knowledge.text_chunking import ChunkSizes
from app.integrations.crawler.base import CrawlFailedError, CrawlFailureReason
from app.integrations.crawler.web_crawler import build_web_crawler
from app.integrations.embeddings.model import build_embedding_model
from app.integrations.malware_scanner.clamd import ClamdMalwareScannerAdapter
from app.integrations.storage.base import StorageAdapter
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.worker.background_tasks import create_background_task
from app.worker.celery_app import (
    DELETE_UNUSED_SOURCE_FILES_TASK_NAME,
    RECRAWL_DUE_SOURCES_TASK_NAME,
    celery_app,
)
from app.worker.task_base import run_async

# Enough for the locks of 5 rows, also when the database is slow. The hard
# limit of Celery also ends a run that hangs while it sends to Redis.
RECRAWL_TIMEOUT_SECONDS = 30.0
RECRAWL_TIME_LIMIT_SECONDS = 4 * 60

# Enough to list and delete many files, also when the storage is slow.
DELETE_FILES_TIMEOUT_SECONDS = 4 * 60.0
DELETE_FILES_TIME_LIMIT_SECONDS = 5 * 60

logger = logging.getLogger(__name__)

# All types of sources share one status column, so they are one kind of work.
# With a kind for each type, the job for stuck work would start the wrong one
# (RULES §4.4, MEMORY D-274).
KNOWLEDGE_SOURCE_INDEXING = BackgroundWorkKind(
    name="knowledge_source_indexing",
    id_column=KnowledgeSource.id,
    status_column=KnowledgeSource.indexing_status,
    start_count_column=KnowledgeSource.work_start_count,
    updated_at_column=KnowledgeSource.updated_at,
    error_code_column=KnowledgeSource.error_code,
    error_codes=frozenset(KnowledgeSourceErrorCode),
    waiting_status=IndexingStatus.PENDING,
    running_status=IndexingStatus.PROCESSING,
    done_status=IndexingStatus.INDEXED,
    failed_status=IndexingStatus.FAILED,
)


def build_storage_adapter(settings: Settings) -> StorageAdapter:
    """Build the adapter of the real storage. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        A new adapter.
    """
    return SupabaseStorageAdapter(
        str(settings.supabase_url), settings.supabase_secret_key
    )


def build_ingestion_tools(settings: Settings) -> IngestionTools:
    """Build the real outside parts of the indexing. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        New parts for one run.
    """
    clock = SystemClock()
    return IngestionTools(
        storage_adapter=build_storage_adapter(settings),
        malware_scanner=ClamdMalwareScannerAdapter(
            settings.malware_scanner_host, settings.malware_scanner_port, clock
        ),
        web_crawler=build_web_crawler(settings),
        # Later, because a missing setting must not stop unchanged sources.
        build_embedding_model=partial(build_embedding_model, settings),
        chunk_sizes=ChunkSizes(
            target_tokens=settings.chunk_target_tokens,
            max_tokens=settings.chunk_max_tokens,
            overlap_tokens=settings.chunk_overlap_tokens,
        ),
        clock=clock,
    )


async def _index_source(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> None:
    await index_source(
        database_session,
        knowledge_source_id,
        tools=build_ingestion_tools(get_settings()),
    )


async def _finish_failed_source(
    database_session: AsyncSession, knowledge_source_id: UUID, error: Exception
) -> None:
    await finish_failed_source(
        database_session, knowledge_source_id, error, now=SystemClock().now()
    )


def _is_expected_failure(error: Exception) -> bool:
    # A page that is gone and a broken PDF are no mistake of our app. The admin
    # sees the error code of the source. Every other reason stays an `ERROR`,
    # for example a site that refuses our crawler.
    if isinstance(error, CrawlFailedError):
        return (
            error.reason == CrawlFailureReason.UNEXPECTED_STATUS
            and error.status_code in {HTTPStatus.NOT_FOUND, HTTPStatus.GONE}
        )
    return (
        isinstance(error, DocumentNotUsableError)
        and error.code == KnowledgeSourceErrorCode.PDF_NOT_READABLE
    )


index_knowledge_source = create_background_task(
    celery_app,
    name=INDEX_KNOWLEDGE_SOURCE_TASK_NAME,
    work_kind=KNOWLEDGE_SOURCE_INDEXING,
    service_function=_index_source,
    failure_function=_finish_failed_source,
    is_expected_failure=_is_expected_failure,
    timeout_seconds=INDEXING_TIMEOUT_SECONDS,
)


@celery_app.task(
    name=RECRAWL_DUE_SOURCES_TASK_NAME,
    shared=False,
    time_limit=RECRAWL_TIME_LIMIT_SECONDS,
)
def recrawl_due_sources() -> None:
    """Start the web pages that must be read again (RAG §10)."""
    knowledge_source_ids = run_async(
        partial(upkeep_service.restart_due_web_pages, now=SystemClock().now()),
        timeout_seconds=RECRAWL_TIMEOUT_SECONDS,
    )
    logger.info(
        "Due web pages wait for the worker again",
        extra={"web_page_count": len(knowledge_source_ids)},
    )
    # Here the rows are committed, so a worker can start at once (RULES §4.2).
    # When Redis is down, the job for stuck work sends the tasks later.
    for knowledge_source_id in knowledge_source_ids:
        index_knowledge_source.delay(str(knowledge_source_id))


@celery_app.task(
    name=DELETE_UNUSED_SOURCE_FILES_TASK_NAME,
    shared=False,
    time_limit=DELETE_FILES_TIME_LIMIT_SECONDS,
)
def delete_unused_source_files() -> None:
    """Delete the stored PDFs that no knowledge source names (SECURITY §7)."""
    run_async(
        partial(
            upkeep_service.delete_unused_source_files,
            storage_adapter=build_storage_adapter(get_settings()),
            now=SystemClock().now(),
        ),
        timeout_seconds=DELETE_FILES_TIMEOUT_SECONDS,
    )
