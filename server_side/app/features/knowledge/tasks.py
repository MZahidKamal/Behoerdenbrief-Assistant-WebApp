"""Background tasks of the `knowledge` feature (ARCHITECTURE §7.3).

Beat sends the daily job. Its time is in `BEAT_SCHEDULE`
(`app/worker/celery_app.py`).
"""

from functools import partial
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
from app.features.knowledge.ingestion_service import (
    IngestionTools,
    index_source,
    record_tokens_of_failed_source,
)
from app.features.knowledge.models import KnowledgeSource
from app.features.knowledge.text_chunking import ChunkSizes
from app.integrations.crawler.web_crawler import build_web_crawler
from app.integrations.embeddings.model import build_embedding_model
from app.integrations.malware_scanner.clamd import ClamdMalwareScannerAdapter
from app.integrations.storage.base import StorageAdapter
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.worker.background_tasks import create_background_task
from app.worker.celery_app import (
    DELETE_UNUSED_SOURCE_FILES_TASK_NAME,
    celery_app,
)
from app.worker.task_base import run_async

# Enough to list and delete many files, also when the storage is slow.
DELETE_FILES_TIMEOUT_SECONDS = 4 * 60.0
DELETE_FILES_TIME_LIMIT_SECONDS = 5 * 60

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


index_knowledge_source = create_background_task(
    celery_app,
    name=INDEX_KNOWLEDGE_SOURCE_TASK_NAME,
    work_kind=KNOWLEDGE_SOURCE_INDEXING,
    service_function=_index_source,
    failure_function=record_tokens_of_failed_source,
    timeout_seconds=INDEXING_TIMEOUT_SECONDS,
)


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
