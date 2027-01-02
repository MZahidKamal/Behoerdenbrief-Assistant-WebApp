"""API tests: the payment page and the portal (T-304, T-305, API_DESIGN §4.8).

Stripe is a fake in memory that keeps the rules of its idempotency keys.
"""

import asyncio
import logging
import random
from dataclasses import dataclass, replace
from datetime import date, timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import func, literal_column, select, table, update
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.requests import Request

from app.core.database import create_session_factory
from app.core.security import AccountDeletedError
from app.features.billing import payment_page_service
from app.features.billing.models import PlanPrice, Subscription
from app.features.billing.payment_page_service import (
    MAXIMUM_SESSION_ATTEMPTS,
    MINIMUM_TIME_LEFT_TO_PAY,
    PayingUser,
    open_checkout_page,
)
from app.features.billing.router import get_subscription_page_url
from app.features.users import repository as users_repository
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.payment.base import (
    CheckoutSession,
    CheckoutSessionStatus,
    PaymentAccountRefusedError,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
    RunningSubscription,
)
from app.integrations.payment.fake import FakePaymentAdapter
from app.integrations.payment.stripe_webhook import StripeEventReader
from tests.factories.billing import build_plan_price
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
    save_subscription_of_user,
)
from tests.support.manual_clock import ManualClock
from tests.support.stripe_events import WEBHOOK_SECRET

pytestmark = [allure.feature("billing")]

CHECKOUT_STORY = "PRD B-03"
PORTAL_STORY = "PRD B-05"
ACCESS_STORY = "API_DESIGN §2.2"
ONE_PAYMENT_STORY = "ARCHITECTURE §7.6"
LOG_STORY = "SECURITY §15"

CHECKOUT_PATH = "/api/v1/billing/checkout-sessions"
PORTAL_PATH = "/api/v1/billing/portal-sessions"
SAVED_CUSTOMER_ID = "cus_saved"


@dataclass
class PaymentTest:
    """A logged-in user, the fake of Stripe and the TestDB."""

    application: FastAPI
    client: httpx.AsyncClient
    engine: AsyncEngine
    signing_key: ec.EllipticCurvePrivateKey
    stripe: FakePaymentAdapter
    user_id: UUID
    header: dict[str, str]

    async def add_user(
        self, account_status: AccountStatus = AccountStatus.ACTIVE
    ) -> tuple[UUID, dict[str, str]]:
        """Save another user and sign a token for this user."""
        user_id = await save_user(self.engine, account_status)
        access_token = sign_access_token(build_claims(user_id), self.signing_key)
        return user_id, build_bearer_header(access_token)

    async def add_plan(
        self,
        stripe_sync_status: str = "synced",
        plan_type: str = "paid",
        **plan_values: object,
    ) -> UUID:
        """Save a plan with its current price."""
        async with create_session_factory(self.engine).begin() as session:
            plan = await add_new_plan(session, plan_type, **plan_values)
            await add_and_flush(session, build_plan_price(plan.id, stripe_sync_status))
            return plan.id

    async def checkout(
        self, plan_id: UUID, header: dict[str, str] | None = None
    ) -> httpx.Response:
        """Ask for the payment page of a plan."""
        return await self.client.post(
            CHECKOUT_PATH, json={"plan_id": str(plan_id)}, headers=header or self.header
        )

    async def open_portal(self) -> httpx.Response:
        """Ask for the portal."""
        return await self.client.post(PORTAL_PATH, headers=self.header)

    async def save_customer(self) -> None:
        """Give the user a customer number from an earlier request."""
        async with create_session_factory(self.engine).begin() as session:
            await session.execute(
                update(User)
                .where(User.id == self.user_id)
                .values(stripe_customer_id=SAVED_CUSTOMER_ID)
            )

    async def read_user(self) -> User:
        """Read the user from the database."""
        async with create_session_factory(self.engine)() as session:
            return await session.get_one(User, self.user_id)

    async def read_email(self) -> str:
        """Read the address of the user."""
        email = (await self.read_user()).email
        assert email is not None
        return email

    async def read_price(self, plan_id: UUID) -> PlanPrice:
        """Read the current price of a plan."""
        async with create_session_factory(self.engine)() as session:
            result = await session.execute(
                select(PlanPrice).where(PlanPrice.plan_id == plan_id)
            )
            return result.scalar_one()

    async def count_subscriptions(self) -> int:
        """Count all rows of `subscriptions`."""
        async with create_session_factory(self.engine)() as session:
            result = await session.execute(select(func.count(Subscription.id)))
            return result.scalar_one()


