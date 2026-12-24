"""API tests: an admin changes and deletes a source (API_DESIGN §5.3, PRD AD-05)."""

import asyncio
import hashlib
from datetime import UTC, datetime
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.admin import repository as admin_repository
from app.features.knowledge.models import KnowledgeSource
from app.features.transactions.models import TokenUsage
from tests.factories.transactions import build_token_usage
from tests.support.admin_requests import (
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.authenticated_requests import assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.knowledge_requests import (
    build_source_route_path,
    count_chunks,
    read_source,
    save_authority,
    save_source,
    wait_until_a_statement_waits,
)
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("knowledge")]

CHANGE_STORY = "PRD AD-05"
SOURCES_STORY = "API_DESIGN §5.3"
FIELD_LIMITS_STORY = "API_DESIGN §1.12"
AUDIT_STORY = "PRD AD-13"
UNIQUE_ADDRESS_STORY = "DATA_MODEL §5"

INDEXED_AT = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)
NEXT_CRAWL_AT = datetime(2026, 12, 31, 8, 30, tzinfo=UTC)
OLD_ADDRESS = "https://amt.example/alt"
OLD_CONTENT_HASH = "a" * 64


async def _save_indexed_url_source(
    engine: AsyncEngine, authority_id: UUID | None = None
) -> UUID:
    # A page that is ready for the search, with two chunks and a next crawl.
    return await save_source(
        engine,
        "url",
        "indexed",
        authority_id=authority_id,
        chunk_count=2,
        title="Alt",
        source_url=OLD_ADDRESS,
        content_hash=OLD_CONTENT_HASH,
        last_indexed_at=INDEXED_AT,
        next_crawl_at=NEXT_CRAWL_AT,
        work_start_count=2,
    )


@pytest.mark.parametrize(
    ("request_body", "field_name", "new_value"),
    [
        ({"title": " Neu "}, "title", "Neu"),
        (
            {"source_url": "https://AMT.example/Übersicht#teil"},
            "source_url",
            "https://amt.example/%C3%9Cbersicht",
        ),
    ],
    ids=["only-title", "address"],
)
async def test_change_source_starts_the_indexing_again(
    request_body: dict[str, object],
    field_name: str,
    new_value: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await _save_indexed_url_source(test_database_engine)

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id), json=request_body, headers=admin_header
    )

    # Assert: the answer shows the new state.
    assert response.status_code == 202
    assert response.json().get(field_name) == new_value
    assert response.json().get("indexing_status") == "pending"
    assert response.json().get("chunk_count") == 0
    # Assert: nothing of the old indexing stays, only the time of it.
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert getattr(source, field_name) == new_value
    assert source.indexing_status == "pending"
    assert source.error_code is None
    assert source.work_start_count == 0
    assert source.next_crawl_at is None
    assert source.content_hash is None
    assert source.last_indexed_at == INDEXED_AT
    assert await count_chunks(test_database_engine, source_id) == 0


async def test_change_failed_source_removes_the_error(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, "url", "failed")

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id), json={"title": "Neu"}, headers=admin_header
    )

    # Assert
    assert response.status_code == 202
    assert response.json().get("indexing_status") == "pending"
    assert response.json().get("error_code") is None


async def test_change_source_keeps_chunks_of_other_sources(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange: both sources belong to the same authority.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    changed_source_id = await _save_indexed_url_source(
        test_database_engine, authority_id=authority_id
    )
    other_source_id = await save_source(
        test_database_engine,
        "text",
        "indexed",
        authority_id=authority_id,
        chunk_count=2,
    )

    # Act
    response = await server_error_client.patch(
        build_source_route_path(changed_source_id),
        json={"title": "Neu"},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 202
    assert await count_chunks(test_database_engine, other_source_id) == 2


@pytest.mark.parametrize(
    "request_body",
    [
        {},
        {"title": " Alt "},
        {"source_url": "https://AMT.example:443/alt#teil"},
    ],
    ids=["empty-body", "same-title", "same-address-in-other-spelling"],
)
async def test_change_source_writes_nothing_without_a_new_value(
    request_body: dict[str, object],
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await _save_indexed_url_source(test_database_engine)
    source_before = await read_source(test_database_engine, source_id)

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id), json=request_body, headers=admin_header
    )

    # Assert: `updated_at` proves that no UPDATE ran.
    assert response.status_code == 202
    assert response.json().get("indexing_status") == "indexed"
    source_after = await read_source(test_database_engine, source_id)
    assert source_before is not None
    assert source_after is not None
    assert source_after.updated_at == source_before.updated_at
    assert source_after.content_hash == OLD_CONTENT_HASH
    assert await count_chunks(test_database_engine, source_id) == 2
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


async def test_change_text_source_logs_only_length_and_hash_of_the_text(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange: the title is sent too, but it stays the same.
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    old_text = "Ein alter, erfundener Text."
    new_text = "Ein neuer, erfundener Text über Fristen."
    source_id = await save_source(
        test_database_engine, "text", "pending", title="Text", text_content=old_text
    )

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id),
        json={"title": "Text", "text_content": new_text},
        headers=admin_header,
    )

    # Assert: like every change, the answer does not repeat the text.
    assert response.status_code == 202
    assert response.json().get("text_content") is None
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.text_content == new_text
    assert await read_audit_rows(test_database_engine, admin_user_id) == [
        {
            "action_type": "update",
            "target_table": "knowledge_sources",
            "target_id": str(source_id),
            "change_details": {
                "text_content": {
                    "old": {
                        "character_count": 27,
                        "sha256": hashlib.sha256(old_text.encode("utf-8")).hexdigest(),
                    },
                    "new": {
                        "character_count": 40,
                        "sha256": hashlib.sha256(new_text.encode("utf-8")).hexdigest(),
                    },
                }
            },
        }
    ]


