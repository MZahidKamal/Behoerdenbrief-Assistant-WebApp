"""Integration tests: the end of trials in `billing.service` (T-208)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.billing.constants import SubscriptionStatus
from app.features.billing.models import Subscription
from app.features.billing.service import expire_ended_trials
from tests.support.database_rows import add_new_subscription
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("billing")]

TRIAL_END_STORY = "ARCHITECTURE §7.6"

NOW = datetime(2026, 5, 4, 2, 0, tzinfo=UTC)
ONE_MOMENT = timedelta(microseconds=1)


async def _add_subscription(
    session: AsyncSession, subscription_status: SubscriptionStatus, ends_at: datetime
) -> UUID:
    subscription = await add_new_subscription(
        session,
        subscription_status,
        current_period_start=NOW - timedelta(days=60),
        current_period_end=ends_at,
    )
    return subscription.id


async def _read_statuses(session: AsyncSession) -> dict[UUID, str]:
    rows = await session.execute(
        select(Subscription.id, Subscription.subscription_status)
    )
    return {row.id: row.subscription_status for row in rows}


async def test_only_trials_at_or_after_their_end_expire(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIAL_END_STORY)

    # Arrange: three trials around the edge, and every other status with an
    # end in the past.
    session = test_database_session
    trialing = SubscriptionStatus.TRIALING
    running_id = await _add_subscription(session, trialing, NOW + ONE_MOMENT)
    ending_id = await _add_subscription(session, trialing, NOW)
    ended_id = await _add_subscription(session, trialing, NOW - ONE_MOMENT)
    other_statuses = {
        await _add_subscription(session, status, NOW - timedelta(days=9)): status.value
        for status in SubscriptionStatus
        if status != trialing
    }

    # Act
    first_count = await expire_ended_trials(session, NOW)
    second_count = await expire_ended_trials(session, NOW)

    # Assert: a paid row never changes, also when its period is over.
    assert await _read_statuses(session) == {
        running_id: "trialing",
        ending_id: "expired",
        ended_id: "expired",
        **other_statuses,
    }
    assert (first_count, second_count) == (2, 0)


async def test_expiry_of_many_trials_is_one_statement(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(TRIAL_END_STORY)

    # Arrange
    for _ in range(3):
        await _add_subscription(test_database_session, SubscriptionStatus.TRIALING, NOW)
    await test_database_session.commit()
    engine = create_database_engine(migrated_test_database_url)

    # Act
    try:
        with record_sql_statements(engine, "UPDATE subscriptions ") as statements:
            async with create_session_factory(engine)() as session:
                expired_count = await expire_ended_trials(session, NOW)
                await session.commit()
    finally:
        await engine.dispose()

    # Assert
    assert expired_count == 3
    assert len(statements) == 1