@pytest.fixture
async def payment_test(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> PaymentTest:
    """Give an active user without any plan, so the account is read-only."""
    stripe = FakePaymentAdapter()
    stripe.now = NOW
    access_level_application.state.payment_adapter = stripe
    access_level_application.state.payment_event_reader = StripeEventReader(
        SecretStr(WEBHOOK_SECRET)
    )
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_access_token(build_claims(user_id), signing_key)
    return PaymentTest(
        application=access_level_application,
        client=access_level_client,
        engine=test_database_engine,
        signing_key=signing_key,
        stripe=stripe,
        user_id=user_id,
        header=build_bearer_header(access_token),
    )


def _assert_problem(response: httpx.Response, status: int, code: str) -> None:
    assert (response.status_code, response.json().get("code")) == (status, code)


def _get_payment_url(session: CheckoutSession) -> str:
    assert session.payment_url is not None
    return session.payment_url


# Access.


@pytest.mark.parametrize("path", [CHECKOUT_PATH, PORTAL_PATH])
async def test_payment_route_returns_401_without_a_login(
    path: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    response = await payment_test.client.post(path, json={"plan_id": str(uuid4())})

    _assert_problem(response, 401, "authentication_required")
    assert payment_test.stripe.calls == []


@pytest.mark.parametrize("path", [CHECKOUT_PATH, PORTAL_PATH])
@pytest.mark.parametrize(
    ("account_status", "code"),
    [
        (AccountStatus.VERIFIED, "profile_incomplete"),
        (AccountStatus.DELETED, "account_deleted"),
    ],
)
async def test_payment_route_needs_an_active_account(
    path: str, account_status: AccountStatus, code: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    # Payments are off too. The account is checked first.
    payment_test.application.state.payment_adapter = None
    _, header = await payment_test.add_user(account_status)

    response = await payment_test.client.post(
        path, json={"plan_id": str(uuid4())}, headers=header
    )

    assert response.json().get("code") == code
    assert payment_test.stripe.calls == []


@pytest.mark.parametrize("path", [CHECKOUT_PATH, PORTAL_PATH])
async def test_payment_route_returns_503_when_payments_are_off(
    path: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    plan_id = await payment_test.add_plan()
    payment_test.application.state.payment_adapter = None

    response = await payment_test.client.post(
        path, json={"plan_id": str(plan_id)}, headers=payment_test.header
    )

    _assert_problem(response, 503, "service_unavailable")


async def test_nobody_can_pay_while_no_event_can_arrive(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    payment_test.application.state.payment_event_reader = None

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, 503, "service_unavailable")
    assert payment_test.stripe.calls == []
    # Who pays already must still be able to cancel.
    assert (await payment_test.open_portal()).status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"plan_id": "monthly"},
        {"plan_id": str(uuid4()), "price_amount_cents": 1},
        {"plan_id": str(uuid4()), "customer_id": "cus_other"},
        {"plan_id": str(uuid4()), "return_url": "https://other.example.test"},
    ],
    ids=["empty", "no-id", "amount", "customer", "return-url"],
)
async def test_checkout_accepts_only_the_plan(
    body: dict[str, object], payment_test: PaymentTest
) -> None:
    allure.dynamic.story(CHECKOUT_STORY)

    response = await payment_test.client.post(
        CHECKOUT_PATH, json=body, headers=payment_test.header
    )

    assert response.status_code == 422
    assert payment_test.stripe.calls == []


# The payment page.


async def test_checkout_uses_only_values_of_the_server(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    plan_id = await payment_test.add_plan()
    price = await payment_test.read_price(plan_id)
    stripe = payment_test.stripe

    response = await payment_test.checkout(plan_id)

    assert response.status_code == 201
    (open_session,) = stripe.list_open_sessions()
    assert response.json() == {"checkout_url": open_session.payment_url}
    customer_id = stripe.customer_ids[payment_test.user_id]
    (new_session,) = stripe.new_sessions
    assert (
        new_session.user_id,
        new_session.customer_id,
        new_session.plan_price_id,
        new_session.provider_price_id,
        new_session.previous_session_id,
    ) == (payment_test.user_id, customer_id, price.id, price.stripe_price_id, None)
    # No result of the payment is in the address.
    assert new_session.return_url.endswith("/subscription")
    assert stripe.customer_email_addresses == {
        customer_id: await payment_test.read_email()
    }
    assert (await payment_test.read_user()).stripe_customer_id == customer_id
    # Only the webhook creates a subscription.
    assert await payment_test.count_subscriptions() == 0


@pytest.mark.parametrize("subscription_status", ["trialing", "expired", "canceled"])
async def test_checkout_is_open_after_a_trial_or_a_canceled_plan(
    subscription_status: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    plan_id = await payment_test.add_plan()
    await save_subscription_of_user(
        payment_test.engine, payment_test.user_id, subscription_status
    )

    response = await payment_test.checkout(plan_id)

    assert response.status_code == 201


@pytest.mark.parametrize("subscription_status", ["active", "past_due"])
async def test_checkout_refuses_a_second_paid_subscription(
    subscription_status: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await save_subscription_of_user(
        payment_test.engine, payment_test.user_id, subscription_status
    )

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, 409, "subscription_already_active")
    assert payment_test.stripe.calls == []


async def test_subscription_of_another_user_does_not_count(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    plan_id = await payment_test.add_plan()
    other_user_id, other_header = await payment_test.add_user()
    await save_subscription_of_user(payment_test.engine, other_user_id, "active")

    response = await payment_test.checkout(plan_id)
    other_response = await payment_test.checkout(plan_id, other_header)

    assert response.status_code == 201
    _assert_problem(other_response, 409, "subscription_already_active")


@pytest.mark.parametrize(
    ("stripe_sync_status", "plan_type", "is_active"),
    [
        ("pending", "paid", True),
        ("failed", "paid", True),
        ("synced", "paid", False),
        ("synced", "trial", True),
    ],
    ids=["pending", "failed", "inactive", "trial"],
)
async def test_checkout_refuses_a_plan_that_is_not_offered(
    stripe_sync_status: str,
    plan_type: str,
    is_active: bool,
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    plan_id = await payment_test.add_plan(
        stripe_sync_status, plan_type, is_active=is_active
    )

    response = await payment_test.checkout(plan_id)
    unknown_plan_response = await payment_test.checkout(uuid4())

    _assert_problem(response, 409, "plan_not_available")
    _assert_problem(unknown_plan_response, 409, "plan_not_available")
    assert payment_test.stripe.calls == []


async def test_checkout_never_uses_an_old_price(payment_test: PaymentTest) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    async with create_session_factory(payment_test.engine).begin() as session:
        plan = await add_new_plan(session)
        old_price = build_plan_price(plan.id, "synced", is_current=False)
        await add_and_flush(session, old_price)

    response = await payment_test.checkout(plan.id)

    _assert_problem(response, 409, "plan_not_available")


# The customer.


async def test_saved_customer_is_used_again(payment_test: PaymentTest) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()

    await payment_test.checkout(plan_id)

    assert payment_test.stripe.customer_ids == {}
    (new_session,) = payment_test.stripe.new_sessions
    assert new_session.customer_id == SAVED_CUSTOMER_ID


async def test_customer_of_a_broken_request_is_found_again(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    plan_id = await payment_test.add_plan()
    payment_test.stripe.customer_ids[payment_test.user_id] = "cus_earlier"

    await payment_test.checkout(plan_id)

    assert "create_customer" not in payment_test.stripe.calls
    assert (await payment_test.read_user()).stripe_customer_id == "cus_earlier"


async def test_customer_that_was_saved_first_wins(payment_test: PaymentTest) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()

    async def save_another_customer(name: str) -> None:
        if name == "create_customer":
            await payment_test.save_customer()

    payment_test.stripe.during_call = save_another_customer

    await payment_test.checkout(plan_id)

    (new_session,) = payment_test.stripe.new_sessions
    assert new_session.customer_id == SAVED_CUSTOMER_ID
    assert (await payment_test.read_user()).stripe_customer_id == SAVED_CUSTOMER_ID


async def test_account_deleted_during_the_request_gets_no_page(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ACCESS_STORY)
    plan_id = await payment_test.add_plan()

    async def delete_account(name: str) -> None:
        if name == "create_customer":
            async with create_session_factory(payment_test.engine).begin() as session:
                await users_repository.set_account_deleted(
                    session,
                    payment_test.user_id,
                    NOW,
                    identity_data_retained_until=date(2027, 12, 5),
                )

    payment_test.stripe.during_call = delete_account

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, AccountDeletedError.status, AccountDeletedError.code)
    assert payment_test.stripe.new_sessions == []
    assert (await payment_test.read_user()).stripe_customer_id is None


def _delete_account_during(payment_test: PaymentTest, call_name: str) -> None:
    """Let another request delete the account in the middle of this call."""

    async def delete_account(name: str) -> None:
        if name == call_name:
            async with create_session_factory(payment_test.engine).begin() as session:
                await users_repository.set_account_deleted(
                    session,
                    payment_test.user_id,
                    NOW,
                    identity_data_retained_until=date(2027, 12, 5),
                )

    payment_test.stripe.during_call = delete_account


@pytest.mark.parametrize(
    ("has_open_page", "call_name"),
    [(False, "create_checkout_session"), (True, "list_running_subscriptions")],
    ids=["new-page", "page-of-before"],
)
async def test_page_of_an_account_deleted_meanwhile_is_ended(
    has_open_page: bool, call_name: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    if has_open_page:
        await payment_test.checkout(plan_id)
    _delete_account_during(payment_test, call_name)

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, AccountDeletedError.status, AccountDeletedError.code)
    assert len(payment_test.stripe.new_sessions) == 1
    assert payment_test.stripe.list_open_sessions() == []


async def test_paid_page_of_a_deleted_account_gives_no_link(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    await payment_test.checkout(plan_id)
    (session,) = payment_test.stripe.list_open_sessions()
    _delete_account_during(payment_test, "list_running_subscriptions")
    delete_account = payment_test.stripe.during_call
    assert delete_account is not None

    async def delete_account_and_pay(name: str) -> None:
        await delete_account(name)
        if name == "end_checkout_session":
            payment_test.stripe.set_session_status(
                session.session_id, CheckoutSessionStatus.COMPLETE
            )

    payment_test.stripe.during_call = delete_account_and_pay

    response = await payment_test.checkout(plan_id)

    # The job finds the new subscription.
    _assert_problem(response, AccountDeletedError.status, AccountDeletedError.code)


async def test_page_that_cannot_be_ended_gives_a_deleted_account_no_link(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    _delete_account_during(payment_test, "create_checkout_session")
    payment_test.stripe.problems["end_checkout_session"] = [
        PaymentProviderUnavailableError("Invented.")
    ]

    response = await payment_test.checkout(plan_id)

    # The page is still open, but nobody knows its link. The job ends it.
    _assert_problem(response, 503, "service_unavailable")
    assert len(payment_test.stripe.list_open_sessions()) == 1


async def test_account_without_an_address_is_a_server_error(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(CHECKOUT_STORY)
    plan_id = await payment_test.add_plan()

    with pytest.raises(RuntimeError, match="has no email address"):
        await open_checkout_page(
            create_session_factory(payment_test.engine),
            payment_test.stripe,
            PayingUser(
                user_id=payment_test.user_id,
                email_address=None,
                stripe_customer_id=None,
            ),
            plan_id,
            return_url="https://app.example.test/subscription",
            clock=ManualClock(NOW),
        )

    assert payment_test.stripe.calls == []


# At most one open page.


async def test_open_page_for_the_same_price_is_used_again(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()

    first_response = await payment_test.checkout(plan_id)
    second_response = await payment_test.checkout(plan_id)

    assert second_response.status_code == 201
    assert second_response.json() == first_response.json()
    assert len(payment_test.stripe.new_sessions) == 1


@pytest.mark.parametrize(
    ("missing_time", "is_used_again"),
    [(timedelta(0), True), (timedelta(seconds=1), False)],
    ids=["enough-time", "one-second-less"],
)
async def test_page_that_ends_soon_is_replaced(
    missing_time: timedelta, is_used_again: bool, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.checkout(plan_id)
    customer_id = payment_test.stripe.customer_ids[payment_test.user_id]
    sessions = payment_test.stripe.sessions[customer_id]
    sessions[0] = replace(
        sessions[0], expires_at=NOW + MINIMUM_TIME_LEFT_TO_PAY - missing_time
    )

    response = await payment_test.checkout(plan_id)

    assert response.status_code == 201
    assert len(payment_test.stripe.new_sessions) == (1 if is_used_again else 2)
    assert len(payment_test.stripe.list_open_sessions()) == 1


async def test_open_page_for_another_plan_is_ended_first(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    first_plan_id = await payment_test.add_plan()
    second_plan_id = await payment_test.add_plan()
    await payment_test.checkout(first_plan_id)
    (first_session,) = payment_test.stripe.list_open_sessions()
    payment_test.stripe.calls.clear()

    response = await payment_test.checkout(second_plan_id)

    (open_session,) = payment_test.stripe.list_open_sessions()
    assert response.json() == {"checkout_url": open_session.payment_url}
    assert open_session.session_id != first_session.session_id
    assert payment_test.stripe.calls == [
        "list_checkout_sessions",
        "end_checkout_session",
        "list_running_subscriptions",
        "create_checkout_session",
        "list_checkout_sessions",
        "list_running_subscriptions",
    ]
    last_session = payment_test.stripe.new_sessions[-1]
    assert last_session.previous_session_id == first_session.session_id


@pytest.mark.parametrize("has_open_page", [True, False])
@pytest.mark.parametrize(
    "status", ["active", "past_due", "unpaid", "incomplete", "new_state"]
)
async def test_subscription_that_only_stripe_knows_blocks_the_page(
    status: str, has_open_page: bool, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    if has_open_page:
        await payment_test.checkout(plan_id)
    payment_test.stripe.running_subscriptions[SAVED_CUSTOMER_ID] = [
        RunningSubscription(subscription_id="sub_1", status=status)
    ]

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, 409, "subscription_already_active")
    assert payment_test.stripe.list_open_sessions() == []


@pytest.mark.parametrize("status", ["active", "incomplete"])
async def test_payment_while_another_request_creates_its_page_counts(
    status: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    is_first_create = True

    async def let_the_other_request_pay(name: str) -> None:
        # This request has seen no page and no subscription. Before its own create
        # call, another request opens a page, the user pays there, and a new minute
        # begins. So this request gets a key and a page of its own.
        nonlocal is_first_create
        if name != "create_checkout_session" or not is_first_create:
            return
        is_first_create = False
        await payment_test.checkout(plan_id)
        (paid_session,) = payment_test.stripe.list_open_sessions()
        payment_test.stripe.set_session_status(
            paid_session.session_id, CheckoutSessionStatus.COMPLETE
        )
        payment_test.stripe.running_subscriptions[SAVED_CUSTOMER_ID] = [
            RunningSubscription(subscription_id="sub_1", status=status)
        ]
        payment_test.stripe.key_minute += 1

    payment_test.stripe.during_call = let_the_other_request_pay

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, 409, "subscription_already_active")
    assert len(payment_test.stripe.new_sessions) == 2
    assert payment_test.stripe.list_open_sessions() == []


@pytest.mark.parametrize("seed", range(5))
async def test_payments_between_many_clicks_never_leave_a_second_page(
    seed: int, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_ids = [await payment_test.add_plan(), await payment_test.add_plan()]
    await payment_test.save_customer()
    random_numbers = random.Random(seed)  # noqa: S311  (only the order of a test)
    given_links: set[str] = set()

    async def wait_and_let_time_pass(_name: str) -> None:
        await asyncio.sleep(random_numbers.random() / 100)
        payment_test.stripe.key_minute += random_numbers.randrange(2)

    async def click_and_maybe_pay() -> None:
        response = await payment_test.checkout(random_numbers.choice(plan_ids))
        assert response.status_code in {201, 409, 503}
        if response.status_code != 201:
            return
        given_links.add(response.json().get("checkout_url"))
        for session in payment_test.stripe.list_open_sessions():
            if session.payment_url in given_links:
                payment_test.stripe.set_session_status(
                    session.session_id, CheckoutSessionStatus.COMPLETE
                )
                payment_test.stripe.running_subscriptions.setdefault(
                    SAVED_CUSTOMER_ID, []
                ).append(
                    RunningSubscription(
                        subscription_id=f"sub_{session.session_id}", status="active"
                    )
                )

    payment_test.stripe.during_call = wait_and_let_time_pass

    async with asyncio.timeout(30):
        await asyncio.gather(*(click_and_maybe_pay() for _ in range(8)))

    subscriptions = payment_test.stripe.running_subscriptions.get(SAVED_CUSTOMER_ID, [])
    assert len(subscriptions) <= 1


async def test_payment_just_before_the_end_of_a_page_counts(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    first_plan_id = await payment_test.add_plan()
    second_plan_id = await payment_test.add_plan()
    await payment_test.checkout(first_plan_id)
    (first_session,) = payment_test.stripe.list_open_sessions()

    async def pay(name: str) -> None:
        if name == "end_checkout_session":
            payment_test.stripe.set_session_status(
                first_session.session_id, CheckoutSessionStatus.COMPLETE
            )

    payment_test.stripe.during_call = pay

    response = await payment_test.checkout(second_plan_id)

    _assert_problem(response, 409, "subscription_already_active")
    assert len(payment_test.stripe.new_sessions) == 1


async def test_page_that_ended_by_itself_is_no_problem(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    first_plan_id = await payment_test.add_plan()
    second_plan_id = await payment_test.add_plan()
    await payment_test.checkout(first_plan_id)
    (first_session,) = payment_test.stripe.list_open_sessions()

    async def let_it_end(name: str) -> None:
        if name == "end_checkout_session":
            payment_test.stripe.set_session_status(
                first_session.session_id, CheckoutSessionStatus.EXPIRED
            )

    payment_test.stripe.during_call = let_it_end

    response = await payment_test.checkout(second_plan_id)

    assert response.status_code == 201
    assert len(payment_test.stripe.list_open_sessions()) == 1


async def test_page_that_cannot_be_ended_stops_the_request(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    first_plan_id = await payment_test.add_plan()
    second_plan_id = await payment_test.add_plan()
    await payment_test.checkout(first_plan_id)
    payment_test.stripe.problems["end_checkout_session"] = [
        PaymentRequestRefusedError("Invented.")
    ]

    response = await payment_test.checkout(second_plan_id)

    _assert_problem(response, 503, "service_unavailable")
    assert len(payment_test.stripe.new_sessions) == 1


async def test_two_clicks_at_once_get_the_same_page(payment_test: PaymentTest) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    both_are_here = asyncio.Barrier(2)

    async def wait_for_the_other(name: str) -> None:
        # Both have seen no customer and no session before one of them creates it.
        if name in {"create_customer", "create_checkout_session"}:
            await both_are_here.wait()

    payment_test.stripe.during_call = wait_for_the_other

    async with asyncio.timeout(20):
        responses = await asyncio.gather(
            payment_test.checkout(plan_id), payment_test.checkout(plan_id)
        )

    assert [response.status_code for response in responses] == [201, 201]
    assert responses[0].json() == responses[1].json()
    assert len(payment_test.stripe.customer_email_addresses) == 1
    assert len(payment_test.stripe.new_sessions) == 1


async def test_two_clicks_for_two_plans_leave_one_open_page(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_ids = [await payment_test.add_plan(), await payment_test.add_plan()]
    await payment_test.save_customer()
    both_are_here = asyncio.Barrier(2)
    waits = 0

    async def wait_for_the_other(name: str) -> None:
        nonlocal waits
        if name == "create_checkout_session" and waits < 2:
            waits += 1
            await both_are_here.wait()

    payment_test.stripe.during_call = wait_for_the_other

    async with asyncio.timeout(20):
        responses = await asyncio.gather(
            *(payment_test.checkout(plan_id) for plan_id in plan_ids)
        )

    assert [response.status_code for response in responses] == [201, 201]
    (open_session,) = payment_test.stripe.list_open_sessions()
    assert _get_payment_url(open_session) in {
        response.json().get("checkout_url") for response in responses
    }


async def test_repeated_answer_of_an_ended_page_is_not_given(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    other_plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    is_first_create = True

    async def let_others_come_first(name: str) -> None:
        # This request has seen no session. Before its own create call, one
        # request opens the same page, and the next one ends it again.
        nonlocal is_first_create
        if name == "create_checkout_session" and is_first_create:
            is_first_create = False
            await payment_test.checkout(plan_id)
            await payment_test.checkout(other_plan_id)

    payment_test.stripe.during_call = let_others_come_first

    response = await payment_test.checkout(plan_id)

    assert response.status_code == 201
    (open_session,) = payment_test.stripe.list_open_sessions()
    assert response.json() == {"checkout_url": open_session.payment_url}


@pytest.mark.parametrize("seed", range(5))
async def test_many_clicks_never_leave_two_open_pages(
    seed: int, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_ids = [await payment_test.add_plan(), await payment_test.add_plan()]
    random_numbers = random.Random(seed)  # noqa: S311  (only the order of a test)
    open_counts: list[int] = []

    async def wait_and_count(_name: str) -> None:
        open_counts.append(len(payment_test.stripe.list_open_sessions()))
        await asyncio.sleep(random_numbers.random() / 100)
        open_counts.append(len(payment_test.stripe.list_open_sessions()))

    payment_test.stripe.during_call = wait_and_count

    async with asyncio.timeout(30):
        responses = await asyncio.gather(
            *(payment_test.checkout(random_numbers.choice(plan_ids)) for _ in range(8))
        )

    assert {response.status_code for response in responses} <= {201, 503}
    assert 201 in {response.status_code for response in responses}
    assert max(open_counts) == 1
    assert len(payment_test.stripe.list_open_sessions()) == 1


async def test_two_clicks_in_two_minutes_leave_one_open_page(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    both_are_here = asyncio.Barrier(2)

    async def wait_and_let_a_minute_pass(name: str) -> None:
        # Both have seen nothing, and each one creates with a key of its own.
        if name in {"create_customer", "create_checkout_session"}:
            await both_are_here.wait()
            payment_test.stripe.key_minute += 1

    payment_test.stripe.during_call = wait_and_let_a_minute_pass

    async with asyncio.timeout(20):
        responses = await asyncio.gather(
            payment_test.checkout(plan_id), payment_test.checkout(plan_id)
        )

    assert len(payment_test.stripe.new_sessions) == 2
    open_sessions = payment_test.stripe.list_open_sessions()
    assert len(open_sessions) == 1
    open_session = open_sessions[0]
    assert [response.json().get("checkout_url") for response in responses] == (
        [open_session.payment_url] * 2
    )
    # Two customers, but only the saved one gets a page.
    assert len(payment_test.stripe.customer_email_addresses) == 2
    saved_customer_id = (await payment_test.read_user()).stripe_customer_id
    assert {session.customer_id for session in payment_test.stripe.new_sessions} == {
        saved_customer_id
    }


@pytest.mark.parametrize("seed", range(5))
async def test_clicks_over_many_minutes_end_with_at_most_one_open_page(
    seed: int, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_ids = [await payment_test.add_plan(), await payment_test.add_plan()]
    random_numbers = random.Random(seed)  # noqa: S311  (only the order of a test)

    async def wait_and_let_time_pass(_name: str) -> None:
        await asyncio.sleep(random_numbers.random() / 100)
        payment_test.stripe.key_minute += random_numbers.randrange(2)

    payment_test.stripe.during_call = wait_and_let_time_pass

    async with asyncio.timeout(30):
        responses = await asyncio.gather(
            *(payment_test.checkout(random_numbers.choice(plan_ids)) for _ in range(8))
        )

    assert {response.status_code for response in responses} <= {201, 503}
    assert len(payment_test.stripe.list_open_sessions()) <= 1


async def test_oldest_open_page_stays(payment_test: PaymentTest) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    await payment_test.save_customer()
    await payment_test.checkout(plan_id)
    (first_session,) = payment_test.stripe.list_open_sessions()
    older_session = replace(
        first_session,
        session_id="cs_test_z",
        created_at=first_session.created_at - timedelta(seconds=1),
        payment_url="https://checkout.stripe.com/c/pay/cs_test_z",
    )
    payment_test.stripe.sessions[SAVED_CUSTOMER_ID].append(older_session)

    response = await payment_test.checkout(plan_id)

    assert response.json() == {"checkout_url": older_session.payment_url}
    assert payment_test.stripe.list_open_sessions() == [older_session]


@pytest.mark.parametrize("call_name", ["create_customer", "create_checkout_session"])
@pytest.mark.parametrize("was_created", [True, False], ids=["created", "nothing"])
async def test_broken_answer_blocks_the_page_at_most_one_minute(
    was_created: bool, call_name: str, payment_test: PaymentTest
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    payment_test.stripe.broken_answers[call_name] = was_created

    broken_response = await payment_test.checkout(plan_id)
    same_minute_response = await payment_test.checkout(plan_id)
    payment_test.stripe.key_minute += 1
    next_minute_response = await payment_test.checkout(plan_id)

    _assert_problem(broken_response, 503, "service_unavailable")
    # What was created after all is found at once. The same key would only repeat
    # the broken answer.
    assert same_minute_response.status_code == (201 if was_created else 503)
    assert next_minute_response.status_code == 201
    assert len(payment_test.stripe.customer_email_addresses) == 1
    assert len(payment_test.stripe.new_sessions) == 1


async def test_checkout_gives_up_when_others_always_come_first(
    payment_test: PaymentTest,
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    payment_test.stripe.problems["create_checkout_session"] = [
        PaymentRequestConflictError("Invented.")
        for _ in range(MAXIMUM_SESSION_ATTEMPTS)
    ]

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, 503, "service_unavailable")
    assert payment_test.stripe.calls.count("create_checkout_session") == (
        MAXIMUM_SESSION_ATTEMPTS
    )


# Calls and problems.


async def test_no_transaction_is_open_during_a_call(payment_test: PaymentTest) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    open_transactions: dict[str, int] = {}

    async def look(name: str) -> None:
        statement = (
            select(func.count())
            .select_from(table("pg_stat_activity"))
            .where(
                literal_column("datname") == func.current_database(),
                literal_column("state").like("idle in transaction%"),
            )
        )
        async with create_session_factory(payment_test.engine)() as session:
            open_transactions[name] = (await session.execute(statement)).scalar_one()

    payment_test.stripe.during_call = look

    await payment_test.checkout(plan_id)
    await payment_test.open_portal()

    assert open_transactions == {
        "find_customer": 0,
        "create_customer": 0,
        "list_checkout_sessions": 0,
        "list_running_subscriptions": 0,
        "create_checkout_session": 0,
        "create_portal_session": 0,
    }


@pytest.mark.parametrize(
    ("error", "level"),
    [
        (PaymentProviderUnavailableError("Invented."), logging.WARNING),
        (PaymentRequestConflictError("Invented."), logging.WARNING),
        (PaymentRequestRefusedError("Invented."), logging.ERROR),
        (PaymentAccountRefusedError("Invented."), logging.ERROR),
        (PaymentObjectNotFoundError("Invented."), logging.ERROR),
    ],
    ids=["temporary", "conflict", "refused", "account", "not-found"],
)
@pytest.mark.parametrize(
    ("path", "call_name"),
    [(CHECKOUT_PATH, "find_customer"), (PORTAL_PATH, "create_portal_session")],
    ids=["checkout", "portal"],
)
async def test_problem_of_stripe_gives_503_and_one_log_line(
    path: str,
    call_name: str,
    error: PaymentProviderError,
    level: int,
    payment_test: PaymentTest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOG_STORY)
    plan_id = await payment_test.add_plan()
    if path == PORTAL_PATH:
        await payment_test.save_customer()
    error.error_code = "invented_code"
    error.provider_request_id = "req_1"
    payment_test.stripe.problems[call_name] = [error]

    with caplog.at_level(logging.WARNING, logger="app"):
        response = await payment_test.client.post(
            path, json={"plan_id": str(plan_id)}, headers=payment_test.header
        )

    _assert_problem(response, 503, "service_unavailable")
    (record,) = caplog.records
    assert record.levelno == level
    assert vars(record).get("error_code") == "invented_code"
    assert vars(record).get("provider_request_id") == "req_1"


async def test_slow_stripe_gives_503(
    payment_test: PaymentTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(ONE_PAYMENT_STORY)
    plan_id = await payment_test.add_plan()
    monkeypatch.setattr(payment_page_service, "PAYMENT_PAGE_TIME_LIMIT_SECONDS", 0.05)

    async def wait_long(_name: str) -> None:
        await asyncio.sleep(10)

    payment_test.stripe.during_call = wait_long

    response = await payment_test.checkout(plan_id)

    _assert_problem(response, 503, "service_unavailable")


async def test_log_has_no_address_no_number_and_no_link(
    payment_test: PaymentTest, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(LOG_STORY)
    plan_id = await payment_test.add_plan()

    with caplog.at_level(logging.DEBUG, logger="app"):
        checkout_response = await payment_test.checkout(plan_id)
        portal_response = await payment_test.open_portal()
        payment_test.stripe.problems["create_portal_session"] = [
            PaymentRequestRefusedError("Invented.")
        ]
        await payment_test.open_portal()

    customer_id = payment_test.stripe.customer_ids[payment_test.user_id]
    private_values = [
        await payment_test.read_email(),
        customer_id,
        checkout_response.json()["checkout_url"],
        portal_response.json()["portal_url"],
    ]
    shown_texts = [
        str(value) for record in caplog.records for value in vars(record).values()
    ]
    assert shown_texts
    for private_value in private_values:
        assert not any(private_value in text for text in shown_texts)


# The portal.


async def test_portal_opens_for_the_own_customer(payment_test: PaymentTest) -> None:
    allure.dynamic.story(PORTAL_STORY)
    await payment_test.save_customer()

    first_response = await payment_test.open_portal()
    second_response = await payment_test.open_portal()

    assert (first_response.status_code, second_response.status_code) == (201, 201)
    first_request, second_request = payment_test.stripe.portal_requests
    assert first_request[0] == SAVED_CUSTOMER_ID
    assert first_request[1].endswith("/subscription")
    # Each click has its own link, because a link lives only for a short time.
    assert first_request[2] != second_request[2]
    assert first_response.json() == {
        "portal_url": f"https://billing.stripe.com/p/session/{first_request[2].hex}"
    }


async def test_portal_returns_409_without_a_customer(payment_test: PaymentTest) -> None:
    allure.dynamic.story(PORTAL_STORY)
    other_user_id, _ = await payment_test.add_user()
    payment_test.stripe.customer_ids[other_user_id] = "cus_other"

    response = await payment_test.open_portal()

    _assert_problem(response, 409, "no_billing_account")
    assert payment_test.stripe.calls == []


def test_app_without_the_subscription_page_is_a_server_error() -> None:
    allure.dynamic.story(PORTAL_STORY)
    request = Request({"type": "http", "app": FastAPI()})

    with pytest.raises(RuntimeError, match="address of the subscription page"):
        get_subscription_page_url(request)
