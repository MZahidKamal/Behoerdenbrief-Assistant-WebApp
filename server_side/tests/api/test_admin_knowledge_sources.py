"""API tests: an admin lists and reads knowledge sources (API_DESIGN §5.3)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.support.admin_requests import (
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.authenticated_requests import assert_problem
from tests.support.knowledge_requests import (
    KNOWLEDGE_SOURCES_ROUTE_PATH,
    build_source_route_path,
    save_authority,
    save_source,
)
from tests.support.problem_details import read_field_errors
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("knowledge")]

SOURCES_STORY = "API_DESIGN §5.3"
PAGINATION_STORY = "API_DESIGN §1.6"
AUDIT_STORY = "PRD AD-13"

# Invented times. The sources of a test are one day apart.
FIRST_DAY = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


async def test_list_sources_returns_every_field_and_no_text(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: one source of each type, each one day newer than the one before.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    url_source_id = await save_source(
        test_database_engine,
        "url",
        "indexed",
        authority_id=authority_id,
        chunk_count=2,
        title="Seite",
        source_url="https://amt.example.test/seite",
        next_crawl_at=FIRST_DAY + timedelta(days=30),
        page_count=12,
        empty_page_count=3,
        skipped_document_count=2,
        created_at=FIRST_DAY,
    )
    text_source_id = await save_source(
        test_database_engine,
        "text",
        "failed",
        authority_id=authority_id,
        title="Text",
        text_content="Ein erfundener Text.",
        error_code="embedding_failed",
        created_at=FIRST_DAY + timedelta(days=1),
    )
    pdf_source_id = await save_source(
        test_database_engine,
        "pdf",
        "processing",
        authority_id=authority_id,
        title="Merkblatt",
        created_at=FIRST_DAY + timedelta(days=2),
    )

    # Act
    response = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
    )

    # Assert: the newest comes first. No item has the text or a storage path.
    assert response.status_code == 200
    response_body = response.json()
    for item in response_body.get("items"):
        assert item.pop("updated_at") is not None
    assert response_body == {
        "items": [
            {
                "id": str(pdf_source_id),
                "authority_id": str(authority_id),
                "source_type": "pdf",
                "title": "Merkblatt",
                "source_url": None,
                "text_content": None,
                "indexing_status": "processing",
                "error_code": None,
                "chunk_count": 0,
                "page_count": None,
                "empty_page_count": None,
                "skipped_document_count": None,
                "last_indexed_at": None,
                "next_crawl_at": None,
                "searchable_until": None,
                "created_at": "2026-11-03T12:00:00Z",
            },
            {
                "id": str(text_source_id),
                "authority_id": str(authority_id),
                "source_type": "text",
                "title": "Text",
                "source_url": None,
                "text_content": None,
                "indexing_status": "failed",
                "error_code": "embedding_failed",
                "chunk_count": 0,
                "page_count": None,
                "empty_page_count": None,
                "skipped_document_count": None,
                "last_indexed_at": None,
                "next_crawl_at": None,
                "searchable_until": None,
                "created_at": "2026-11-02T12:00:00Z",
            },
            {
                "id": str(url_source_id),
                "authority_id": str(authority_id),
                "source_type": "url",
                "title": "Seite",
                "source_url": "https://amt.example.test/seite",
                "text_content": None,
                "indexing_status": "indexed",
                "error_code": None,
                "chunk_count": 2,
                "page_count": 12,
                "empty_page_count": 3,
                "skipped_document_count": 2,
                "last_indexed_at": "2026-01-15T12:00:00Z",
                "next_crawl_at": "2026-12-01T12:00:00Z",
                # 60 days after the last good run.
                "searchable_until": "2026-03-16T12:00:00Z",
                "created_at": "2026-11-01T12:00:00Z",
            },
        ],
        "page": 1,
        "page_size": 20,
        "total_items": 3,
        "total_pages": 1,
    }


async def test_list_sources_never_loads_text_or_storage_path(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: a text can have 200,000 characters, so a page would be large.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await save_source(test_database_engine, "text")

    # Act
    with record_sql_statements(
        test_database_engine, "knowledge_sources"
    ) as source_statements:
        response = await server_error_client.get(
            KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
        )

    # Assert
    assert response.status_code == 200
    assert response.json().get("total_items") == 1
    assert source_statements != []
    for source_statement in source_statements:
        assert "text_content" not in source_statement
        assert "storage_path" not in source_statement


async def test_list_sources_sorts_equal_times_by_id(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(PAGINATION_STORY)

    # Arrange: the higher id is saved first.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    lower_id, middle_id, higher_id = sorted([uuid4(), uuid4(), uuid4()])
    for source_id in (higher_id, lower_id, middle_id):
        await save_source(
            test_database_engine, knowledge_source_id=source_id, created_at=FIRST_DAY
        )

    # Act
    response = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
    )

    # Assert: without a fixed order, a source could be on two pages.
    assert _read_item_ids(response) == [str(lower_id), str(middle_id), str(higher_id)]


async def test_list_sources_returns_the_asked_page(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(PAGINATION_STORY)

    # Arrange: three sources, the last one is the newest.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_ids = [uuid4(), uuid4(), uuid4()]
    for day, source_id in enumerate(source_ids):
        await save_source(
            test_database_engine,
            knowledge_source_id=source_id,
            created_at=FIRST_DAY + timedelta(days=day),
        )

    # Act
    second_page = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        params={"page": 2, "page_size": 2},
        headers=admin_header,
    )
    page_after_the_last = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        params={"page": 10**30, "page_size": 2},
        headers=admin_header,
    )

    # Assert
    assert _read_item_ids(second_page) == [str(source_ids[0])]
    assert second_page.json().get("total_items") == 3
    assert second_page.json().get("total_pages") == 2
    assert _read_item_ids(page_after_the_last) == []
    assert page_after_the_last.json().get("total_items") == 3


async def test_list_sources_filters_by_authority_and_status(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    first_authority_id = await save_authority(test_database_engine)
    second_authority_id = await save_authority(test_database_engine)
    first_pending_id = await save_source(
        test_database_engine, "url", "pending", authority_id=first_authority_id
    )
    first_indexed_id = await save_source(
        test_database_engine, "url", "indexed", authority_id=first_authority_id
    )
    second_pending_id = await save_source(
        test_database_engine, "url", "pending", authority_id=second_authority_id
    )

    async def read_listed_ids(**filters: str) -> set[str]:
        response = await server_error_client.get(
            KNOWLEDGE_SOURCES_ROUTE_PATH, params=filters, headers=admin_header
        )
        item_ids = set(_read_item_ids(response))
        # The total counts only what the filter lets through.
        assert response.json().get("total_items") == len(item_ids)
        return item_ids

    # Act and assert
    assert await read_listed_ids(authority_id=str(first_authority_id)) == {
        str(first_pending_id),
        str(first_indexed_id),
    }
    assert await read_listed_ids(indexing_status="pending") == {
        str(first_pending_id),
        str(second_pending_id),
    }
    assert await read_listed_ids(
        authority_id=str(first_authority_id), indexing_status="pending"
    ) == {str(first_pending_id)}


async def test_list_sources_returns_empty_list_for_unknown_authority(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await save_source(test_database_engine)

    # Act
    response = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH,
        params={"authority_id": str(uuid4())},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "page": 1,
        "page_size": 20,
        "total_items": 0,
        "total_pages": 0,
    }


@pytest.mark.parametrize(
    ("filter_name", "value"),
    [("indexing_status", "queued"), ("authority_id", "no-uuid")],
)
async def test_list_sources_returns_422_for_wrong_filter_value(
    filter_name: str,
    value: str,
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
    response = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH, params={filter_name: value}, headers=admin_header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(f"/query/{filter_name}", "invalid_format")]


async def test_list_sources_needs_the_same_queries_for_more_sources(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    async def count_statements_of_list() -> int:
        with record_sql_statements(test_database_engine, "knowledge_") as statements:
            response = await server_error_client.get(
                KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
            )
        assert response.status_code == 200
        return len(statements)

    await save_source(test_database_engine, "url", "indexed", chunk_count=1)
    statement_count_for_one_source = await count_statements_of_list()
    for _ in range(4):
        await save_source(test_database_engine, "url", "indexed", chunk_count=1)

    # Act
    statement_count_for_five_sources = await count_statements_of_list()

    # Assert: the number of all sources, one page, and the chunks of the page.
    assert statement_count_for_one_source == 3
    assert statement_count_for_five_sources == 3


async def test_get_source_returns_text_and_chunk_count(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SOURCES_STORY)

    # Arrange: another source has chunks too, and they must not count.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = await save_authority(test_database_engine)
    await save_source(test_database_engine, "url", "indexed", chunk_count=1)
    source_id = await save_source(
        test_database_engine,
        "text",
        "indexed",
        authority_id=authority_id,
        chunk_count=3,
        title="Familienversicherung",
        text_content="Ein erfundener Text.",
        created_at=FIRST_DAY,
    )

    # Act
    response = await server_error_client.get(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert response.status_code == 200
    response_body = response.json()
    assert response_body.pop("updated_at") is not None
    assert response_body == {
        "id": str(source_id),
        "authority_id": str(authority_id),
        "source_type": "text",
        "title": "Familienversicherung",
        "source_url": None,
        "text_content": "Ein erfundener Text.",
        "indexing_status": "indexed",
        "error_code": None,
        "chunk_count": 3,
        "page_count": None,
        "empty_page_count": None,
        "skipped_document_count": None,
        "last_indexed_at": "2026-01-15T12:00:00Z",
        "next_crawl_at": None,
        "searchable_until": None,
        "created_at": "2026-11-01T12:00:00Z",
    }


async def test_get_source_returns_404_for_unknown_id(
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
    response = await server_error_client.get(
        build_source_route_path(uuid4()), headers=admin_header
    )

    # Assert
    assert_problem(response, 404, "not_found", "Knowledge source not found")


async def test_reading_sources_writes_no_audit_entry(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    source_id = await save_source(test_database_engine)

    # Act
    list_response = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
    )
    source_response = await server_error_client.get(
        build_source_route_path(source_id), headers=admin_header
    )

    # Assert
    assert list_response.status_code == 200
    assert source_response.status_code == 200
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


def _read_item_ids(response: httpx.Response) -> list[str]:
    assert response.status_code == 200
    return [item.get("id") for item in response.json().get("items")]
