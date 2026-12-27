"""Shared fixtures for the integration tests in this folder."""

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr

from tests.support.migrations import build_alembic_configuration_for_test_database
from tests.support.worker_runtime import empty_test_database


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


@pytest.fixture
def alembic_configuration_at_base(
    test_database_url: SecretStr,
) -> Iterator[Config]:
    """Give an Alembic configuration with the real migrations, TestDB at `base`.

    The TestDB starts at `base`, so `upgrade head` in a test really runs every
    migration. After the test it goes back to `head`, also when the test failed
    halfway, the state between two tests (ARCHITECTURE §9.2).

    Args:
        test_database_url: The checked TestDB URL from `tests/conftest.py`.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = build_alembic_configuration_for_test_database(
        test_database_url
    )
    command.downgrade(alembic_configuration, "base")

    # Always go back to `head`, the state between two tests.
    try:
        yield alembic_configuration
    finally:
        command.upgrade(alembic_configuration, "head")


@pytest.fixture
def alembic_configuration_at_head(
    migrated_test_database_url: SecretStr,
) -> Iterator[Config]:
    """Give an Alembic configuration for the TestDB, which is at `head`.

    After the test the TestDB goes back to `head`, the state between two
    tests (ARCHITECTURE §9.2).

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )
    try:
        yield alembic_configuration
    finally:
        command.upgrade(alembic_configuration, "head")