async def test_change_source_logs_only_the_changed_fields(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await _save_indexed_url_source(test_database_engine)

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id),
        json={"title": "Alt", "source_url": "https://amt.example/neu"},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 202
    [audit_row] = await read_audit_rows(test_database_engine, admin_user_id)
    assert audit_row.get("change_details") == {
        "source_url": {"old": OLD_ADDRESS, "new": "https://amt.example/neu"}
    }


async def test_change_source_returns_409_while_it_is_processed(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(
        test_database_engine, "url", "processing", title="Alt"
    )

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id), json={"title": "Neu"}, headers=admin_header
    )

    # Assert: the detail names the status (API_DESIGN §3.3).
    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"
    assert "processing" in response.json().get("detail", "")
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.title == "Alt"
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


async def test_change_source_waits_for_a_worker_that_starts(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: a worker has started the source, but not committed it.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, "url", "pending")
    async with create_session_factory(test_database_engine)() as worker_session:
        await worker_session.execute(
            update(KnowledgeSource)
            .where(KnowledgeSource.id == source_id)
            .values(indexing_status="processing")
        )

        # Act: without a lock on the row, the request would still read `pending`.
        waiting_request = asyncio.create_task(
            server_error_client.patch(
                build_source_route_path(source_id),
                json={"title": "Neu"},
                headers=admin_header,
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await worker_session.commit()
    response = await waiting_request

    # Assert
    assert response.status_code == 409
    assert response.json().get("code") == "invalid_state"


async def test_change_source_returns_409_for_address_of_another_source(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(UNIQUE_ADDRESS_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    await save_source(
        test_database_engine,
        authority_id=authority_id,
        source_url="https://amt.example/neu",
    )
    source_id = await _save_indexed_url_source(
        test_database_engine, authority_id=authority_id
    )

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id),
        json={"source_url": "https://amt.example/neu"},
        headers=admin_header,
    )

    # Assert: the source keeps its address and its chunks.
    assert_problem(
        response, 409, "knowledge_source_url_exists", "Knowledge source URL exists"
    )
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.source_url == OLD_ADDRESS
    assert source.indexing_status == "indexed"
    assert await count_chunks(test_database_engine, source_id) == 2
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


@pytest.mark.parametrize(
    ("source_type", "request_body"),
    [
        ("text", {"source_url": "https://amt.example/"}),
        ("url", {"text_content": "Ein Text."}),
        ("pdf", {"source_url": "https://amt.example/"}),
        ("pdf", {"text_content": "Ein Text."}),
    ],
)
async def test_change_source_returns_422_for_field_of_other_type(
    source_type: str,
    request_body: dict[str, object],
    server_error_client: httpx.AsyncClient,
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
    response = await server_error_client.patch(
        build_source_route_path(source_id), json=request_body, headers=admin_header
    )

    # Assert
    assert_problem(
        response,
        422,
        "field_not_allowed_for_source_type",
        "Field not allowed for source type",
    )


@pytest.mark.parametrize(
    ("request_body", "pointer", "code"),
    [
        ({"title": None}, "/title", "invalid_format"),
        ({"source_url": None}, "/source_url", "invalid_format"),
        ({"text_content": None}, "/text_content", "invalid_format"),
        ({"title": " "}, "/title", "too_short"),
        ({"title": "A" * 301}, "/title", "too_long"),
        ({"title": "A\x00B"}, "/title", "invalid_format"),
        ({"text_content": "A\x00B"}, "/text_content", "invalid_format"),
        ({"source_url": "https://10.0.0.1/"}, "/source_url", "invalid_format"),
        ({"authority_id": str(uuid4())}, "/authority_id", "invalid_format"),
        ({"source_type": "text"}, "/source_type", "invalid_format"),
        ({"indexing_status": "indexed"}, "/indexing_status", "invalid_format"),
    ],
)
async def test_change_source_returns_422_for_wrong_field(
    request_body: dict[str, object],
    pointer: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine)

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id), json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(pointer, code)]


@pytest.mark.parametrize("field_name", ["title", "text_content"])
async def test_change_source_returns_422_for_half_of_a_surrogate_pair(
    field_name: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: raw JSON text, so the escape is sent exactly as written here.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, "text")
    raw_body = rf'{{"{field_name}": "A\ud800B"}}'

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id),
        content=raw_body,
        headers=admin_header | {"Content-Type": "application/json"},
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(f"/{field_name}", "invalid_format")]


