"""API tests: `GET /billing/plans` and `GET /billing/subscription` (API_DESIGN §4.8).

Every amount, limit and name is invented and differs from the launch plans. The
tests compare whole answers, so a field that a user must not see is found.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.billing.constants import (
    LimitScope,
    PaymentMethodType,
    PlanType,
    StripeSyncStatus,
    SubscriptionStatus,
)
from app.features.billing.models import PlanPrice, Subscription
from app.features.transactions.constants import TransactionStatus
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.payment.fake import FakePaymentAdapter
from tests.factories.authorities import build_authority
from tests.factories.billing import build_plan_price
from tests.factories.transactions import build_transaction
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.database_rows import (
    add_and_flush,
    add_new_plan,
    save_and_commit_rows,
    save_subscription_of_user,
)
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.recorded_task_sender import RecordedTaskSender

pytestmark = [allure.feature("billing")]

PLAN_STORY = "PRD B-02"
USAGE_STORY = "PRD B-07"
READ_ONLY_STORY = "PRD B-09"
REPAIR_STORY = "ARCHITECTURE §7.6"

REPAIR_TASK_NAME = "app.features.billing.tasks.repair_payments_of_user"

PLANS_PATH = "/api/v1/billing/plans"
SUBSCRIPTION_PATH = "/api/v1/billing/subscription"

NEXT_WEEK = NOW + timedelta(days=7)
YESTERDAY = NOW - timedelta(days=1)
LONG_AGO = NOW - timedelta(days=60)

NO_PLAN = {
    "is_read_only": True,
    "subscription": None,
    "usage": None,
    "chat_message_limit_per_letter": None,
}


async def _save_user_with_header(
    engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_status: AccountStatus = AccountStatus.ACTIVE,
) -> tuple[UUID, dict[str, str]]:
    user_id = await save_user(engine, account_status)
    access_token = sign_access_token(build_claims(user_id), signing_key)
    return user_id, build_bearer_header(access_token)


async def _save_subscription(
    engine: AsyncEngine,
    user_id: UUID,
    subscription_status: str,
    ends_at: datetime = NEXT_WEEK,
    **plan_values: object,
) -> UUID:
    return await save_subscription_of_user(
        engine,
        user_id,
        subscription_status,
        plan_values,
        current_period_start=LONG_AGO,
        current_period_end=ends_at,
    )


@pytest.mark.parametrize("path", [PLANS_PATH, SUBSCRIPTION_PATH])
async def test_billing_route_returns_401_without_a_login(
    path: str, access_level_client: httpx.AsyncClient
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await access_level_client.get(path)

    assert response.status_code == 401
    assert response.json().get("code") == "authentication_required"


async def test_list_plans_returns_only_plans_that_can_be_bought(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(PLAN_STORY)

    # Arrange: three plans in the wrong order. Two have the same price.
    synced = StripeSyncStatus.SYNCED
    async with create_session_factory(test_database_engine).begin() as session:
        expensive = await add_new_plan(
            session,
            display_name="A expensive",
            limit_scope=LimitScope.PER_AUTHORITY,
            transaction_limit=3,
        )
        second = await add_new_plan(session, display_name="C same price")
        first = await add_new_plan(session, display_name="B same price")
        for plan, cents in ((expensive, 1100), (second, 300), (first, 300)):
            await add_and_flush(
                session, build_plan_price(plan.id, synced, price_amount_cents=cents)
            )
        # An old price of an offered plan, which Stripe still knows.
        await add_and_flush(
            session,
            build_plan_price(
                expensive.id, synced, price_amount_cents=100, is_current=False
            ),
        )

        # Arrange: plans that nobody can subscribe to.
        inactive = await add_new_plan(session, is_active=False)
        await add_and_flush(session, build_plan_price(inactive.id, synced))
        for stripe_sync_status in (StripeSyncStatus.PENDING, StripeSyncStatus.FAILED):
            plan = await add_new_plan(session)
            await add_and_flush(session, build_plan_price(plan.id, stripe_sync_status))
        trial = await add_new_plan(session, PlanType.TRIAL)
        await add_and_flush(session, build_plan_price(trial.id, synced))
        await add_new_plan(session, display_name="Without a price")
    _, header = await _save_user_with_header(test_database_engine, signing_key)

    # Act
    response = await access_level_client.get(PLANS_PATH, headers=header)

    # Assert
    cheap = {
        "price_amount_cents": 300,
        "currency": "EUR",
        "transaction_limit": 7,
        "limit_scope": "total",
        "chat_message_limit_per_letter": 9,
    }
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {"id": str(first.id), "display_name": "B same price"} | cheap,
            {"id": str(second.id), "display_name": "C same price"} | cheap,
            {
                "id": str(expensive.id),
                "display_name": "A expensive",
                "price_amount_cents": 1100,
                "currency": "EUR",
                "transaction_limit": 3,
                "limit_scope": "per_authority",
                "chat_message_limit_per_letter": 9,
            },
        ]
    }


@pytest.mark.parametrize(
    ("rows", "expected_status", "is_read_only"),
    [
        ([], None, True),
        ([("trialing", NEXT_WEEK)], "trialing", False),
        # The hourly job has not set it to `expired` yet.
        ([("trialing", YESTERDAY)], None, True),
        ([("expired", YESTERDAY)], None, True),
        ([("active", NEXT_WEEK)], "active", False),
        # The webhook of the next payment is late.
        ([("active", YESTERDAY)], "active", False),
        ([("past_due", NEXT_WEEK)], "past_due", True),
        ([("canceled", NEXT_WEEK)], None, True),
        ([("trialing", NEXT_WEEK), ("active", YESTERDAY)], "active", False),
        ([("trialing", NEXT_WEEK), ("past_due", YESTERDAY)], "trialing", False),
        ([("past_due", NEXT_WEEK), ("active", YESTERDAY)], "active", False),
        ([("expired", NEXT_WEEK), ("past_due", YESTERDAY)], "past_due", True),
        ([("canceled", NEXT_WEEK), ("past_due", YESTERDAY)], "past_due", True),
        ([("expired", YESTERDAY), ("canceled", YESTERDAY)], None, True),
    ],
)
async def test_get_subscription_follows_the_status_of_all_rows(
    rows: list[tuple[str, datetime]],
    expected_status: str | None,
    is_read_only: bool,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    for subscription_status, ends_at in rows:
        await _save_subscription(
            test_database_engine, user_id, subscription_status, ends_at
        )

    # Act
    response = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)

    # Assert: a read-only account has no limits, whatever the reason is.
    assert response.status_code == 200
    answer = response.json()
    subscription = answer.get("subscription") or {}
    assert subscription.get("subscription_status") == expected_status
    assert answer.get("is_read_only") is is_read_only
    assert (answer.get("usage") is None) is is_read_only
    chat_limit = answer.get("chat_message_limit_per_letter")
    assert chat_limit == (None if is_read_only else 9)


async def test_get_subscription_shows_the_newest_failed_payment(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange: the newest one is saved in the middle. A newer canceled one and
    # one of another user must not be shown.
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    other_user_id, _ = await _save_user_with_header(test_database_engine, signing_key)
    for owner_id, status, days, plan_name in (
        (user_id, SubscriptionStatus.PAST_DUE, -40, "Oldest"),
        (user_id, SubscriptionStatus.PAST_DUE, -2, "Newest"),
        (user_id, SubscriptionStatus.PAST_DUE, -20, "Older"),
        (user_id, SubscriptionStatus.CANCELED, 5, "Canceled"),
        (other_user_id, SubscriptionStatus.PAST_DUE, 5, "Not mine"),
    ):
        await _save_subscription(
            test_database_engine,
            owner_id,
            status,
            NOW + timedelta(days=days),
            display_name=plan_name,
        )

    # Act
    response = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)

    # Assert
    assert response.json() == NO_PLAN | {
        "subscription": {
            "plan_name": "Newest",
            "is_trial": False,
            "subscription_status": "past_due",
            "current_period_end": "2026-12-03T12:00:00Z",
            "canceled_at": None,
            "access_ends_at": None,
            "payment_method_type": "sepa_debit",
            "price_amount_cents": 650,
            "currency": "EUR",
        }
    }


@pytest.mark.parametrize(
    ("failed_before", "is_read_only"),
    [
        (timedelta(0), False),
        (timedelta(days=7) - timedelta(seconds=1), False),
        (timedelta(days=7), True),
    ],
)
async def test_get_subscription_says_until_when_the_access_stays(
    failed_before: timedelta,
    is_read_only: bool,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(READ_ONLY_STORY)

    # Arrange
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    failed_at = NOW - failed_before
    await save_subscription_of_user(
        test_database_engine,
        user_id,
        SubscriptionStatus.PAST_DUE,
        past_due_since=failed_at,
    )

    # Act
    response = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)

    # Assert: the user sees the failed payment in both cases.
    answer = response.json()
    assert answer.get("is_read_only") is is_read_only
    assert (answer.get("usage") is None) is is_read_only
    subscription = answer.get("subscription") or {}
    assert subscription.get("subscription_status") == "past_due"
    ends_at = subscription.get("access_ends_at")
    assert ends_at is not None
    assert datetime.fromisoformat(ends_at) == failed_at + timedelta(days=7)


@dataclass
class ReturningUser:
    """A user who was on the payment page, and the queue of the app."""

    application: FastAPI
    client: httpx.AsyncClient
    engine: AsyncEngine
    user_id: UUID
    header: dict[str, str]
    task_sender: RecordedTaskSender

    async def look_at_the_plan(self) -> int:
        """Read the overview and give the status of the answer."""
        response = await self.client.get(SUBSCRIPTION_PATH, headers=self.header)
        return response.status_code


@pytest.fixture
async def returning_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    task_sender: RecordedTaskSender,
) -> ReturningUser:
    """Give a user with a customer number and without a plan. Payments are on."""
    access_level_application.state.payment_adapter = FakePaymentAdapter()
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    async with create_session_factory(test_database_engine).begin() as session:
        await session.execute(
            update(User)
            .where(User.id == user_id)
            .values(stripe_customer_id="cus_invented1")
        )
    return ReturningUser(
        application=access_level_application,
        client=access_level_client,
        engine=test_database_engine,
        user_id=user_id,
        header=header,
        task_sender=task_sender,
    )


async def test_reading_the_plan_starts_one_repair_a_minute(
    returning_user: ReturningUser,
) -> None:
    allure.dynamic.story(REPAIR_STORY)

    statuses = [await returning_user.look_at_the_plan() for _ in range(3)]

    assert statuses == [200, 200, 200]
    assert returning_user.task_sender.sent_tasks == [
        (REPAIR_TASK_NAME, returning_user.user_id)
    ]


@pytest.mark.parametrize(
    ("subscription_status", "is_started"),
    [("trialing", True), ("past_due", True), ("canceled", True), ("active", False)],
)
async def test_repair_starts_only_without_an_active_paid_plan(
    subscription_status: str, is_started: bool, returning_user: ReturningUser
) -> None:
    allure.dynamic.story(REPAIR_STORY)
    await _save_subscription(
        returning_user.engine, returning_user.user_id, subscription_status
    )

    assert await returning_user.look_at_the_plan() == 200

    assert bool(returning_user.task_sender.sent_tasks) is is_started


async def test_repair_does_not_start_when_payments_are_off(
    returning_user: ReturningUser,
) -> None:
    allure.dynamic.story(REPAIR_STORY)
    returning_user.application.state.payment_adapter = None

    assert await returning_user.look_at_the_plan() == 200

    assert returning_user.task_sender.sent_tasks == []


async def test_repair_does_not_start_without_a_customer_number(
    returning_user: ReturningUser, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    allure.dynamic.story(REPAIR_STORY)
    _, returning_user.header = await _save_user_with_header(
        returning_user.engine, signing_key
    )

    assert await returning_user.look_at_the_plan() == 200

    assert returning_user.task_sender.sent_tasks == []


async def test_lost_queue_does_not_hide_the_plan(
    returning_user: ReturningUser,
) -> None:
    allure.dynamic.story(REPAIR_STORY)
    returning_user.task_sender.is_unavailable = True

    assert await returning_user.look_at_the_plan() == 200


async def test_lost_counter_store_does_not_hide_the_plan(
    returning_user: ReturningUser,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(REPAIR_STORY)
    rate_limit_counter_store.is_unavailable = True

    assert await returning_user.look_at_the_plan() == 200

    assert returning_user.task_sender.sent_tasks == []


async def test_billing_routes_are_open_with_an_incomplete_profile(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    # Arrange: a verified user has not completed the profile yet.
    _, header = await _save_user_with_header(
        test_database_engine, signing_key, AccountStatus.VERIFIED
    )

    # Act
    plans = await access_level_client.get(PLANS_PATH, headers=header)
    subscription = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)

    # Assert
    assert (plans.status_code, plans.json()) == (200, {"items": []})
    assert (subscription.status_code, subscription.json()) == (200, NO_PLAN)


async def test_get_subscription_shows_the_trial_without_a_price(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)

    # Arrange: two letters count. A failed one, one of last month and one of
    # another user do not. The first moment of December in Berlin counts.
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    other_user_id, _ = await _save_user_with_header(test_database_engine, signing_key)
    await _save_subscription(
        test_database_engine,
        user_id,
        SubscriptionStatus.TRIALING,
        display_name="Invented trial",
        transaction_limit=5,
        chat_message_limit_per_letter=0,
    )
    month_start = datetime.fromisoformat("2026-12-01T00:00:00+01:00")
    failed = TransactionStatus.FAILED
    await save_and_commit_rows(
        test_database_engine,
        build_transaction(user_id, started_at=NOW),
        build_transaction(user_id, started_at=month_start),
        build_transaction(user_id, started_at=NOW, transaction_status=failed),
        build_transaction(user_id, started_at=month_start - timedelta(seconds=1)),
        build_transaction(other_user_id, started_at=NOW),
    )

    # Act
    response = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)

    # Assert: a chat limit of 0 stays 0, it is not "no limit".
    assert response.status_code == 200
    assert response.json() == {
        "is_read_only": False,
        "subscription": {
            "plan_name": "Invented trial",
            "is_trial": True,
            "subscription_status": "trialing",
            "current_period_end": "2026-12-12T12:00:00Z",
            "canceled_at": None,
            "access_ends_at": None,
            "payment_method_type": None,
            "price_amount_cents": None,
            "currency": None,
        },
        "usage": {
            "limit_scope": "total",
            "transaction_limit": 5,
            "used_this_month": 2,
            "remaining_this_month": 3,
            "per_authority": None,
            "resets_on": "2027-01-01",
        },
        "chat_message_limit_per_letter": 0,
    }


async def test_get_subscription_shows_the_own_price_after_a_price_change(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-08")

    # Arrange: the user pays 650 cents and has canceled to the end of the
    # period. Then the price of the plan goes up.
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    subscription_id = await save_subscription_of_user(
        test_database_engine,
        user_id,
        SubscriptionStatus.ACTIVE,
        current_period_end=NEXT_WEEK,
        canceled_at=YESTERDAY,
        payment_method_type=PaymentMethodType.PAYPAL,
    )
    async with create_session_factory(test_database_engine).begin() as session:
        subscription = await session.get_one(Subscription, subscription_id)
        await session.execute(update(PlanPrice).values(is_current=False))
        new_price = build_plan_price(
            subscription.plan_id, StripeSyncStatus.SYNCED, price_amount_cents=990
        )
        await add_and_flush(session, new_price)

    # Act
    response = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)
    plans = await access_level_client.get(PLANS_PATH, headers=header)

    # Assert: a new subscriber pays the new price, this user the old one.
    assert response.json().get("subscription") == {
        "plan_name": "Invented plan",
        "is_trial": False,
        "subscription_status": "active",
        "current_period_end": "2026-12-12T12:00:00Z",
        "canceled_at": "2026-12-04T12:00:00Z",
        "access_ends_at": None,
        "payment_method_type": "paypal",
        "price_amount_cents": 650,
        "currency": "EUR",
    }
    [offered_plan] = plans.json().get("items")
    assert offered_plan.get("price_amount_cents") == 990


async def test_get_subscription_names_every_authority_of_the_month(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)

    # Arrange: the admin has lowered the limit to 2 after three letters, and
    # switched one authority off. One letter has no authority yet.
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    await _save_subscription(
        test_database_engine,
        user_id,
        SubscriptionStatus.ACTIVE,
        limit_scope=LimitScope.PER_AUTHORITY,
        transaction_limit=2,
    )
    async with create_session_factory(test_database_engine).begin() as session:
        last = build_authority(display_name="Zoll")
        inactive = build_authority(display_name="amt B", is_active=False)
        first = build_authority(display_name="Amt A")
        unused = build_authority(display_name="Amt C")
        session.add_all([last, inactive, first, unused])
        await session.flush()
        authority_ids = [last.id] * 3 + [inactive.id, first.id, first.id, None]
        session.add_all(
            build_transaction(user_id, started_at=NOW, authority_id=authority_id)
            for authority_id in authority_ids
        )

    # Act
    response = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)

    # Assert: never below 0, and the letter without an authority counts only
    # in the sum.
    assert response.json().get("usage") == {
        "limit_scope": "per_authority",
        "transaction_limit": 2,
        "used_this_month": 7,
        "remaining_this_month": None,
        "per_authority": [
            {
                "authority_id": str(authority.id),
                "display_name": display_name,
                "used_this_month": used_count,
                "remaining_this_month": remaining_count,
            }
            for authority, display_name, used_count, remaining_count in (
                (first, "Amt A", 2, 0),
                (inactive, "amt B", 1, 1),
                (last, "Zoll", 3, 0),
            )
        ],
        "resets_on": "2027-01-01",
    }


async def test_get_subscription_never_shows_a_negative_rest(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(USAGE_STORY)

    # Arrange: the admin has lowered the limit to 1 after two letters.
    user_id, header = await _save_user_with_header(test_database_engine, signing_key)
    await _save_subscription(
        test_database_engine, user_id, SubscriptionStatus.ACTIVE, transaction_limit=1
    )
    await save_and_commit_rows(
        test_database_engine,
        build_transaction(user_id, started_at=NOW),
        build_transaction(user_id, started_at=NOW),
    )

    # Act
    response = await access_level_client.get(SUBSCRIPTION_PATH, headers=header)

    # Assert
    usage = response.json().get("usage")
    assert (usage.get("used_this_month"), usage.get("remaining_this_month")) == (2, 0)
