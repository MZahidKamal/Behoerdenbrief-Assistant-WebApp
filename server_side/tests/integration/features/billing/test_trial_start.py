"""Integration tests: the start of a trial in `billing.service` (T-205)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.billing import repository as billing_repository
from app.features.billing.constants import PlanType, SubscriptionStatus
from app.features.billing.models import Plan, Subscription
from app.features.billing.service import (
    NoActiveTrialPlanError,
    start_missing_trials,
    start_trial_if_eligible,
)
from tests.support.database_rows import (
    add_and_flush,
    add_new_plan,
    add_new_user,
    add_subscription_of_user,
    count_rows,
)
from tests.support.knowledge_requests import wait_until_a_statement_waits

pytestmark = [allure.feature("billing")]

TRIAL_START_STORY = "DATA_MODEL §5"

COMPLETED_AT = datetime(2026, 1, 5, 9, 30, 15, 123456, tzinfo=UTC)
# No deadlock and no endless wait can stop the whole run.
MAXIMUM_WAIT_SECONDS = 20


async def _read_subscriptions(
    session: AsyncSession, user_id: UUID
) -> list[Subscription]:
    subscriptions = await session.scalars(
        select(Subscription).where(Subscription.user_id == user_id)
    )
    return list(subscriptions)


@pytest.mark.parametrize(
    ("completed_at", "trial_duration_days", "expected_end"),
    [
        pytest.param(
            COMPLETED_AT,
            14,
            datetime(2026, 1, 19, 9, 30, 15, 123456, tzinfo=UTC),
            id="winter",
        ),
        # In Berlin the clock changes on 29 March. The trial keeps its 14 times
        # 24 hours, so in UTC the time of the day stays the same.
        pytest.param(
            datetime(2026, 3, 20, 9, 0, tzinfo=UTC),
            14,
            datetime(2026, 4, 3, 9, 0, tzinfo=UTC),
            id="over the clock change",
        ),
        pytest.param(
            datetime(2026, 12, 31, 23, 30, tzinfo=UTC),
            1,
            datetime(2027, 1, 1, 23, 30, tzinfo=UTC),
            id="one day over new year",
        ),
    ],
)
async def test_first_completion_starts_trial_with_exact_times(
    test_database_session: AsyncSession,
    completed_at: datetime,
    trial_duration_days: int,
    expected_end: datetime,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: a paid plan too, so a wrong plan would be seen.
    session = test_database_session
    await add_new_plan(session, PlanType.PAID)
    trial_plan = await add_new_plan(
        session, PlanType.TRIAL, trial_duration_days=trial_duration_days
    )
    user = await add_new_user(session)

    # Act
    await start_trial_if_eligible(
        session, user.id, previous_user_id=None, completed_at=completed_at
    )

    # Assert
    subscriptions = await _read_subscriptions(session, user.id)
    assert [
        (
            subscription.plan_id,
            subscription.plan_price_id,
            subscription.is_trial,
            subscription.subscription_status,
            subscription.current_period_start,
            subscription.current_period_end,
        )
        for subscription in subscriptions
    ] == [(trial_plan.id, None, True, "trialing", completed_at, expected_end)]


async def test_person_with_an_earlier_account_gets_no_trial(
    test_database_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: everything else would allow a trial.
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL)
    earlier_user = await add_new_user(session)
    user = await add_new_user(session)

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        await start_trial_if_eligible(
            session,
            user.id,
            previous_user_id=earlier_user.id,
            completed_at=COMPLETED_AT,
        )

    # Assert: this is a normal case, so nothing is logged.
    assert await count_rows(session, Subscription) == 0
    assert caplog.records == []


async def test_no_active_trial_plan_gives_no_trial_and_one_warning(
    test_database_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: the trial plan is switched off; the paid plan is not a trial.
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL, is_active=False)
    await add_new_plan(session, PlanType.PAID)
    user = await add_new_user(session)

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        await start_trial_if_eligible(
            session, user.id, previous_user_id=None, completed_at=COMPLETED_AT
        )

    # Assert: the warning names no person, also not in an extra field.
    assert await count_rows(session, Subscription) == 0
    assert [record.levelno for record in caplog.records] == [logging.WARNING]
    logged_values = [str(value) for value in vars(caplog.records[0]).values()]
    assert not any(
        str(user.id) in value or str(user.email) in value for value in logged_values
    )


@pytest.mark.parametrize("subscription_status", list(SubscriptionStatus))
async def test_user_with_any_subscription_row_gets_no_trial(
    test_database_session: AsyncSession, subscription_status: SubscriptionStatus
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL)
    user = await add_new_user(session)
    old_subscription = await add_subscription_of_user(
        session, user.id, subscription_status
    )

    # Act
    await start_trial_if_eligible(
        session, user.id, previous_user_id=None, completed_at=COMPLETED_AT
    )

    # Assert
    subscriptions = await _read_subscriptions(session, user.id)
    assert [subscription.id for subscription in subscriptions] == [old_subscription.id]


async def test_trial_of_another_user_changes_nothing_for_this_user(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL)
    await add_subscription_of_user(session, (await add_new_user(session)).id)
    user = await add_new_user(session)

    # Act
    await start_trial_if_eligible(
        session, user.id, previous_user_id=None, completed_at=COMPLETED_AT
    )

    # Assert
    assert len(await _read_subscriptions(session, user.id)) == 1


async def test_plan_of_a_wrong_type_never_becomes_a_trial(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: a broken query gives a paid plan. The database cannot refuse
    # it, because a CHECK sees only one table.
    session = test_database_session
    paid_plan = await add_new_plan(session, PlanType.PAID)
    user = await add_new_user(session)

    async def find_paid_plan(*_: object) -> Plan:
        # With a duration, so only the type is wrong.
        return SimpleNamespace(  # type: ignore[return-value]
            id=paid_plan.id, plan_type=PlanType.PAID, trial_duration_days=14
        )

    monkeypatch.setattr(billing_repository, "find_active_trial_plan", find_paid_plan)

    # Act and assert
    with pytest.raises(RuntimeError, match="not a trial plan"):
        await start_trial_if_eligible(
            session, user.id, previous_user_id=None, completed_at=COMPLETED_AT
        )
    assert await count_rows(session, Subscription) == 0


@pytest.mark.parametrize("first_commits", [True, False], ids=["commit", "rollback"])
async def test_two_starts_at_once_give_one_trial_and_no_error(
    test_database_session: AsyncSession,
    migrated_test_database_url: SecretStr,
    first_commits: bool,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    await add_new_plan(test_database_session, PlanType.TRIAL)
    user_id = (await add_new_user(test_database_session)).id
    await test_database_session.commit()

    engine = create_database_engine(migrated_test_database_url)
    create_session = create_session_factory(engine)
    second_completed_at = COMPLETED_AT + timedelta(seconds=1)
    try:
        async with (
            asyncio.timeout(MAXIMUM_WAIT_SECONDS),
            create_session() as first_session,
            create_session() as second_session,
        ):
            # Act: the first trial is saved, but not committed yet. So the
            # second start does not see it and waits at the unique index.
            await start_trial_if_eligible(
                first_session, user_id, previous_user_id=None, completed_at=COMPLETED_AT
            )
            second_start = asyncio.create_task(
                start_trial_if_eligible(
                    second_session,
                    user_id,
                    previous_user_id=None,
                    completed_at=second_completed_at,
                )
            )
            await wait_until_a_statement_waits(engine)
            if first_commits:
                await first_session.commit()
            else:
                await first_session.rollback()
            await second_start

            # The session of the second start still works: it saves more.
            await add_and_flush(second_session, Plan(**_build_other_plan_values()))
            await second_session.commit()
    finally:
        await engine.dispose()

    # Assert
    subscriptions = await _read_subscriptions(test_database_session, user_id)
    assert [subscription.current_period_start for subscription in subscriptions] == [
        COMPLETED_AT if first_commits else second_completed_at
    ]
    assert await count_rows(test_database_session, Plan) == 2


def _build_other_plan_values() -> dict[str, object]:
    return {
        "display_name": "Saved after the trial",
        "plan_type": PlanType.PAID,
        "transaction_limit": 1,
        "limit_scope": "total",
        "chat_message_limit_per_letter": 1,
        "is_active": True,
    }


async def test_missing_trials_start_now_and_only_once(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange: two users without a row, and one who has paid before.
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL, trial_duration_days=10)
    new_user_ids = [(await add_new_user(session)).id for _ in range(2)]
    paid_user_id = (await add_new_user(session)).id
    await add_subscription_of_user(session, paid_user_id, SubscriptionStatus.CANCELED)
    user_ids = [*new_user_ids, paid_user_id]

    # Act
    first_count = await start_missing_trials(session, user_ids, COMPLETED_AT)
    second_count = await start_missing_trials(
        session, user_ids, COMPLETED_AT + timedelta(days=1)
    )

    # Assert
    assert (first_count, second_count) == (2, 0)
    for user_id in new_user_ids:
        subscriptions = await _read_subscriptions(session, user_id)
        assert [
            (subscription.current_period_start, subscription.current_period_end)
            for subscription in subscriptions
        ] == [(COMPLETED_AT, COMPLETED_AT + timedelta(days=10))]
    assert len(await _read_subscriptions(session, paid_user_id)) == 1


async def test_missing_trials_do_not_count_a_trial_of_another_request(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    await add_new_plan(test_database_session, PlanType.TRIAL)
    user_id = (await add_new_user(test_database_session)).id
    await test_database_session.commit()

    engine = create_database_engine(migrated_test_database_url)
    create_session = create_session_factory(engine)
    try:
        async with (
            asyncio.timeout(MAXIMUM_WAIT_SECONDS),
            create_session() as request_session,
            create_session() as command_session,
        ):
            # Act: the trial of the request is saved, but not committed yet. So
            # the command does not see it and waits at the unique index.
            await start_trial_if_eligible(
                request_session,
                user_id,
                previous_user_id=None,
                completed_at=COMPLETED_AT,
            )
            command = asyncio.create_task(
                start_missing_trials(
                    command_session, [user_id], COMPLETED_AT + timedelta(days=1)
                )
            )
            await wait_until_a_statement_waits(engine)
            await request_session.commit()
            started_count = await command
            await command_session.commit()
    finally:
        await engine.dispose()

    # Assert
    assert started_count == 0
    subscriptions = await _read_subscriptions(test_database_session, user_id)
    assert [subscription.current_period_start for subscription in subscriptions] == [
        COMPLETED_AT
    ]


async def test_missing_trials_need_an_active_trial_plan(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    session = test_database_session
    await add_new_plan(session, PlanType.TRIAL, is_active=False)
    user = await add_new_user(session)

    # Act and assert
    with pytest.raises(NoActiveTrialPlanError):
        await start_missing_trials(session, [user.id], COMPLETED_AT)
    assert await count_rows(session, Subscription) == 0


async def test_missing_trials_accept_an_empty_list(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRIAL_START_STORY)

    # Arrange
    await add_new_plan(test_database_session, PlanType.TRIAL)

    # Act
    started_count = await start_missing_trials(test_database_session, [], COMPLETED_AT)

    # Assert
    assert started_count == 0
