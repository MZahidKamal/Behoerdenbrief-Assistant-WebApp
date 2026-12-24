"""API tests: the stored files of PDF sources (API_DESIGN §5.3, PRD AD-05).

The storage is not part of the database transaction. These tests stop a
request in the middle and check that no row loses its file and that no file
stays without a row.
"""

import asyncio
import hashlib
import logging
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.features.knowledge.models import KnowledgeSource
from app.integrations.storage.base import StorageBucket, StorageUnavailableError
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
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.pdf_source_requests import (
    INDEXED_AT,
    NEW_PDF,
    OLD_CONTENT_HASH,
    OLD_PDF,
    PDF_ROUTES,
    PdfRequest,
    build_pdf_file_route_path,
    count_sources,
    prepare_pdf_request,
    read_storage_paths,
    save_pdf_source,
)

pytestmark = [allure.feature("knowledge")]

CHANGE_STORY = "PRD AD-05"
SOURCES_STORY = "API_DESIGN §5.3"
AUDIT_STORY = "PRD AD-13"
STORAGE_STORY = "SECURITY §7"


async def _send_pdf(
    client: httpx.AsyncClient,
    pdf_request: PdfRequest,
    admin_header: dict[str, str],
    file_content: bytes = NEW_PDF,
) -> httpx.Response:
    return await client.post(
        pdf_request.path,
        data=pdf_request.form_fields,
        files={"file": ("merkblatt.pdf", file_content, "application/pdf")},
        headers=admin_header,
    )


async def _replace_pdf(
    client: httpx.AsyncClient,
    source_id: UUID,
    admin_header: dict[str, str],
    file_content: bytes = NEW_PDF,
) -> httpx.Response:
    pdf_request = PdfRequest(
        path=build_pdf_file_route_path(source_id), form_fields={}, old_paths=set()
    )
    return await _send_pdf(client, pdf_request, admin_header, file_content)


async def _assert_source_is_unchanged(
    engine: AsyncEngine, source_id: UUID, old_path: str
) -> None:
    source = await read_source(engine, source_id)
    assert source is not None
    assert source.storage_path == old_path
    assert source.content_hash == OLD_CONTENT_HASH
    assert await count_chunks(engine, source_id) == 2


def _assert_source_is_processing(response: httpx.Response) -> None:
    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    assert "processing" in response.json().get("detail", "")


@pytest.mark.parametrize(
    "new_content", [NEW_PDF, OLD_PDF], ids=["other-bytes", "same-bytes"]
)
async def test_replace_pdf_file_starts_the_indexing_again(
    new_content: bytes,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)

    # Act
    response = await _replace_pdf(
        server_error_client, source_id, admin_header, new_content
    )

    # Assert: the answer shows the new state, never the place of the file.
    assert response.status_code == 202
    assert response.json().get("id") == str(source_id)
    assert response.json().get("title") == "Merkblatt"
    assert response.json().get("indexing_status") == "pending"
    assert response.json().get("chunk_count") == 0
    assert "storage_path" not in response.json()
    # Assert: nothing of the old indexing stays, only the time of it.
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.indexing_status == "pending"
    assert source.content_hash is None
    assert source.work_start_count == 0
    assert source.last_indexed_at == INDEXED_AT
    assert await count_chunks(test_database_engine, source_id) == 0
    # Assert: only the new file is left, in the folder of the same authority.
    assert source.storage_path != old_path
    assert storage_adapter.files == {
        (StorageBucket.SOURCES, source.storage_path): new_content
    }
    assert str(source.storage_path).startswith(f"{source.authority_id}/")


