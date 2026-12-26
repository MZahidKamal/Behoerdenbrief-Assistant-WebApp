"""API tests: a new or changed source starts its indexing (ARCHITECTURE §7.3).

What the task does is tested in `tests/tasks/test_index_knowledge_source.py`.
"""

from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.knowledge.constants import INDEX_KNOWLEDGE_SOURCE_TASK_NAME
from app.features.knowledge.models import KnowledgeSource
from tests.support.admin_requests import save_account_and_build_header
from tests.support.knowledge_requests import (
    KNOWLEDGE_SOURCES_ROUTE_PATH,
    build_source_route_path,
    count_chunks,
    read_source,
    save_authority,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pdf_source_requests import (
    CREATE_ROUTE,
    NEW_PDF,
    REPLACE_ROUTE,
    build_pdf_file_route_path,
    prepare_pdf_request,
    save_pdf_source,
)
from tests.support.recorded_task_sender import RecordedTaskSender

pytestmark = [allure.feature("knowledge")]

INDEXING_START_STORY = "ARCHITECTURE §7.3"

CREATE_TEXT = "new-text"
CHANGE_TITLE = "new-title"
START_ACTIONS = [CREATE_TEXT, CREATE_ROUTE, REPLACE_ROUTE, CHANGE_TITLE]


async def _send_request(
    action: str,
    client: httpx.AsyncClient,
    engine: AsyncEngine,
    storage_adapter: ObservedStorageAdapter,
    admin_header: dict[str, str],
) -> httpx.Response:
    # Do one of the four actions that must start the indexing.
    if action == CREATE_TEXT:
        return await client.post(
            KNOWLEDGE_SOURCES_ROUTE_PATH,
            json={
                "authority_id": str(await save_authority(engine)),
                "source_type": "text",
                "title": "Text",
                "text_content": "Ein erfundener Text.",
            },
            headers=admin_header,
        )
    if action == CHANGE_TITLE:
        source_id, _ = await save_pdf_source(engine, storage_adapter)
        return await client.patch(
            build_source_route_path(source_id),
            json={"title": "Neuer Titel"},
            headers=admin_header,
        )
    pdf_request = await prepare_pdf_request(engine, storage_adapter, action)
    return await client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files={"file": ("merkblatt.pdf", NEW_PDF, "application/pdf")},
        headers=admin_header,
    )


@pytest.mark.parametrize("action", START_ACTIONS)
async def test_source_route_sends_the_task_after_the_commit(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    action: str,
) -> None:
    allure.dynamic.story(INDEXING_START_STORY)

    # Arrange: look at the committed titles just before the task is sent.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    committed_sources: list[KnowledgeSource | None] = []
    source_ids: list[UUID] = []

    async def look() -> None:
        async with test_database_engine.connect() as connection:
            result = await connection.exec_driver_sql(
                "SELECT id FROM knowledge_sources WHERE indexing_status = 'pending'"
            )
            source_ids.extend(result.scalars())
        committed_sources.append(
            await read_source(test_database_engine, source_ids[-1])
        )

    task_sender.before_send = look

    # Act
    response = await _send_request(
        action, server_error_client, test_database_engine, storage_adapter, admin_header
    )

    # Assert: one task, and another connection sees the row already.
    assert response.status_code == 202
    source_id = UUID(response.json().get("id"))
    assert task_sender.sent_tasks == [(INDEX_KNOWLEDGE_SOURCE_TASK_NAME, source_id)]
    assert source_ids == [source_id]
    [committed_source] = committed_sources
    assert committed_source is not None
    assert committed_source.title == response.json().get("title")
    # The chunks and the counts of an old file are gone.
    assert await count_chunks(test_database_engine, source_id) == 0
    assert committed_source.page_count is None
    assert committed_source.empty_page_count is None


@pytest.mark.parametrize("action", START_ACTIONS)
async def test_source_route_answers_the_same_when_the_queue_is_down(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    action: str,
) -> None:
    allure.dynamic.story(INDEXING_START_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    task_sender.is_unavailable = True

    # Act
    response = await _send_request(
        action, server_error_client, test_database_engine, storage_adapter, admin_header
    )

    # Assert: the source waits, so the job for stuck work finds it.
    assert response.status_code == 202
    assert response.json().get("indexing_status") == "pending"
    source = await read_source(test_database_engine, UUID(response.json().get("id")))
    assert source is not None
    assert (source.indexing_status, source.work_start_count) == ("pending", 0)


async def test_change_without_a_new_value_sends_no_task(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(INDEXING_START_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, _ = await save_pdf_source(test_database_engine, storage_adapter)

    # Act: the title is already "Merkblatt".
    response = await server_error_client.patch(
        build_source_route_path(source_id),
        json={"title": "Merkblatt"},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 202
    assert response.json().get("indexing_status") == "indexed"
    assert task_sender.sent_tasks == []


@pytest.mark.parametrize("action", [REPLACE_ROUTE, CHANGE_TITLE])
async def test_refused_change_sends_no_task(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    action: str,
) -> None:
    allure.dynamic.story(INDEXING_START_STORY)

    # Arrange: the worker reads the source at this moment.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, _ = await save_pdf_source(
        test_database_engine, storage_adapter, "processing"
    )

    # Act
    if action == CHANGE_TITLE:
        response = await server_error_client.patch(
            build_source_route_path(source_id),
            json={"title": "Neuer Titel"},
            headers=admin_header,
        )
    else:
        response = await server_error_client.post(
            build_pdf_file_route_path(source_id),
            files={"file": ("merkblatt.pdf", NEW_PDF, "application/pdf")},
            headers=admin_header,
        )

    # Assert
    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    assert task_sender.sent_tasks == []