async def test_change_source_keeps_everything_when_the_audit_entry_fails(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await _save_indexed_url_source(test_database_engine)
    _fail_every_audit_entry(monkeypatch)

    # Act
    response = await server_error_client.patch(
        build_source_route_path(source_id), json={"title": "Neu"}, headers=admin_header
    )

    # Assert: the change and the deleted chunks are undone too.
    assert response.status_code == 500
    source = await read_source(test_database_engine, source_id)
    assert source is not None
    assert source.title == "Alt"
    assert source.indexing_status == "indexed"
    assert await count_chunks(test_database_engine, source_id) == 2


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_change_and_delete_return_404_for_unknown_source(
    method: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act
    response = await server_error_client.request(
        method,
        build_source_route_path(uuid4()),
        json={"title": "Neu"} if method == "PATCH" else None,
        headers=admin_header,
    )

    # Assert
    assert_problem(response, 404, "not_found", "Knowledge source not found")


@pytest.mark.parametrize(
    "indexing_status", ["pending", "processing", "indexed", "failed"]
)
async def test_delete_source_removes_it_with_its_chunks_in_every_status(
    indexing_status: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(
        test_database_engine, "url", indexing_status, chunk_count=2
    )

    # Act
    response = await server_error_client.delete(
        build_source_route_path(source_id), headers=admin_header
    )
    second_response = await server_error_client.delete(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 204
    assert response.content == b""
    assert await read_source(test_database_engine, source_id) is None
    assert await count_chunks(test_database_engine, source_id) == 0
    assert_problem(second_response, 404, "not_found", "Knowledge source not found")


async def test_delete_source_keeps_its_token_usage(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Arrange: the costs of the indexing must stay in the statistics.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine)
    await save_and_commit_rows(
        test_database_engine,
        build_token_usage(
            uuid4(),
            "knowledge_ingestion",
            knowledge_source_id=source_id,
            input_tokens=77,
        ),
    )

    # Act
    response = await server_error_client.delete(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 204
    async with create_session_factory(test_database_engine)() as session:
        usage_rows = (
            await session.execute(
                select(TokenUsage.input_tokens, TokenUsage.knowledge_source_id)
            )
        ).all()
    assert [tuple(usage_row) for usage_row in usage_rows] == [(77, None)]


@pytest.mark.parametrize(
    ("source_type", "source_url"), [("url", OLD_ADDRESS), ("text", None)]
)
async def test_delete_source_logs_what_was_deleted(
    source_type: str,
    source_url: str | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    source_id = await save_source(
        test_database_engine,
        source_type,
        authority_id=authority_id,
        title="Alt",
        source_url=source_url,
    )

    # Act
    response = await server_error_client.delete(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 204
    assert await read_audit_rows(test_database_engine, admin_user_id) == [
        {
            "action_type": "delete",
            "target_table": "knowledge_sources",
            "target_id": str(source_id),
            "change_details": {
                "authority_id": {"old": str(authority_id), "new": None},
                "source_type": {"old": source_type, "new": None},
                "title": {"old": "Alt", "new": None},
                "source_url": {"old": source_url, "new": None},
            },
        }
    ]


async def test_delete_source_keeps_it_when_the_audit_entry_fails(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine, chunk_count=1)
    _fail_every_audit_entry(monkeypatch)

    # Act
    response = await server_error_client.delete(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 500
    assert await read_source(test_database_engine, source_id) is not None
    assert await count_chunks(test_database_engine, source_id) == 1


def _fail_every_audit_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_to_write(*_arguments: object) -> None:
        raise RuntimeError("The audit entry cannot be written.")

    monkeypatch.setattr(admin_repository, "add_admin_audit_log", fail_to_write)
