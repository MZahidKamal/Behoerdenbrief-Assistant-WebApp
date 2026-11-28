"""Integration tests: Alembic runs an empty migration up and down on the TestDB.

The tests use our real `alembic.ini`, `migrations/env.py` and
`migrations/script.py.mako`. Only the migration file itself lives in a
temporary folder, so the real `migrations/versions/` is never touched.

The tests are normal `def` functions, not `async def`. Our `env.py` calls
`asyncio.run(...)`, like the real `alembic upgrade head` command, and that
cannot start inside the event loop that pytest-asyncio runs for async tests.
"""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import column, inspect, select, table

from app.core.database import create_database_engine
from tests.support.migrations import build_alembic_configuration_for_test_database

pytestmark = [allure.feature("server")]

# A fixed id, so a run that stopped halfway can still be cleaned up next time.
EMPTY_MIGRATION_REVISION_ID = "empty_test_migration"

# Alembic's own table that stores which migration the database is at.
ALEMBIC_VERSION_TABLE_NAME = "alembic_version"


async def _read_applied_revision_ids(database_url: SecretStr) -> list[str]:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            # Before the first migration the table does not exist yet.
            has_version_table = await connection.run_sync(
                lambda sync_connection: inspect(sync_connection).has_table(
                    ALEMBIC_VERSION_TABLE_NAME
                )
            )
            if not has_version_table:
                return []

            alembic_version_table = table(
                ALEMBIC_VERSION_TABLE_NAME, column("version_num")
            )
            result = await connection.scalars(
                select(alembic_version_table.c.version_num)
            )
            return [str(revision_id) for revision_id in result]
    finally:
        await engine.dispose()


@pytest.fixture
def alembic_configuration_with_empty_migration(
    tmp_path: Path, test_database_url: SecretStr
) -> Iterator[Config]:
    """Give an Alembic configuration for the TestDB with one empty migration.

    The TestDB starts at `base`, and after the test it goes back to `head`
    with the real migrations, the state between two tests (ARCHITECTURE §9.2).

    Args:
        tmp_path: A new temporary folder from pytest for the migration file.
        test_database_url: The checked TestDB URL from `tests/conftest.py`.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    # Start at `base` with the real migrations. The configuration below knows
    # only the empty migration, so it cannot read a database at a real one.
    real_alembic_configuration = build_alembic_configuration_for_test_database(
        test_database_url
    )
    command.downgrade(real_alembic_configuration, "base")

    # Our real alembic.ini, but migration files only in the temporary folder.
    alembic_configuration = build_alembic_configuration_for_test_database(
        test_database_url, version_locations=tmp_path
    )

    # An empty migration made from our template, the same way as
    # `alembic revision -m ...`. Alembic must load it, so this also checks
    # that the template gives valid Python.
    command.revision(
        alembic_configuration,
        message="empty test migration",
        rev_id=EMPTY_MIGRATION_REVISION_ID,
    )

    # Always clean up: first remove the temporary id, then go back to `head`
    # with the real migrations.
    try:
        yield alembic_configuration
    finally:
        command.downgrade(alembic_configuration, "base")
        command.upgrade(real_alembic_configuration, "head")


def test_upgrade_head_records_revision_when_empty_migration_exists(
    alembic_configuration_with_empty_migration: Config,
    test_database_url: SecretStr,
) -> None:
    # Act
    command.upgrade(alembic_configuration_with_empty_migration, "head")

    # Assert
    applied_revision_ids = asyncio.run(_read_applied_revision_ids(test_database_url))
    assert applied_revision_ids == [EMPTY_MIGRATION_REVISION_ID]


def test_downgrade_base_removes_revision_when_empty_migration_was_applied(
    alembic_configuration_with_empty_migration: Config,
    test_database_url: SecretStr,
) -> None:
    # Arrange
    command.upgrade(alembic_configuration_with_empty_migration, "head")

    # Act
    command.downgrade(alembic_configuration_with_empty_migration, "base")

    # Assert
    applied_revision_ids = asyncio.run(_read_applied_revision_ids(test_database_url))
    assert applied_revision_ids == []


def test_upgrade_head_works_again_when_migration_was_downgraded(
    alembic_configuration_with_empty_migration: Config,
    test_database_url: SecretStr,
) -> None:
    # Arrange: up and down once (RULES §9: upgrade, downgrade, upgrade).
    command.upgrade(alembic_configuration_with_empty_migration, "head")
    command.downgrade(alembic_configuration_with_empty_migration, "base")

    # Act
    command.upgrade(alembic_configuration_with_empty_migration, "head")

    # Assert
    applied_revision_ids = asyncio.run(_read_applied_revision_ids(test_database_url))
    assert applied_revision_ids == [EMPTY_MIGRATION_REVISION_ID]
