"""Integration tests: the usable subscription and the read-only rule (T-206)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.constants import SubscriptionStatus
from app.features.billing.service import (
    get_current_subscription,
    is_account_read_only,
)
from tests.support.database_rows import add_new_user, add_subscription_of_user

pytestmark = [allure.feature("billing")]

READ_ONLY_STORY = "DATA_MODEL §5"

NOW = datetime(2026, 5, 4, 10, 0, tzinfo=UTC)
PERIOD_START = NOW - timedelta(days=60)
ONE_MOMENT = timedelta(microseconds=1)


async def _add_subscription(
    session: AsyncSession,
    user_id: UUID,
    subscription_status: SubscriptionStatus,
    period_end: datetime,
    **column_values: object,
) -> UUID:
    subscription = await add_subscription_of_user(
        session,
        user_id,
        subscription_status,
        None,
        current_period_start=PERIOD_START,
        current_period_end=period_end,
        **column_values,
    )
    return subscription.id


@pytest.mark.parametrize(
    ("subscription_status", "period_end", "expected_read_only"),
    [
        pytest.param("trialing", NOW + timedelta(days=1), False, id="trial runs"),
        pytest.param("trialing", NOW + ONE_MOMENT, False, id="moment before the end"),
        # The hourly job has not run yet, but the trial is over.
        pytest.param("trialing", NOW, True, id="exactly at the end"),
        pytest.param("trialing", NOW - ONE_MOMENT, True, id="moment after the end"),
        pytest.param("expired", NOW + timedelta(days=1), True, id="expired trial"),
        pytest.param("active", NOW + timedelta(days=1), False, id="paid"),
        # The webhook of Stripe is late. A paying user is never locked out.
        pytest.param("active", NOW - timedelta(days=9), False, id="paid, late webhook"),
        pytest.param("past_due", NOW + timedelta(days=1), True, id="payment failed"),
        pytest.param("canceled", NOW + timedelta(days=1), True, id="canceled"),
    ],
)
async def test_one_subscription_decides_about_read_only(
    test_database_session: AsyncSession,
    subscription_status: str,
    period_end: datetime,
    expected_read_only: bool,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange
    session = test_database_session
    user = await add_new_user(session)
    subscription_id = await _add_subscription(
        session, user.id, SubscriptionStatus(subscription_status), period_end
    )

    # Act
    is_read_only = await is_account_read_only(session, user.id, NOW)
    current_subscription = await get_current_subscription(session, user.id, NOW)

    # Assert: both functions always agree.
    assert is_read_only is expected_read_only
    current_id = None if current_subscription is None else current_subscription.id
    assert current_id == (None if expected_read_only else subscription_id)


async def test_user_without_a_row_is_read_only(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange: only another user has a running subscription.
    session = test_database_session
    other_user = await add_new_user(session)
    await _add_subscription(
        session, other_user.id, SubscriptionStatus.ACTIVE, NOW + timedelta(days=1)
    )
    user = await add_new_user(session)

    # Act
    is_read_only = await is_account_read_only(session, user.id, NOW)

    # Assert
    assert is_read_only is True


async def test_paid_row_counts_after_the_trial_has_expired(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange
    session = test_database_session
    user = await add_new_user(session)
    await _add_subscription(
        session, user.id, SubscriptionStatus.EXPIRED, NOW - timedelta(days=1)
    )
    paid_id = await _add_subscription(
        session, user.id, SubscriptionStatus.ACTIVE, NOW + timedelta(days=30)
    )

    # Act
    current_subscription = await get_current_subscription(session, user.id, NOW)

    # Assert
    assert current_subscription is not None
    assert current_subscription.id == paid_id
    assert await is_account_read_only(session, user.id, NOW) is False


@pytest.mark.parametrize("paid_first", [True, False])
async def test_paid_row_goes_before_a_longer_trial(
    test_database_session: AsyncSession, paid_first: bool
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange: the user paid during the trial. The trial would end later.
    session = test_database_session
    user = await add_new_user(session)
    periods = {
        SubscriptionStatus.ACTIVE: NOW + timedelta(days=1),
        SubscriptionStatus.TRIALING: NOW + timedelta(days=9),
    }
    subscription_ids: dict[SubscriptionStatus, UUID] = {}
    for status in sorted(periods, reverse=not paid_first):
        subscription_ids[status] = await _add_subscription(
            session, user.id, status, periods[status]
        )

    # Act
    current_subscription = await get_current_subscription(session, user.id, NOW)

    # Assert
    assert current_subscription is not None
    assert current_subscription.id == subscription_ids[SubscriptionStatus.ACTIVE]


async def test_paid_row_with_the_latest_end_goes_first(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange: the ids are against the order of the ends, so a choice by the
    # id alone would be seen.
    session = test_database_session
    user = await add_new_user(session)
    ends_by_id = {
        UUID(int=3): NOW + timedelta(days=1),
        UUID(int=1): NOW + timedelta(days=30),
        UUID(int=2): NOW + timedelta(days=5),
    }
    for subscription_id, period_end in ends_by_id.items():
        await _add_subscription(
            session,
            user.id,
            SubscriptionStatus.ACTIVE,
            period_end,
            id=subscription_id,
        )

    # Act
    current_subscription = await get_current_subscription(session, user.id, NOW)

    # Assert
    assert current_subscription is not None
    assert current_subscription.id == UUID(int=1)


@pytest.mark.parametrize("id_numbers", [(1, 2), (2, 1)])
async def test_the_id_decides_between_equal_rows(
    test_database_session: AsyncSession, id_numbers: tuple[int, int]
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange: two equal paid rows, saved in both orders.
    session = test_database_session
    user = await add_new_user(session)
    for id_number in id_numbers:
        await _add_subscription(
            session,
            user.id,
            SubscriptionStatus.ACTIVE,
            NOW + timedelta(days=30),
            id=UUID(int=id_number),
        )

    # Act
    current_subscription = await get_current_subscription(session, user.id, NOW)

    # Assert: always the same one.
    assert current_subscription is not None
    assert current_subscription.id == UUID(int=2)


async def test_current_subscription_holds_the_limit_of_its_plan(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange: a second, paid plan has other values. Its row is canceled.
    session = test_database_session
    user = await add_new_user(session)
    await add_subscription_of_user(
        session,
        user.id,
        SubscriptionStatus.CANCELED,
        {"transaction_limit": 50, "limit_scope": "total"},
    )
    subscription = await add_subscription_of_user(
        session,
        user.id,
        SubscriptionStatus.TRIALING,
        {"transaction_limit": 3, "limit_scope": "per_authority"},
        current_period_start=PERIOD_START,
        current_period_end=NOW + timedelta(days=1),
    )

    # Act
    current_subscription = await get_current_subscription(session, user.id, NOW)

    # Assert
    assert current_subscription is not None
    assert (
        current_subscription.plan_id,
        current_subscription.transaction_limit,
        current_subscription.limit_scope,
    ) == (subscription.plan_id, 3, "per_authority")
