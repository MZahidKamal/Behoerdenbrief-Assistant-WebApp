"""Unit tests: how the task for knowledge sources is built (ARCHITECTURE §7.3)."""

import allure
import pytest

from app.core.config import InvalidSettingsError, load_settings
from app.features.knowledge.constants import (
    INDEX_KNOWLEDGE_SOURCE_TASK_NAME,
    INDEXING_TIMEOUT_SECONDS,
    MAX_EMBEDDING_SECONDS,
    IndexingStatus,
)
from app.features.knowledge.tasks import (
    KNOWLEDGE_SOURCE_INDEXING,
    build_ingestion_tools,
    index_knowledge_source,
)
from app.features.knowledge.text_chunking import ChunkSizes
from app.integrations.crawler.web_crawler import MAX_CRAWL_SECONDS
from app.integrations.malware_scanner.base import MalwareScannerAdapter
from app.integrations.storage.base import StorageAdapter
from app.worker.background_tasks import get_background_tasks
from app.worker.celery_app import celery_app

pytestmark = [allure.feature("knowledge")]

TASK_STORY = "ARCHITECTURE §7.3"


def test_build_ingestion_tools_uses_the_settings() -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: a missing provider is a problem only when it is needed.
    settings = load_settings(environment_file=None).model_copy(
        update={
            "llm_provider": None,
            "chunk_target_tokens": 300,
            "chunk_max_tokens": 400,
            "chunk_overlap_tokens": 20,
        }
    )

    # Act
    tools = build_ingestion_tools(settings)

    # Assert
    assert isinstance(tools.storage_adapter, StorageAdapter)
    assert isinstance(tools.malware_scanner, MalwareScannerAdapter)
    assert tools.chunk_sizes == ChunkSizes(
        target_tokens=300, max_tokens=400, overlap_tokens=20
    )
    with pytest.raises(InvalidSettingsError):
        tools.build_embedding_model()


def test_one_kind_of_work_stands_for_all_types_of_sources() -> None:
    allure.dynamic.story(TASK_STORY)

    # Act
    knowledge_tasks = [
        (task.name, work_kind)
        for task, work_kind in get_background_tasks(celery_app)
        if work_kind.status_column is KNOWLEDGE_SOURCE_INDEXING.status_column
    ]

    # Assert
    assert knowledge_tasks == [
        (INDEX_KNOWLEDGE_SOURCE_TASK_NAME, KNOWLEDGE_SOURCE_INDEXING)
    ]
    assert index_knowledge_source.name == INDEX_KNOWLEDGE_SOURCE_TASK_NAME
    assert set(KNOWLEDGE_SOURCE_INDEXING.open_statuses) == {
        IndexingStatus.PENDING,
        IndexingStatus.PROCESSING,
    }


def test_time_limit_of_the_task_holds_all_its_parts() -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: seconds. The clock of the crawl runs on while a document is
    # scanned and read, so only the last document comes after its limit.
    last_scan = 185
    last_extraction = 50
    save = 120

    # Act
    needed_seconds = (
        MAX_CRAWL_SECONDS + last_scan + last_extraction + MAX_EMBEDDING_SECONDS + save
    )

    # Assert: the hard limit of Celery comes a little later, and both stay
    # below 30 minutes.
    hard_limit = index_knowledge_source.time_limit
    assert hard_limit is not None
    assert needed_seconds <= INDEXING_TIMEOUT_SECONDS < hard_limit < 30 * 60
