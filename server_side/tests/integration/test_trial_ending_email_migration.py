"""Integration test: the migration `add_trial_ending_email_next_attempt_at`.

It is a normal `def` function, not `async def`, for the same reason as in
`test_alembic_migrations.py`: our `env.py` calls `asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime

import allure
from alembic import command
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.support.database_rows import add_new_subscription
from tests.support.migrations import build_alembic_configuration_for_test_database
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("server")]

# The migration just before `add_trial_ending_email_next_attempt_at`.
PREVIOUS_MIGRATION_REVISION_ID = "a7d3e5b19c42"
SENT_AT = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


def test_down_and_up_keep_the_trials_and_empty_the_new_column(
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.8")

    async def save_rows(session: AsyncSession) -> None:
        await add_new_subscription(
            session,
            trial_ending_email_sent_at=SENT_AT,
            trial_ending_email_next_attempt_at=SENT_AT,
        )
        await add_new_subscription(session, "active")

    async def count_new_columns(session: AsyncSession) -> int:
        result = await session.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'subscriptions' "
                "AND column_name = 'trial_ending_email_next_attempt_at'"
            )
        )
        return int(result.scalar_one())

    async def read_rows(session: AsyncSession) -> list[tuple[object, ...]]:
        rows = await session.execute(
            text(
                "SELECT is_trial, trial_ending_email_sent_at, "
                "trial_ending_email_next_attempt_at "
                "FROM subscriptions ORDER BY is_trial"
            )
        )
        return [tuple(row) for row in rows]

    # Arrange
    asyncio.run(use_own_session(emptied_database_url, save_rows))
    configuration = build_alembic_configuration_for_test_database(emptied_database_url)

    # Act
    try:
        command.downgrade(configuration, PREVIOUS_MIGRATION_REVISION_ID)
        count_after_downgrade = asyncio.run(
            use_own_session(emptied_database_url, count_new_columns)
        )
    finally:
        # The other tests need the newest version.
        command.upgrade(configuration, "head")

    # Assert
    assert count_after_downgrade == 0
    assert asyncio.run(use_own_session(emptied_database_url, count_new_columns)) == 1
    assert asyncio.run(use_own_session(emptied_database_url, read_rows)) == [
        (False, None, None),
        (True, SENT_AT, None),
    ]
