"""API tests: until when the search uses a web page (API_DESIGN §5.3, RAG §6.1)."""

import logging
from datetime import UTC, datetime, timedelta

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.knowledge.models import ApplicationSetting
from tests.support.admin_requests import save_account_and_build_header
from tests.support.database_rows import save_and_commit_rows
from tests.support.knowledge_requests import (
    KNOWLEDGE_SOURCES_ROUTE_PATH,
    build_source_route_path,
    save_source,
)
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("knowledge"), allure.story("API_DESIGN §5.3")]

# An invented time with microseconds, so a rounded answer would be seen.
LAST_GOOD_RUN = datetime(2026, 11, 1, 12, 0, 0, 123456, tzinfo=UTC)


async def _save_interval(engine: AsyncEngine, setting_value: object) -> None:
    await save_and_commit_rows(
        engine,
        ApplicationSetting(
            setting_key="recrawl_interval_days", setting_value=setting_value
        ),
    )


def _read_searchable_until(source: dict[str, object]) -> datetime | None:
    # The field must be there, also when it is empty.
    assert "searchable_until" in source
    value = source.get("searchable_until")
    return None if value is None else datetime.fromisoformat(str(value))


@pytest.mark.parametrize(
    ("interval_days", "limit_days"),
    [(None, 60), (1, 60), (30, 60), (31, 61), (365, 395)],
)
async def test_web_page_has_the_end_of_its_time_in_the_search(
    interval_days: int | None,
    limit_days: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    # Arrange: a page that fails keeps its old chunks and its old time.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    if interval_days is not None:
        await _save_interval(test_database_engine, interval_days)
    source_id = await save_source(
        test_database_engine,
        "url",
        "failed",
        chunk_count=1,
        error_code="fetch_failed",
        last_indexed_at=LAST_GOOD_RUN,
    )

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
    [listed_source] = list_response.json().get("items")
    expected_time = LAST_GOOD_RUN + timedelta(days=limit_days)
    assert _read_searchable_until(listed_source) == expected_time
    assert _read_searchable_until(source_response.json()) == expected_time


@pytest.mark.parametrize(
    ("source_type", "chunk_count"), [("pdf", 1), ("text", 1), ("url", 0)]
)
async def test_other_sources_have_no_end_of_their_time_in_the_search(
    source_type: str,
    chunk_count: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await save_source(
        test_database_engine,
        source_type,
        "indexed",
        chunk_count=chunk_count,
        last_indexed_at=LAST_GOOD_RUN,
    )

    # Act
    response = await server_error_client.get(
        KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
    )

    # Assert
    assert response.status_code == 200
    [listed_source] = response.json().get("items")
    assert _read_searchable_until(listed_source) is None


async def test_list_reads_the_interval_once_for_all_web_pages(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    for _ in range(5):
        await save_source(test_database_engine, "url", "indexed", chunk_count=1)

    # Act
    with record_sql_statements(
        test_database_engine, "application_settings"
    ) as setting_statements:
        response = await server_error_client.get(
            KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
        )

    # Assert
    assert response.status_code == 200
    assert response.json().get("total_items") == 5
    assert len(setting_statements) == 1


@pytest.mark.parametrize("broken_value", [0, 366, "14", True])
async def test_broken_interval_does_not_take_the_list_away(
    broken_value: object,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await _save_interval(test_database_engine, broken_value)
    for _ in range(2):
        await save_source(test_database_engine, "url", "indexed", chunk_count=1)

    # Act
    with caplog.at_level(logging.ERROR, logger="app"):
        response = await server_error_client.get(
            KNOWLEDGE_SOURCES_ROUTE_PATH, headers=admin_header
        )

    # Assert: the problem is not silent, and it is one line for the whole list.
    assert response.status_code == 200
    items = response.json().get("items")
    assert [_read_searchable_until(item) for item in items] == [None, None]
    assert [record.levelname for record in caplog.records] == ["ERROR"]


async def test_broken_interval_does_not_stop_a_new_indexing(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    # Arrange: the answer of this route has the field too.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await _save_interval(test_database_engine, 0)
    source_id = await save_source(test_database_engine, "url", "indexed", chunk_count=1)

    # Act
    response = await server_error_client.post(
        f"{build_source_route_path(source_id)}/reindex", headers=admin_header
    )

    # Assert
    assert response.status_code == 202
    assert response.json().get("indexing_status") == "pending"
    assert _read_searchable_until(response.json()) is None
