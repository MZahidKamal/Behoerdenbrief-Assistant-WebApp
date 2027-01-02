"""Task tests: the hourly job `expire_trials` (T-208)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import allure
import pytest
from celery import Celery
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.features.billing import service, tasks
from app.features.billing.models import Subscription
from app.features.billing.tasks import expire_trials
from tests.support.database_rows import add_new_subscription
from tests.support.manual_clock import ManualClock
from tests.support.worker_runtime import use_own_connection

pytestmark = [allure.feature("billing")]

# The job uses the real clock, so these times are far away from any test run.
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)
ENDED = datetime(2020, 1, 15, tzinfo=UTC)
FAR_AWAY = datetime(2999, 1, 1, tzinfo=UTC)


async def _save_two_trials(connection: AsyncConnection) -> None:
    async with AsyncSession(bind=connection, expire_on_commit=False) as session:
        for ends_at in (ENDED, FAR_AWAY):
            await add_new_subscription(
                session, current_period_start=LONG_AGO, current_period_end=ends_at
            )
        await session.commit()


async def _read_statuses(connection: AsyncConnection) -> list[str]:
    statuses = await connection.scalars(
        select(Subscription.subscription_status).order_by(
            Subscription.current_period_end
        )
    )
    return list(statuses)


def test_job_expires_ended_trials_and_logs_only_the_number(
    eager_celery_app: Celery,
    worker_runtime_on_test_database: SecretStr,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.6")

    # Arrange
    test_database_url = worker_runtime_on_test_database
    asyncio.run(use_own_connection(test_database_url, _save_two_trials))

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        expire_trials.delay()
        expire_trials.delay()

    # Assert: the change is committed, and the second run found nothing.
    statuses = asyncio.run(use_own_connection(test_database_url, _read_statuses))
    assert statuses == ["expired", "trialing"]
    records = [
        record
        for record in caplog.records
        if record.name == "app.features.billing.tasks"
    ]
    assert [
        (record.levelno, record.getMessage(), vars(record).get("expired_trial_count"))
        for record in records
    ] == [
        (logging.INFO, "Ended trials have expired", 1),
        (logging.INFO, "Ended trials have expired", 0),
    ]


# After a pause (MEMORY D-284).


async def _save_trials_that_end_one_after_the_other(
    connection: AsyncConnection,
) -> None:
    async with AsyncSession(bind=connection, expire_on_commit=False) as session:
        for time_until_end in (
            timedelta(minutes=30),
            timedelta(days=2),
            timedelta(days=3),
            timedelta(days=3, seconds=1),
        ):
            await add_new_subscription(
                session,
                current_period_start=LONG_AGO,
                current_period_end=ENDED + time_until_end,
            )
        await session.commit()


@pytest.mark.parametrize(
    ("pause", "expired_count"), [(timedelta(hours=1), 1), (timedelta(days=3), 3)]
)
def test_first_run_after_a_pause_expires_every_trial_that_has_ended(
    eager_celery_app: Celery,
    worker_runtime_on_test_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    pause: timedelta,
    expired_count: int,
) -> None:
    allure.dynamic.story("MEMORY D-284")

    # Arrange
    test_database_url = worker_runtime_on_test_database
    asyncio.run(
        use_own_connection(test_database_url, _save_trials_that_end_one_after_the_other)
    )
    clock = ManualClock(ENDED)
    monkeypatch.setattr(tasks, "build_clock", lambda: clock)
    expire_trials.delay()
    before = asyncio.run(use_own_connection(test_database_url, _read_statuses))

    # Act
    clock.move_forward(pause)
    expire_trials.delay()

    # Assert
    after = asyncio.run(use_own_connection(test_database_url, _read_statuses))
    assert before == ["trialing"] * 4
    assert after == ["expired"] * expired_count + ["trialing"] * (4 - expired_count)


def test_run_that_ended_in_the_middle_is_done_by_the_next_run(
    eager_celery_app: Celery,
    worker_runtime_on_test_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("MEMORY D-284")

    # Arrange: the run ends after its change and before the commit.
    test_database_url = worker_runtime_on_test_database
    asyncio.run(use_own_connection(test_database_url, _save_two_trials))
    expire_ended_trials = service.expire_ended_trials

    async def end_in_the_middle(session: AsyncSession, *, now: datetime) -> int:
        assert await expire_ended_trials(session, now=now) == 1
        raise RuntimeError("The run ends here.")

    with monkeypatch.context() as broken_run:
        broken_run.setattr(service, "expire_ended_trials", end_in_the_middle)
        with pytest.raises(RuntimeError, match="The run ends here"):
            expire_trials.delay()
    between = asyncio.run(use_own_connection(test_database_url, _read_statuses))

    # Act
    expire_trials.delay()

    # Assert
    after = asyncio.run(use_own_connection(test_database_url, _read_statuses))
    assert between == ["trialing", "trialing"]
    assert after == ["expired", "trialing"]
