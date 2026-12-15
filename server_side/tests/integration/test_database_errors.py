"""Integration tests: `get_sqlstate_of_statement` on the migrated TestDB.

The tests only run `SELECT` statements, so the TestDB keeps nothing.
"""

import allure
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.support.database_errors import get_sqlstate_of_statement

pytestmark = [allure.feature("server")]

# The Postgres error code of a division by zero (class 22, data exception).
DIVISION_BY_ZERO_SQLSTATE = "22012"


async def test_get_sqlstate_of_statement_returns_none_when_statement_works(
    test_database_session: AsyncSession,
) -> None:
    # Arrange
    session = test_database_session

    # Act
    sqlstate = await get_sqlstate_of_statement(session, text("SELECT 1"))

    # Assert
    assert sqlstate is None


async def test_get_sqlstate_of_statement_returns_code_when_statement_fails(
    test_database_session: AsyncSession,
) -> None:
    # Arrange
    session = test_database_session

    # Act
    sqlstate = await get_sqlstate_of_statement(session, text("SELECT 1 / 0"))

    # Assert
    assert sqlstate == DIVISION_BY_ZERO_SQLSTATE


async def test_get_sqlstate_of_statement_keeps_session_usable_after_error(
    test_database_session: AsyncSession,
) -> None:
    # Arrange: the first statement fails.
    session = test_database_session
    first_sqlstate = await get_sqlstate_of_statement(session, text("SELECT 1 / 0"))

    # Act: the next statement in the same session.
    second_sqlstate = await get_sqlstate_of_statement(session, text("SELECT 1"))

    # Assert: the savepoint was rolled back, so the session still works.
    assert first_sqlstate == DIVISION_BY_ZERO_SQLSTATE
    assert second_sqlstate is None
