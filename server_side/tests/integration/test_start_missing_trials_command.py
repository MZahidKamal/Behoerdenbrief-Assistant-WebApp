"""Integration tests: the developer command `start_missing_trials` on the TestDB."""

from datetime import UTC, datetime, timedelta

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import (
    _start_missing_trials_with_new_engine,
    start_missing_trials_in_database,
)
from app.features.billing.constants import PlanType, SubscriptionStatus
from app.features.billing.models import Subscription
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from tests.factories.users import build_user
from tests.support.database_rows import (
    add_and_flush,
    add_new_plan,
    add_subscription_of_user,
    count_rows,
)

pytestmark = [allure.feature("billing")]

MISSING_TRIALS_STORY = "DATA_MODEL §5"
NOW = datetime(2026, 5, 4, 10, 0, tzinfo=UTC)
COMPLETED_AT = datetime(2026, 2, 1, tzinfo=UTC)


async def _add_user(session: AsyncSession, **column_values: object) -> User:
    # An account that the command must find, unless a value is changed.
    fitting_values: dict[str, object] = {
        "account_status": AccountStatus.ACTIVE.value,
        "profile_completed_at": COMPLETED_AT,
    }
    user = build_user(**(fitting_values | column_values))
    await add_and_flush(session, user)
    return user


async def test_command_starts_trials_only_for_fitting_accounts(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(MISSING_TRIALS_STORY)

    # Arrange: two accounts fit. Every other one breaks exactly one rule.
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL)
    fitting_ids = {(await _add_user(session)).id for _ in range(2)}
    for account_status in set(AccountStatus) - {AccountStatus.ACTIVE}:
        await _add_user(session, account_status=account_status.value)
    await _add_user(session, profile_completed_at=None)
    earlier_user = await _add_user(session, account_status=AccountStatus.DELETED.value)
    await _add_user(session, previous_user_id=earlier_user.id)
    paid_user = await _add_user(session)
    await add_subscription_of_user(session, paid_user.id, SubscriptionStatus.PAST_DUE)
    await session.commit()

    # Act: the rollbacks prove that each run has committed.
    first_exit_code = await start_missing_trials_in_database(session, NOW)
    await session.rollback()
    first_output = capsys.readouterr()
    second_exit_code = await start_missing_trials_in_database(
        session, NOW + timedelta(days=1)
    )
    await session.rollback()
    second_output = capsys.readouterr()

    # Assert
    trials = list(
        await session.scalars(select(Subscription).where(Subscription.is_trial))
    )
    assert {trial.user_id for trial in trials} == fitting_ids
    assert {trial.current_period_start for trial in trials} == {NOW}
    assert (first_exit_code, second_exit_code) == (0, 0)
    assert first_output.out == "Started trials: 2.\n"
    assert second_output.out == "Started trials: 0.\n"
    assert first_output.err + second_output.err == ""


async def test_command_changes_nothing_without_an_active_trial_plan(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(MISSING_TRIALS_STORY)

    # Arrange
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL, is_active=False)
    await _add_user(session)
    await session.commit()

    # Act
    exit_code = await start_missing_trials_in_database(session, NOW)

    # Assert
    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert captured_output.out == ""
    assert captured_output.err == "No trial plan is active. Nothing was changed.\n"
    assert await count_rows(session, Subscription) == 0


async def test_command_with_new_engine_starts_trials_on_given_database(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(MISSING_TRIALS_STORY)

    # Arrange
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL)
    await _add_user(session)
    await session.commit()

    # Act: the runner opens its own engine and uses the real clock.
    time_before = datetime.now(UTC)
    exit_code = await _start_missing_trials_with_new_engine(migrated_test_database_url)
    time_after = datetime.now(UTC)

    # Assert
    started_at = await session.scalar(select(Subscription.current_period_start))
    assert exit_code == 0
    assert started_at is not None
    assert time_before <= started_at <= time_after
