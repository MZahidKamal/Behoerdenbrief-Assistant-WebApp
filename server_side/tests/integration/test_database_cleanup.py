"""Integration tests: `empty_application_tables` on the migrated TestDB.

Each test runs in one transaction that is rolled back at the end. Postgres can
roll back `CREATE TABLE` and `TRUNCATE` too, so the TestDB keeps nothing.
"""

from collections.abc import AsyncIterator

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.database import create_database_engine
from tests.support.database_cleanup import empty_application_tables

pytestmark = [allure.feature("server")]


@pytest.fixture
async def rolled_back_test_database_connection(
    migrated_test_database_url: SecretStr,
) -> AsyncIterator[AsyncConnection]:
    """Give a connection to the migrated TestDB inside a transaction.

    The transaction is always rolled back at the end, so tables and rows that
    a test creates are never kept.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        A connection with an open transaction.
    """
    engine = create_database_engine(migrated_test_database_url)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                yield connection
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


async def test_empty_application_tables_deletes_rows_when_table_has_rows(
    rolled_back_test_database_connection: AsyncConnection,
) -> None:
    # Arrange: a table in `public` with two rows.
    connection = rolled_back_test_database_connection
    await connection.execute(
        text("CREATE TABLE public.cleanup_check_rows (id integer)")
    )
    await connection.execute(
        text("INSERT INTO public.cleanup_check_rows VALUES (1), (2)")
    )

    # Act
    emptied_table_names = await empty_application_tables(connection)

    # Assert
    row_count = await connection.scalar(
        text("SELECT count(*) FROM public.cleanup_check_rows")
    )
    assert "cleanup_check_rows" in emptied_table_names
    assert row_count == 0


async def test_empty_application_tables_keeps_alembic_version_when_database_is_migrated(
    rolled_back_test_database_connection: AsyncConnection,
) -> None:
    # Arrange
    connection = rolled_back_test_database_connection

    # Act
    emptied_table_names = await empty_application_tables(connection)

    # Assert: the TestDB still knows that it is at `head`.
    version_row_count = await connection.scalar(
        text("SELECT count(*) FROM alembic_version")
    )
    assert "alembic_version" not in emptied_table_names
    assert version_row_count == 1


async def test_empty_application_tables_deletes_rows_when_table_name_needs_quotes(
    rolled_back_test_database_connection: AsyncConnection,
) -> None:
    # Arrange: a name with a space and a double quote. Without correct
    # quoting, the TRUNCATE statement would break (or do something else).
    connection = rolled_back_test_database_connection
    await connection.execute(
        text('CREATE TABLE public."cleanup ""quoted"" rows" (id integer)')
    )
    await connection.execute(
        text('INSERT INTO public."cleanup ""quoted"" rows" VALUES (1)')
    )

    # Act
    emptied_table_names = await empty_application_tables(connection)

    # Assert
    row_count = await connection.scalar(
        text('SELECT count(*) FROM public."cleanup ""quoted"" rows"')
    )
    assert 'cleanup "quoted" rows' in emptied_table_names
    assert row_count == 0
