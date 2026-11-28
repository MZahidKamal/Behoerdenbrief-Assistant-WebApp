"""Integration tests: after-commit callbacks with a real session on the TestDB."""

import allure
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import (
    commit_and_run_after_commit_callbacks,
    discard_after_commit_callbacks,
    run_after_commit,
)

pytestmark = [allure.feature("server")]


async def test_callback_runs_when_real_commit_succeeds(
    test_database_session: AsyncSession,
) -> None:
    # Arrange: a small query opens a real transaction on the server.
    await test_database_session.execute(select(1))
    called_names: list[str] = []

    async def record_call() -> None:
        called_names.append("called")

    run_after_commit(test_database_session, record_call)

    # Act
    await commit_and_run_after_commit_callbacks(test_database_session)

    # Assert
    assert called_names == ["called"]


async def test_callback_does_not_run_when_real_transaction_is_rolled_back(
    test_database_session: AsyncSession,
) -> None:
    # Arrange: a small query opens a real transaction on the server.
    await test_database_session.execute(select(1))
    called_names: list[str] = []

    async def record_call() -> None:
        called_names.append("called")

    run_after_commit(test_database_session, record_call)

    # Act: the same steps as `get_database_session` on an error.
    discard_after_commit_callbacks(test_database_session)
    await test_database_session.rollback()
    await commit_and_run_after_commit_callbacks(test_database_session)

    # Assert
    assert called_names == []
