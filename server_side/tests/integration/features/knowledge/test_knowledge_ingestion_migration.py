"""Integration tests: the migration for the ingestion with existing rows (T-184).

The table has data already, so both directions run with rows in it. The tests
are normal `def` functions, because our `env.py` calls `asyncio.run(...)`.
"""

import asyncio
from collections.abc import Iterator
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.database import create_database_engine
from tests.factories.authorities import build_authority
from tests.factories.knowledge import build_knowledge_chunk, build_knowledge_source
from tests.support.database_rows import save_and_commit_rows
from tests.support.worker_runtime import empty_test_database, use_own_connection

pytestmark = [allure.feature("knowledge")]

MIGRATION_STORY = "RULES §9"

# The migration before the two of this file, and these two in their order.
PREVIOUS_MIGRATION_REVISION_ID = "4d7e1b90c6a3"
INGESTION_MIGRATION_REVISION_ID = "b27c5e90d14f"
UPKEEP_MIGRATION_REVISION_ID = "c81d4f07a2be"

NEW_COLUMN_NAMES = {"page_count", "empty_page_count", "skipped_document_count"}
UPKEEP_COLUMN_NAMES = {"embedding_model", "documents_kept_since"}


@pytest.fixture
def emptied_database_url(migrated_test_database_url: SecretStr) -> Iterator[SecretStr]:
    """Give the TestDB with empty tables, and empty them again at the end.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The TestDB URL.
    """
    empty_test_database(migrated_test_database_url)
    yield migrated_test_database_url
    empty_test_database(migrated_test_database_url)


async def _save_sources(
    database_url: SecretStr, sources: dict[UUID, tuple[str, dict[str, object]]]
) -> None:
    # Each source gets one chunk, so the tests see that no chunk is lost.
    authority_id = uuid4()
    engine = create_database_engine(database_url)
    try:
        await save_and_commit_rows(engine, build_authority(id=authority_id))
        for source_id, (indexing_status, column_values) in sources.items():
            knowledge_source = build_knowledge_source(
                authority_id, "pdf", indexing_status, id=source_id, **column_values
            )
            chunk = build_knowledge_chunk(knowledge_source)
            await save_and_commit_rows(engine, knowledge_source)
            await save_and_commit_rows(engine, chunk)
    finally:
        await engine.dispose()


def _read_sources(database_url: SecretStr) -> dict[UUID, RowMapping]:
    # Plain SQL, because the model does not fit the older table.
    async def read_rows(connection: AsyncConnection) -> dict[UUID, RowMapping]:
        result = await connection.execute(text("SELECT * FROM knowledge_sources"))
        return {row["id"]: row for row in result.mappings()}

    return asyncio.run(use_own_connection(database_url, read_rows))


def _count_chunks(database_url: SecretStr) -> int:
    async def count_rows(connection: AsyncConnection) -> int:
        result = await connection.execute(text("SELECT count(*) FROM knowledge_chunks"))
        return int(result.scalar_one())

    return asyncio.run(use_own_connection(database_url, count_rows))


@pytest.mark.parametrize(
    ("old_revision_id", "new_revision_id", "new_column_names"),
    [
        pytest.param(
            PREVIOUS_MIGRATION_REVISION_ID,
            INGESTION_MIGRATION_REVISION_ID,
            NEW_COLUMN_NAMES,
            id="ingestion",
        ),
        pytest.param(
            INGESTION_MIGRATION_REVISION_ID,
            UPKEEP_MIGRATION_REVISION_ID,
            UPKEEP_COLUMN_NAMES,
            id="upkeep",
        ),
    ],
)
def test_upgrade_keeps_the_sources_and_leaves_new_columns_empty(
    alembic_configuration_at_head: Config,
    emptied_database_url: SecretStr,
    old_revision_id: str,
    new_revision_id: str,
    new_column_names: set[str],
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange: rows as they were before the migration.
    asyncio.run(
        _save_sources(
            emptied_database_url,
            {
                uuid4(): ("indexed", {}),
                uuid4(): ("failed", {"error_code": "no_text_layer"}),
            },
        )
    )
    command.downgrade(alembic_configuration_at_head, old_revision_id)
    old_rows = _read_sources(emptied_database_url)

    # Act
    command.upgrade(alembic_configuration_at_head, new_revision_id)

    # Assert: every old value is the same, also `updated_at`.
    new_rows = _read_sources(emptied_database_url)
    assert len(old_rows) == 2
    assert {
        source_id: {**row, **dict.fromkeys(new_column_names)}
        for source_id, row in old_rows.items()
    } == {source_id: dict(row) for source_id, row in new_rows.items()}
    assert _count_chunks(emptied_database_url) == 2


def test_downgrade_removes_filled_upkeep_columns_and_keeps_rows(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange
    source_id = uuid4()
    asyncio.run(
        _save_sources(
            emptied_database_url,
            {source_id: ("indexed", {"embedding_model": "fake/example-model"})},
        )
    )

    # Act
    command.downgrade(alembic_configuration_at_head, INGESTION_MIGRATION_REVISION_ID)

    # Assert
    rows = _read_sources(emptied_database_url)
    assert rows[source_id]["indexing_status"] == "indexed"
    assert UPKEEP_COLUMN_NAMES.isdisjoint(rows[source_id])
    assert _count_chunks(emptied_database_url) == 1


def test_downgrade_gives_rows_with_a_new_error_code_an_old_one(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange: both new codes, an old code and a source without an error.
    unreadable_id, infected_id, old_code_id, indexed_id = (uuid4() for _ in range(4))
    asyncio.run(
        _save_sources(
            emptied_database_url,
            {
                unreadable_id: ("failed", {"error_code": "pdf_not_readable"}),
                infected_id: ("failed", {"error_code": "malware_detected"}),
                old_code_id: ("failed", {"error_code": "no_text_layer"}),
                indexed_id: ("indexed", {"page_count": 12, "empty_page_count": 3}),
            },
        )
    )

    # Act
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)

    # Assert: the sources stay failed, and no row and no chunk is lost.
    rows = _read_sources(emptied_database_url)
    assert {
        source_id: (row["indexing_status"], row["error_code"])
        for source_id, row in rows.items()
    } == {
        unreadable_id: ("failed", "internal_error"),
        infected_id: ("failed", "internal_error"),
        old_code_id: ("failed", "no_text_layer"),
        indexed_id: ("indexed", None),
    }
    assert NEW_COLUMN_NAMES.isdisjoint(rows[indexed_id])
    assert _count_chunks(emptied_database_url) == 4
