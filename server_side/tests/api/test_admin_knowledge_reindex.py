"""API tests: an admin indexes a knowledge source again (T-189).

Who may use the route is tested in `test_admin_knowledge_access.py`.
"""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.knowledge.constants import INDEX_KNOWLEDGE_SOURCE_TASK_NAME
from app.features.knowledge.models import KnowledgeSource
from app.features.knowledge.upkeep_service import restart_due_web_pages
from tests.factories.knowledge import INVENTED_CONTENT_HASH, INVENTED_INDEXING_TIME
from tests.support.admin_requests import (
    fail_every_audit_entry,
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.authenticated_requests import assert_problem
from tests.support.knowledge_requests import (
    build_source_route_path,
    count_chunks,
    read_source,
    save_source,
    wait_until_a_statement_waits,
)
from tests.support.recorded_task_sender import RecordedTaskSender

pytestmark = [allure.feature("knowledge")]

REINDEX_STORY = "API_DESIGN §5.3"

EMBEDDING_MODEL = "fake/invented-embedding-model"


def _build_reindex_path(source_id: UUID) -> str:
    return f"{build_source_route_path(source_id)}/reindex"


async def _read_saved_source(engine: AsyncEngine, source_id: UUID) -> KnowledgeSource:
    source = await read_source(engine, source_id)
    assert source is not None
    return source


@pytest.mark.parametrize("old_status", ["indexed", "failed"])
@pytest.mark.parametrize("source_type", ["text", "pdf", "url"])
async def test_reindex_source_waits_again_and_keeps_its_content(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    source_type: str,
    old_status: str,
) -> None:
    allure.dynamic.story(REINDEX_STORY)

    # Arrange
    admin_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    next_crawl_at = (
        INVENTED_INDEXING_TIME + timedelta(days=30) if source_type == "url" else None
    )
    source_id = await save_source(
        test_database_engine,
        source_type,
        old_status,
        chunk_count=2,
        content_hash=INVENTED_CONTENT_HASH,
        last_indexed_at=INVENTED_INDEXING_TIME,
        embedding_model=EMBEDDING_MODEL,
        next_crawl_at=next_crawl_at,
        work_start_count=4,
    )

    # Act
    response = await server_error_client.post(
        _build_reindex_path(source_id), headers=admin_header
    )

    # Assert: the answer has no text, and only the status values are new.
    assert response.status_code == 202
    assert response.json().get("id") == str(source_id)
    assert response.json().get("indexing_status") == "pending"
    assert response.json().get("error_code") is None
    assert response.json().get("chunk_count") == 2
    assert response.json().get("text_content") is None
    source = await _read_saved_source(test_database_engine, source_id)
    assert (source.indexing_status, source.error_code) == ("pending", None)
    assert source.work_start_count == 0
    assert source.content_hash == INVENTED_CONTENT_HASH
    assert source.embedding_model == EMBEDDING_MODEL
    assert source.next_crawl_at == next_crawl_at
    assert await count_chunks(test_database_engine, source_id) == 2

    # Assert: one task and one audit entry.
    assert task_sender.sent_tasks == [(INDEX_KNOWLEDGE_SOURCE_TASK_NAME, source_id)]
    assert await read_audit_rows(test_database_engine, admin_id) == [
        {
            "action_type": "update",
            "target_table": "knowledge_sources",
            "target_id": str(source_id),
            "change_details": {
                "indexing_status": {"old": old_status, "new": "pending"}
            },
        }
    ]


async def test_reindex_of_a_waiting_source_only_sends_its_task_again(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REINDEX_STORY)

    # Arrange
    admin_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, work_start_count=2)
    before = await _read_saved_source(test_database_engine, source_id)

    # Act
    response = await server_error_client.post(
        _build_reindex_path(source_id), headers=admin_header
    )

    # Assert: not even `updated_at` is new.
    after = await _read_saved_source(test_database_engine, source_id)
    assert response.status_code == 202
    assert after.updated_at == before.updated_at
    assert after.work_start_count == 2
    assert task_sender.sent_tasks == [(INDEX_KNOWLEDGE_SOURCE_TASK_NAME, source_id)]
    assert len(await read_audit_rows(test_database_engine, admin_id)) == 1


async def test_reindex_source_is_refused_while_the_worker_reads_it(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REINDEX_STORY)

    # Arrange
    admin_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, "url", "processing")

    # Act
    response = await server_error_client.post(
        _build_reindex_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    source = await _read_saved_source(test_database_engine, source_id)
    assert source.indexing_status == "processing"
    assert task_sender.sent_tasks == []
    assert await read_audit_rows(test_database_engine, admin_id) == []


async def test_reindex_source_returns_404_when_the_id_is_unknown(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REINDEX_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act
    response = await server_error_client.post(
        _build_reindex_path(uuid4()), headers=admin_header
    )

    # Assert
    assert_problem(response, 404, "not_found", "Knowledge source not found")
    assert task_sender.sent_tasks == []


async def test_reindex_source_changes_nothing_when_the_audit_entry_fails(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("PRD AD-13")

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, "url", "failed")
    fail_every_audit_entry(monkeypatch)

    # Act
    response = await server_error_client.post(
        _build_reindex_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 500
    source = await _read_saved_source(test_database_engine, source_id)
    assert source.indexing_status == "failed"
    assert task_sender.sent_tasks == []


async def test_reindex_source_answers_the_same_when_the_queue_is_down(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, "url", "indexed")
    task_sender.is_unavailable = True

    # Act
    response = await server_error_client.post(
        _build_reindex_path(source_id), headers=admin_header
    )

    # Assert: the job for stuck work finds the waiting source.
    assert response.status_code == 202
    source = await _read_saved_source(test_database_engine, source_id)
    assert source.indexing_status == "pending"


async def test_reindex_waits_for_the_hourly_job_and_changes_nothing_more(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("RAG §10")

    # Arrange: the page is due, and the job has not committed yet.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(
        test_database_engine, "url", "indexed", next_crawl_at=INVENTED_INDEXING_TIME
    )

    # Act
    async with create_session_factory(test_database_engine)() as job_session:
        taken_ids = await restart_due_web_pages(job_session, now=INVENTED_INDEXING_TIME)
        request = asyncio.create_task(
            server_error_client.post(
                _build_reindex_path(source_id), headers=admin_header
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await job_session.commit()
        response = await request

    # Assert: two messages for one row are safe, and the time of the job stays.
    assert taken_ids == [source_id]
    assert response.status_code == 202
    source = await _read_saved_source(test_database_engine, source_id)
    assert source.indexing_status == "pending"
    assert source.next_crawl_at == INVENTED_INDEXING_TIME + timedelta(days=1)
    assert task_sender.sent_tasks == [(INDEX_KNOWLEDGE_SOURCE_TASK_NAME, source_id)]
