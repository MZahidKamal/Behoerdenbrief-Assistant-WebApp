"""Background tasks of the `knowledge` feature (ARCHITECTURE §7.3)."""

from functools import partial
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkKind
from app.core.config import Settings, get_settings
from app.core.date_and_time import SystemClock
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
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.worker.background_tasks import create_background_task
from app.worker.celery_app import celery_app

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


def build_ingestion_tools(settings: Settings) -> IngestionTools:
    """Build the real outside parts of the indexing. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        New parts for one run.
    """
    clock = SystemClock()
    return IngestionTools(
        storage_adapter=SupabaseStorageAdapter(
            str(settings.supabase_url), settings.supabase_secret_key
        ),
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