async def test_replace_pdf_file_of_failed_source_removes_the_error(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange: a scan without a text is the usual reason for a new file.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(
        test_database_engine, "pdf", "failed", error_code="no_text_layer"
    )

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert
    assert response.status_code == 202
    assert response.json().get("indexing_status") == "pending"
    assert response.json().get("error_code") is None


async def test_replace_pdf_file_logs_only_size_and_hash_of_the_new_file(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, _ = await save_pdf_source(test_database_engine, storage_adapter)

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert
    assert response.status_code == 202
    assert await read_audit_rows(test_database_engine, admin_user_id) == [
        {
            "action_type": "update",
            "target_table": "knowledge_sources",
            "target_id": str(source_id),
            "change_details": {
                "file": {
                    "old": None,
                    "new": {
                        "byte_count": len(NEW_PDF),
                        "sha256": hashlib.sha256(NEW_PDF).hexdigest(),
                    },
                }
            },
        }
    ]


async def test_replace_pdf_file_returns_404_for_unknown_source(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act
    response = await _replace_pdf(server_error_client, uuid4(), admin_header)

    # Assert
    assert_problem(response, 404, "not_found", "Knowledge source not found")
    assert storage_adapter.upload_count == 0


@pytest.mark.parametrize("source_type", ["text", "url"])
async def test_replace_pdf_file_returns_422_for_other_source_types(
    source_type: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, source_type)

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert
    assert_problem(
        response,
        422,
        "field_not_allowed_for_source_type",
        "Field not allowed for source type",
    )
    assert storage_adapter.upload_count == 0


async def test_replace_pdf_file_returns_409_while_it_is_processed(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(
        test_database_engine, storage_adapter, "processing"
    )

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert: the state is known before the upload, so nothing is uploaded.
    _assert_source_is_processing(response)
    assert storage_adapter.upload_count == 0
    await _assert_source_is_unchanged(test_database_engine, source_id, old_path)


async def test_replace_pdf_file_returns_409_when_the_worker_starts_meanwhile(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: the worker starts the source during the upload, so after the
    # first check and before the lock.
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)

    async def start_the_worker() -> None:
        async with test_database_engine.begin() as connection:
            await connection.execute(
                update(KnowledgeSource)
                .where(KnowledgeSource.id == source_id)
                .values(indexing_status="processing")
            )

    storage_adapter.after_upload = start_the_worker

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert: the worker keeps its file, and the new file is gone.
    _assert_source_is_processing(response)
    assert storage_adapter.upload_count == 1
    assert storage_adapter.list_source_paths() == {old_path}
    await _assert_source_is_unchanged(test_database_engine, source_id, old_path)
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


async def test_replace_pdf_file_returns_404_when_it_is_deleted_meanwhile(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: another admin deletes the source during the upload. The first
    # request of a day locks the row of its own account until it ends, so a
    # second request of the same admin would wait here for ever.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    _, other_admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, _ = await save_pdf_source(test_database_engine, storage_adapter)

    async def delete_the_source() -> None:
        delete_response = await server_error_client.delete(
            build_source_route_path(source_id), headers=other_admin_header
        )
        assert delete_response.status_code == 204

    storage_adapter.after_upload = delete_the_source

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert: neither the old nor the new file is left.
    assert_problem(response, 404, "not_found", "Knowledge source not found")
    assert storage_adapter.files == {}


async def test_two_replacements_at_the_same_time_leave_exactly_one_file(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(STORAGE_STORY)

    # Arrange: two admins. Both requests have read the source and uploaded
    # their file before one of them goes on.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    _, other_admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, _ = await save_pdf_source(test_database_engine, storage_adapter)
    both_uploads = asyncio.Barrier(2)

    async def wait_for_the_other_upload() -> None:
        async with asyncio.timeout(10):
            await both_uploads.wait()

    storage_adapter.after_upload = wait_for_the_other_upload

    # Act
    responses = await asyncio.gather(
        _replace_pdf(server_error_client, source_id, admin_header),
        _replace_pdf(server_error_client, source_id, other_admin_header),
    )

    # Assert: the one file that is left is the file of the row.
    assert [response.status_code for response in responses] == [202, 202]
    assert storage_adapter.upload_count == 2
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert storage_adapter.list_source_paths() == {source.storage_path}


async def test_replace_pdf_file_locks_no_source_during_the_upload(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: an upload can take a minute, and the worker must not wait.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, _ = await save_pdf_source(test_database_engine, storage_adapter)
    locked_ids: list[UUID] = []

    async def lock_the_source_without_waiting() -> None:
        async with test_database_engine.begin() as connection:
            locked_ids.extend(
                await connection.scalars(
                    select(KnowledgeSource.id).with_for_update(nowait=True)
                )
            )

    storage_adapter.after_upload = lock_the_source_without_waiting

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert
    assert response.status_code == 202
    assert locked_ids == [source_id]


@pytest.mark.parametrize("method", ["POST", "DELETE"], ids=["replace", "delete"])
async def test_old_file_is_deleted_only_after_the_commit(
    method: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(STORAGE_STORY)

    # Arrange: at the moment of the delete, another session reads the rows.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)
    paths_at_the_delete: list[set[str | None]] = []

    async def read_the_committed_paths() -> None:
        paths_at_the_delete.append(await read_storage_paths(test_database_engine))

    storage_adapter.before_delete = read_the_committed_paths

    # Act
    if method == "POST":
        response = await _replace_pdf(server_error_client, source_id, admin_header)
    else:
        response = await server_error_client.delete(
            build_source_route_path(source_id), headers=admin_header
        )

    # Assert: no committed row needs the old file any more.
    assert response.is_success
    assert storage_adapter.deleted_paths == [old_path]
    assert paths_at_the_delete == [await read_storage_paths(test_database_engine)]
    assert old_path not in paths_at_the_delete[0]


@pytest.mark.parametrize(
    "indexing_status", ["pending", "processing", "indexed", "failed"]
)
async def test_delete_pdf_source_deletes_its_file_in_every_status(
    indexing_status: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange: another source keeps its file.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, _ = await save_pdf_source(
        test_database_engine, storage_adapter, indexing_status
    )
    _, other_path = await save_pdf_source(test_database_engine, storage_adapter)

    # Act
    response = await server_error_client.delete(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 204
    assert storage_adapter.list_source_paths() == {other_path}


async def test_delete_text_source_sends_no_request_to_the_storage(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange: a request would fail and write a log line.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, "text")
    storage_adapter.is_delete_failing = True

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        response = await server_error_client.delete(
            build_source_route_path(source_id), headers=admin_header
        )

    # Assert
    assert response.status_code == 204
    assert caplog.records == []


@pytest.mark.parametrize("route_name", PDF_ROUTES)
async def test_pdf_route_deletes_the_new_file_when_the_audit_entry_fails(
    route_name: str,
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )
    fail_every_audit_entry(monkeypatch)

    # Act
    response = await _send_pdf(server_error_client, pdf_request, admin_header)

    # Assert: rows and files are as before, also the old file.
    assert response.status_code == 500
    assert storage_adapter.upload_count == 1
    assert storage_adapter.list_source_paths() == pdf_request.old_paths
    assert await read_storage_paths(test_database_engine) == pdf_request.old_paths


async def test_replace_pdf_file_keeps_the_chunks_when_the_audit_entry_fails(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)
    fail_every_audit_entry(monkeypatch)

    # Act
    response = await _replace_pdf(server_error_client, source_id, admin_header)

    # Assert
    assert response.status_code == 500
    await _assert_source_is_unchanged(test_database_engine, source_id, old_path)


async def test_delete_pdf_source_keeps_the_file_when_the_audit_entry_fails(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)
    fail_every_audit_entry(monkeypatch)

    # Act
    response = await server_error_client.delete(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 500
    assert storage_adapter.list_source_paths() == {old_path}
    await _assert_source_is_unchanged(test_database_engine, source_id, old_path)


@pytest.mark.parametrize("route_name", PDF_ROUTES)
async def test_failing_delete_of_the_new_file_does_not_hide_the_first_error(
    route_name: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    access_level_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(STORAGE_STORY)

    # Arrange: the storage goes down after the upload.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )
    fail_every_audit_entry(monkeypatch)
    storage_adapter.is_delete_failing = True

    # Act: this client raises the error that the app raised.
    with (
        caplog.at_level(logging.WARNING, logger="app"),
        pytest.raises(RuntimeError, match="The audit entry cannot be written"),
    ):
        await _send_pdf(access_level_client, pdf_request, admin_header)

    # Assert: one line tells about the file, without its path.
    assert await read_storage_paths(test_database_engine) == pdf_request.old_paths
    [record] = caplog.records
    assert record.levelname == "WARNING"
    assert "StorageUnavailableError" in record.getMessage()
    for storage_path in storage_adapter.list_source_paths():
        assert storage_path not in str(vars(record))


@pytest.mark.parametrize("route_name", PDF_ROUTES)
async def test_pdf_route_returns_503_when_the_storage_is_down(
    route_name: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )
    sources_before = await count_sources(test_database_engine)
    storage_adapter.is_unavailable = True

    # Act
    response = await _send_pdf(server_error_client, pdf_request, admin_header)

    # Assert
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert await count_sources(test_database_engine) == sources_before
    assert await read_storage_paths(test_database_engine) == pdf_request.old_paths
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


@pytest.mark.parametrize("route_name", PDF_ROUTES)
async def test_pdf_route_returns_503_when_the_upload_ends_at_the_time_limit(
    route_name: str,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: the storage has the file, but its answer never comes.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    pdf_request = await prepare_pdf_request(
        test_database_engine, storage_adapter, route_name
    )

    async def reach_the_time_limit() -> None:
        raise StorageUnavailableError("The storage did not answer in time.")

    storage_adapter.after_upload = reach_the_time_limit

    # Act
    response = await _send_pdf(server_error_client, pdf_request, admin_header)

    # Assert
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert await read_storage_paths(test_database_engine) == pdf_request.old_paths


@pytest.mark.parametrize("method", ["POST", "DELETE"], ids=["replace", "delete"])
async def test_change_is_saved_when_the_old_file_cannot_be_deleted(
    method: str,
    caplog: pytest.LogCaptureFixture,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(STORAGE_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)
    storage_adapter.is_delete_failing = True

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        if method == "POST":
            response = await _replace_pdf(server_error_client, source_id, admin_header)
        else:
            response = await server_error_client.delete(
                build_source_route_path(source_id), headers=admin_header
            )

    # Assert: the change is committed; the log tells about it without the path.
    assert response.is_success
    assert old_path not in await read_storage_paths(test_database_engine)
    [record] = caplog.records
    assert record.levelname == "ERROR"
    assert old_path not in caplog.text


@pytest.mark.parametrize("method", ["POST", "DELETE"], ids=["replace", "delete"])
async def test_old_file_stays_when_the_commit_fails(
    method: str,
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(STORAGE_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)

    async def fail_to_commit(_session: AsyncSession) -> None:
        raise ConnectionError("The connection is lost.")

    monkeypatch.setattr(AsyncSession, "commit", fail_to_commit)

    # Act
    if method == "POST":
        response = await _replace_pdf(server_error_client, source_id, admin_header)
    else:
        response = await server_error_client.delete(
            build_source_route_path(source_id), headers=admin_header
        )

    # Assert: the row still needs the old file. The new file of a replacement
    # stays without a row; this limit is accepted (MEMORY D-220).
    assert response.status_code == 500
    assert storage_adapter.deleted_paths == []
    assert old_path in storage_adapter.list_source_paths()
    await _assert_source_is_unchanged(test_database_engine, source_id, old_path)


async def test_patch_of_a_pdf_source_keeps_its_file(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id, old_path = await save_pdf_source(test_database_engine, storage_adapter)

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id), json={"title": "Neu"}, headers=admin_header
    )

    # Assert
    assert response.status_code == 202
    assert await read_storage_paths(test_database_engine) == {old_path}
    assert storage_adapter.list_source_paths() == {old_path}
