"""Integration tests: our rows follow Stripe (T-308, T-309, ARCHITECTURE §7.6)."""

import asyncio
import logging
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.features.billing import payment_state_repository as repository
from app.features.billing import payment_state_service
from app.features.billing import service as billing_service
from app.features.billing.constants import ACCESS_AFTER_FAILED_PAYMENT
from app.features.billing.payment_state_service import (
    MAXIMUM_READ_ATTEMPTS,
    PaymentStateBusyError,
)
from app.features.users import payment_account_service
from app.features.users.constants import AccountStatus
from app.integrations.payment.base import PaymentProviderUnavailableError
from tests.support.database_rows import add_subscription_of_user
from tests.support.payment_state import PaymentState, build_payment_state

pytestmark = [allure.feature("billing"), allure.story("ARCHITECTURE §7.6")]

ONE_SECOND = timedelta(seconds=1)


@pytest.fixture
def state(test_database_session: AsyncSession) -> PaymentState:
    """Give the parts of a test on the emptied TestDB."""
    return build_payment_state(
        async_sessionmaker(test_database_session.bind, expire_on_commit=False)
    )


def _read_lines(
    caplog: pytest.LogCaptureFixture, level: int
) -> list[tuple[str, object]]:
    return [
        (record.getMessage(), vars(record).get("provider_ids"))
        for record in caplog.records
        if record.levelno == level
    ]


# The start of a subscription.


async def test_first_active_state_starts_it_and_ends_the_trial(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    async with state.session_factory.begin() as session:
        await add_subscription_of_user(session, customer.user_id)
    subscription = state.set_subscription(customer)

    await state.process_event()

    rows = await state.read_subscriptions()
    assert set(rows) == {None, "sub_1"}
    assert rows[None].subscription_status == "expired"
    row = rows["sub_1"]
    assert (row.user_id, row.is_trial, row.subscription_status) == (
        customer.user_id,
        False,
        "active",
    )
    assert (row.plan_id, row.plan_price_id) == (
        customer.plan_id,
        customer.plan_price_id,
    )
    assert (row.current_period_start, row.current_period_end) == (
        subscription.period_start,
        subscription.period_end,
    )
    assert (row.payment_method_type, row.canceled_at, row.past_due_since) == (
        "visa",
        None,
        None,
    )
    assert await state.has_access(customer.user_id)
    assert await state.read_event_ids() == {"evt_1"}


@pytest.mark.parametrize("status", ["incomplete", "incomplete_expired"])
async def test_unfinished_first_payment_changes_nothing(
    state: PaymentState, caplog: pytest.LogCaptureFixture, status: str
) -> None:
    customer = await state.add_customer()
    async with state.session_factory.begin() as session:
        await add_subscription_of_user(session, customer.user_id)
    state.set_subscription(customer, status)
    state.set_invoice(customer, "open")

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event()

    rows = await state.read_subscriptions()
    assert set(rows) == {None}
    assert rows[None].subscription_status == "trialing"
    assert await state.read_invoices() == {}
    assert await state.read_event_ids() == {"evt_1"}
    assert caplog.records == []


@pytest.mark.parametrize("status", ["past_due", "unpaid", "paused", "canceled"])
async def test_subscription_never_starts_in_another_state(
    state: PaymentState, caplog: pytest.LogCaptureFixture, status: str
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer, status)
    state.set_invoice(customer)

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event()

    # The user has paid, so a person must look at it.
    assert await state.read_subscriptions() == {}
    assert _read_lines(caplog, logging.ERROR) == [
        ("A paid subscription ended before we saved it", ["sub_1"])
    ]


@pytest.mark.parametrize("status", ["past_due", "canceled"])
async def test_subscription_that_was_never_paid_is_no_problem(
    state: PaymentState, caplog: pytest.LogCaptureFixture, status: str
) -> None:
    # A first direct debit failed before we saw the subscription.
    customer = await state.add_customer()
    state.set_subscription(customer, status)
    state.set_invoice(customer, status="open", paid_at=None)

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event()

    assert await state.read_subscriptions() == {}
    assert _read_lines(caplog, logging.ERROR) == []


async def test_event_without_a_customer_changes_nothing(state: PaymentState) -> None:
    await state.process_event(None)

    assert state.stripe.calls == []
    assert await state.read_event_ids() == set()


# The states of Stripe and the access.


@pytest.mark.parametrize(
    ("provider_status", "our_status", "has_access"),
    [
        ("active", "active", True),
        ("past_due", "past_due", True),
        ("unpaid", "past_due", True),
        ("paused", "past_due", True),
        ("canceled", "canceled", False),
    ],
)
async def test_each_state_of_stripe_has_one_of_ours(
    state: PaymentState, provider_status: str, our_status: str, *, has_access: bool
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()

    state.set_subscription(customer, provider_status)
    await state.process_event(event_id="evt_2")

    row = (await state.read_subscriptions())["sub_1"]
    assert row.subscription_status == our_status
    assert (row.canceled_at is not None) is (our_status == "canceled")
    assert await state.has_access(customer.user_id) is has_access


@pytest.mark.parametrize("status", ["trialing", "a_new_state", "incomplete"])
async def test_unexpected_state_keeps_the_row_and_is_reported(
    state: PaymentState, caplog: pytest.LogCaptureFixture, status: str
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    await state.process_event()

    state.set_subscription(customer, status)
    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event(event_id="evt_2")

    assert (await state.read_subscriptions())["sub_1"].subscription_status == "active"
    assert _read_lines(caplog, logging.ERROR) == [
        ("A subscription at Stripe does not fit our data", ["sub_1"])
    ]


async def test_cancellation_keeps_the_access_until_the_period_ends(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    asked_at = state.clock.now()
    subscription = state.set_subscription(customer, canceled_at=asked_at)
    await state.process_event()

    row = (await state.read_subscriptions())["sub_1"]
    assert (row.subscription_status, row.canceled_at) == ("active", asked_at)
    assert row.current_period_end == subscription.period_end
    assert await state.has_access(customer.user_id)

    # The user can also take it back.
    state.set_subscription(customer)
    await state.process_event(event_id="evt_2")
    assert (await state.read_subscriptions())["sub_1"].canceled_at is None


# A failed payment.


async def test_access_ends_exactly_seven_days_after_a_failed_payment(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()
    state.clock.move_forward(timedelta(days=30))
    failed_at = state.clock.now()
    state.set_subscription(customer, "past_due")
    state.set_invoice(customer, "open", "in_2")
    await state.process_event(event_id="evt_2")

    assert (await state.read_subscriptions())["sub_1"].past_due_since == failed_at
    state.clock.move_forward(timedelta(days=7) - ONE_SECOND)
    assert await state.has_access(customer.user_id)
    state.clock.move_forward(ONE_SECOND)
    assert not await state.has_access(customer.user_id)


async def test_second_failed_try_does_not_start_the_days_again(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()
    state.clock.move_forward(timedelta(days=30))
    failed_at = state.clock.now()
    state.set_subscription(customer, "past_due")
    await state.process_event(event_id="evt_2")

    # Later Stripe gives up, which is another state of Stripe.
    for day, status in enumerate(["past_due", "unpaid", "paused"]):
        state.clock.move_forward(timedelta(days=3))
        state.set_subscription(customer, status)
        await state.process_event(event_id=f"evt_later_{day}")

        row = (await state.read_subscriptions())["sub_1"]
        assert row.past_due_since == failed_at
    assert not await state.has_access(customer.user_id)


async def test_later_payment_opens_the_access_again_at_once(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()
    state.clock.move_forward(timedelta(days=30))
    state.set_subscription(customer, "past_due")
    await state.process_event(event_id="evt_2")
    state.clock.move_forward(timedelta(days=8))
    assert not await state.has_access(customer.user_id)

    state.set_subscription(customer)
    state.set_invoice(customer, invoice_id="in_2")
    await state.process_event(event_id="evt_3")

    assert (await state.read_subscriptions())["sub_1"].past_due_since is None
    assert await state.has_access(customer.user_id)

    # The next failed month gets its own seven days.
    state.clock.move_forward(timedelta(days=30))
    state.set_subscription(customer, "past_due")
    await state.process_event(event_id="evt_4")
    row = (await state.read_subscriptions())["sub_1"]
    assert row.past_due_since == state.clock.now()
    assert await state.has_access(customer.user_id)


async def test_missed_payment_between_two_failures_starts_new_days(
    state: PaymentState,
) -> None:
    # No event of the good payment between both failures has arrived.
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()
    state.clock.move_forward(timedelta(days=30))
    state.set_subscription(customer, "past_due")
    await state.process_event(event_id="evt_2")

    state.clock.move_forward(timedelta(days=2))
    state.set_invoice(customer, invoice_id="in_2")
    state.clock.move_forward(timedelta(days=28))
    await state.process_event(event_id="evt_3")

    row = (await state.read_subscriptions())["sub_1"]
    assert row.past_due_since == state.clock.now()


@pytest.mark.parametrize("status", ["past_due", "unpaid", "paused"])
async def test_failed_first_direct_debit_ends_the_access_at_once(
    state: PaymentState, status: str
) -> None:
    # The bank needs days, and Stripe says `active` from the start.
    customer = await state.add_customer()
    state.set_subscription(customer, payment_method_type="sepa_debit")
    state.set_invoice(customer, "open")
    await state.process_event()
    assert await state.has_access(customer.user_id)

    state.set_subscription(customer, status, payment_method_type="sepa_debit")
    await state.process_event(event_id="evt_2")

    row = (await state.read_subscriptions())["sub_1"]
    assert (row.subscription_status, row.past_due_since) == ("past_due", None)
    assert not await state.has_access(customer.user_id)

    # The paid invoice of another subscription does not help.
    state.set_invoice(customer, "paid", "in_other", "sub_other")
    await state.process_event(event_id="evt_3")
    assert not await state.has_access(customer.user_id)


async def test_active_subscription_wins_over_a_failed_one(state: PaymentState) -> None:
    customer = await state.add_customer()
    now = state.clock.now()
    state.set_subscription(customer, period_end=now + timedelta(days=90))
    state.set_invoice(customer)
    await state.process_event()
    state.set_subscription(customer, "past_due", period_end=now + timedelta(days=90))
    state.set_subscription(customer, "active", "sub_2")
    await state.process_event(event_id="evt_2")

    async with state.session_factory() as session:
        current = await billing_service.get_current_subscription(
            session, customer.user_id, state.clock.now()
        )

    assert current is not None
    assert current.subscription_status == "active"


# The type of the payment method.


@pytest.mark.parametrize(
    ("provider_type", "our_type"),
    [
        ("visa", "visa"),
        ("mastercard", "mastercard"),
        ("paypal", "paypal"),
        ("sepa_debit", "sepa_debit"),
        ("amex", "other"),
        ("klarna", "other"),
    ],
)
async def test_only_known_payment_methods_have_their_own_type(
    state: PaymentState, provider_type: str, our_type: str
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer, payment_method_type=provider_type)

    await state.process_event()

    row = (await state.read_subscriptions())["sub_1"]
    assert row.payment_method_type == our_type


async def test_lost_payment_method_keeps_the_last_type(state: PaymentState) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer, payment_method_type="paypal")
    await state.process_event()

    state.set_subscription(customer, "canceled", payment_method_type=None)
    await state.process_event(event_id="evt_2")

    row = (await state.read_subscriptions())["sub_1"]
    assert row.payment_method_type == "paypal"


# Every event once, in any order, and no older answer.


async def test_event_that_comes_twice_makes_no_second_call(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    await state.process_event()
    calls = list(state.stripe.calls)

    await state.process_event()

    assert state.stripe.calls == calls
    assert await state.read_event_ids() == {"evt_1"}


async def test_event_saved_during_the_call_is_not_done_again(
    state: PaymentState,
) -> None:
    # Another worker started before the customer number was saved, so it found no
    # account. It saves only the event, and the save time of the account stays.
    customer = await state.add_customer()
    state.set_subscription(customer)

    async def save_the_event(call_name: str) -> None:
        if call_name == "list_invoices":
            async with state.session_factory.begin() as session:
                assert await repository.add_processed_event(
                    session,
                    event_id="evt_1",
                    event_type="customer.subscription.updated",
                    processed_at=state.clock.now(),
                )

    state.stripe.during_call = save_the_event

    await state.process_event()

    # The hourly repair saves the subscription.
    assert await state.read_subscriptions() == {}
    assert await state.read_event_ids() == {"evt_1"}


@pytest.mark.parametrize("event_ids", [("evt_1", "evt_1"), ("evt_1", "evt_2")])
async def test_two_workers_at_once_save_one_row(
    state: PaymentState, event_ids: tuple[str, str]
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    both_have_asked = asyncio.Barrier(2)
    waiting = 2

    async def wait_for_the_other(call_name: str) -> None:
        nonlocal waiting
        if call_name == "list_invoices" and waiting > 0:
            waiting -= 1
            await both_have_asked.wait()

    state.stripe.during_call = wait_for_the_other

    async with asyncio.timeout(30):
        await asyncio.gather(
            *(state.process_event(event_id=event_id) for event_id in event_ids)
        )

    assert set(await state.read_subscriptions()) == {"sub_1"}
    assert set(await state.read_invoices()) == {"in_1"}
    assert await state.read_event_ids() == set(event_ids)


async def test_older_answer_never_overwrites_a_newer_one(state: PaymentState) -> None:
    # The first worker gets its answer, then it is slow. In this time the payment
    # ends, and a second worker saves it.
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()
    is_first_worker_waiting = asyncio.Event()
    may_first_worker_go_on = asyncio.Event()

    async def hold_the_first_worker(call_name: str) -> None:
        if call_name == "list_invoices" and not is_first_worker_waiting.is_set():
            is_first_worker_waiting.set()
            await may_first_worker_go_on.wait()

    state.stripe.during_call = hold_the_first_worker
    async with asyncio.timeout(30):
        first_worker = asyncio.create_task(state.process_event(event_id="evt_old"))
        await is_first_worker_waiting.wait()
        state.set_subscription(customer, "canceled")
        await state.process_event(event_id="evt_new")
        may_first_worker_go_on.set()
        await first_worker

    row = (await state.read_subscriptions())["sub_1"]
    assert row.subscription_status == "canceled"
    assert await state.read_event_ids() == {"evt_1", "evt_old", "evt_new"}


async def test_check_that_finds_nothing_new_also_stops_an_older_answer(
    state: PaymentState,
) -> None:
    # The second worker saves the same values as before. Without a new save time the
    # first one would not see that its answer is the older one.
    customer = await state.add_customer()
    await state.process_event()
    saved_at = (await state.read_user(customer.user_id)).payment_state_saved_at
    assert saved_at is not None

    await state.repair_user(customer.user_id)

    newer = (await state.read_user(customer.user_id)).payment_state_saved_at
    assert newer is not None
    assert newer > saved_at


async def test_worker_gives_up_when_others_are_always_faster(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)

    async def save_something(call_name: str) -> None:
        if call_name == "list_invoices":
            async with state.session_factory.begin() as session:
                await payment_account_service.mark_as_checked(session, customer.user_id)

    state.stripe.during_call = save_something

    with pytest.raises(PaymentStateBusyError):
        await state.process_event()

    # The event is not done, so a later try does the work.
    assert state.stripe.calls.count("list_subscriptions") == MAXIMUM_READ_ATTEMPTS
    assert await state.read_event_ids() == set()
    assert await state.read_subscriptions() == {}


async def test_event_is_only_done_together_with_its_change(
    state: PaymentState, monkeypatch: pytest.MonkeyPatch
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)

    async def fail(*_arguments: object, **_values: object) -> None:
        raise ConnectionError("the last step fails")

    with monkeypatch.context() as patch:
        patch.setattr(payment_account_service, "finish_saving", fail)
        with pytest.raises(ConnectionError):
            await state.process_event()
    assert await state.read_event_ids() == set()
    assert await state.read_subscriptions() == {}

    await state.process_event()
    assert await state.read_event_ids() == {"evt_1"}
    assert set(await state.read_subscriptions()) == {"sub_1"}


@pytest.mark.parametrize("call_name", ["list_subscriptions", "list_invoices"])
async def test_event_stays_open_when_stripe_cannot_answer(
    state: PaymentState, call_name: str
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.stripe.problems[call_name] = [PaymentProviderUnavailableError("down")]

    with pytest.raises(PaymentProviderUnavailableError):
        await state.process_event()

    assert await state.read_event_ids() == set()
    assert await state.read_subscriptions() == {}


async def test_no_transaction_is_open_during_a_call(state: PaymentState) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    open_counts: list[int] = []

    async def count_open_transactions(_call_name: str) -> None:
        async with state.session_factory() as session:
            result = await session.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND pid <> pg_backend_pid() "
                    "AND state LIKE 'idle in transaction%'"
                )
            )
            open_counts.append(result.scalar_one())

    state.stripe.during_call = count_open_transactions

    await state.process_event()

    assert open_counts == [0, 0]


# Who owns a subscription.


@pytest.mark.parametrize(
    "changes",
    [
        {"user_id": None},
        {"user_id": uuid4()},
        {"plan_price_id": None},
        {"plan_price_id": uuid4()},
        {"provider_price_id": None},
        {"provider_price_id": "price_of_somebody_else"},
        {"period_start": None},
        {"period_end": None},
    ],
)
async def test_subscription_that_does_not_fit_gives_no_access(
    state: PaymentState,
    caplog: pytest.LogCaptureFixture,
    changes: dict[str, Any],
) -> None:
    customer = await state.add_customer()
    async with state.session_factory.begin() as session:
        await add_subscription_of_user(session, customer.user_id)
    state.set_subscription(customer, **changes)
    state.set_invoice(customer)

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event()

    rows = await state.read_subscriptions()
    assert set(rows) == {None}
    assert rows[None].subscription_status == "trialing"
    assert await state.read_invoices() == {}
    assert _read_lines(caplog, logging.ERROR) == [
        ("A subscription at Stripe does not fit our data", ["sub_1"])
    ]
    assert await state.read_event_ids() == {"evt_1"}


async def test_period_that_ends_at_its_start_does_not_fit(state: PaymentState) -> None:
    customer = await state.add_customer()
    moment = state.clock.now()
    state.set_subscription(customer, period_start=moment, period_end=moment)

    await state.process_event()

    assert await state.read_subscriptions() == {}


async def test_subscription_of_another_user_helps_nobody(state: PaymentState) -> None:
    customer = await state.add_customer()
    other = await state.add_customer("cus_invented2")
    # The number belongs to one user and the metadata to the other one.
    state.set_subscription(customer, user_id=other.user_id)

    await state.process_event()

    assert await state.read_subscriptions() == {}
    assert not await state.has_access(customer.user_id)
    assert not await state.has_access(other.user_id)


async def test_event_of_an_unknown_customer_is_reported_once(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    await state.add_customer()

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event("cus_unknown")
        await state.process_event("cus_unknown")

    assert state.stripe.calls == []
    assert await state.read_event_ids() == {"evt_1"}
    assert _read_lines(caplog, logging.ERROR) == [
        ("An event of Stripe belongs to no account", ["evt_1", "cus_unknown"])
    ]


async def test_two_unknown_events_at_once_give_one_line(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="app"):
        await asyncio.gather(*(state.process_event("cus_unknown") for _ in range(4)))

    assert len(_read_lines(caplog, logging.ERROR)) == 1


async def test_two_running_subscriptions_are_both_saved_and_reported_once(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    await state.process_event()
    state.set_subscription(customer, subscription_id="sub_2")

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event(event_id="evt_2")
        await state.process_event(event_id="evt_3")
        await state.repair_user(customer.user_id)

    rows = await state.read_subscriptions()
    assert {row.subscription_status for row in rows.values()} == {"active"}
    assert set(rows) == {"sub_1", "sub_2"}
    assert _read_lines(caplog, logging.ERROR) == [
        ("A user has two running paid subscriptions", ["sub_1", "sub_2"])
    ]


async def test_new_subscription_after_an_ended_one_is_normal(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    await state.process_event()
    state.set_subscription(customer, "canceled")
    state.set_subscription(customer, subscription_id="sub_2")

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event(event_id="evt_2")

    assert caplog.records == []
    assert await state.has_access(customer.user_id)


# Invoices.


@pytest.mark.parametrize("status", ["draft", "open", "paid", "void", "uncollectible"])
async def test_each_invoice_is_saved_as_stripe_has_it(
    state: PaymentState, status: str
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    is_draft = status == "draft"
    changes: dict[str, Any] = (
        {"number": None, "issued_at": None, "page_url": None, "pdf_url": None}
        if is_draft
        else {}
    )
    invoice = state.set_invoice(customer, status, **changes)

    await state.process_event()

    row = (await state.read_invoices())["in_1"]
    subscription = (await state.read_subscriptions())["sub_1"]
    assert (row.user_id, row.subscription_id) == (customer.user_id, subscription.id)
    assert (row.invoice_status, row.invoice_number) == (status, invoice.number)
    assert (row.amount_cents, row.currency) == (999, "EUR")
    assert (row.hosted_invoice_url, row.invoice_pdf_url) == (
        invoice.page_url,
        invoice.pdf_url,
    )
    assert (row.issued_at, row.paid_at) == (invoice.issued_at, invoice.paid_at)


async def test_paid_invoice_can_be_open_again(state: PaymentState) -> None:
    # The bank takes the money of a direct debit back.
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()

    state.set_invoice(customer, "open")
    await state.process_event(event_id="evt_2")

    row = (await state.read_invoices())["in_1"]
    assert (row.invoice_status, row.paid_at) == ("open", None)


async def test_paid_invoice_without_a_time_uses_its_issue_time(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    invoice = state.set_invoice(customer, paid_at=None)

    await state.process_event()

    assert (await state.read_invoices())["in_1"].paid_at == invoice.issued_at


async def test_invoice_that_stripe_does_not_show_any_more_stays(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)
    await state.process_event()

    state.stripe.invoices.clear()
    await state.process_event(event_id="evt_2")

    assert (await state.read_invoices())["in_1"].invoice_status == "paid"


async def test_total_below_zero_gives_one_warning_and_no_row(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer, total_cents=-1)
    state.set_invoice(customer, invoice_id="in_zero", total_cents=0)
    # A draft is not final, so it is no reason for a line.
    state.set_invoice(
        customer, "draft", "in_draft", total_cents=-5, number=None, issued_at=None
    )

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event()
        await state.process_event(event_id="evt_2")
        await state.repair_user(customer.user_id)

    assert set(await state.read_invoices()) == {"in_zero"}
    assert _read_lines(caplog, logging.WARNING) == [
        ("An invoice with a total below 0 is not saved", ["in_1"])
    ]


async def test_later_invoice_below_zero_gets_its_own_warning(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    await state.process_event()
    state.clock.move_forward(timedelta(minutes=1))
    state.set_invoice(customer, total_cents=-1)

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event(event_id="evt_2")

    assert len(_read_lines(caplog, logging.WARNING)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"currency": "USD"},
        {"status": "a_new_state"},
        {"number": None},
        {"issued_at": None},
    ],
)
async def test_invoice_that_does_not_fit_is_reported_and_others_are_saved(
    state: PaymentState,
    caplog: pytest.LogCaptureFixture,
    changes: dict[str, Any],
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    status = str(changes.get("status", "open"))
    other_changes = {key: value for key, value in changes.items() if key != "status"}
    state.set_invoice(customer, status, "in_bad", **other_changes)
    state.set_invoice(customer)

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event()

    assert set(await state.read_invoices()) == {"in_1"}
    assert _read_lines(caplog, logging.ERROR) == [
        ("An invoice at Stripe does not fit our data", ["in_bad"])
    ]


async def test_invoice_without_our_subscription_is_not_saved(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer, invoice_id="in_by_hand", subscription_id=None)
    state.set_invoice(customer, invoice_id="in_unknown", subscription_id="sub_9")

    with caplog.at_level(logging.WARNING, logger="app"):
        await state.process_event()

    assert await state.read_invoices() == {}
    assert caplog.records == []


# A deleted account.


async def _delete_account(
    state: PaymentState,
    user_id: UUID,
    retained_until: date,
    account_status: AccountStatus = AccountStatus.DELETED,
) -> None:
    async with state.session_factory.begin() as session:
        await session.execute(
            text(
                "UPDATE users SET account_status = :status, deleted_at = :deleted_at,"
                " identity_data_retained_until = :retained_until WHERE id = :user_id"
            ),
            {
                "status": account_status,
                "deleted_at": state.clock.now(),
                "retained_until": retained_until,
                "user_id": user_id,
            },
        )


async def test_deleted_account_gets_its_rows_and_a_later_last_day(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    early_day = state.clock.now().date() + timedelta(days=90)
    await _delete_account(state, customer.user_id, early_day)
    state.set_subscription(customer)
    invoice = state.set_invoice(customer)

    await state.process_event()

    user = await state.read_user(customer.user_id)
    assert user.account_status == AccountStatus.DELETED
    assert invoice.issued_at is not None
    assert user.identity_data_retained_until == date(invoice.issued_at.year + 8, 12, 31)
    assert set(await state.read_subscriptions()) == {"sub_1"}
    assert set(await state.read_invoices()) == {"in_1"}


async def test_last_day_of_a_deleted_account_never_gets_earlier(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    late_day = date(2099, 12, 31)
    await _delete_account(state, customer.user_id, late_day)
    state.set_subscription(customer)
    state.set_invoice(customer)

    await state.process_event()

    user = await state.read_user(customer.user_id)
    assert user.identity_data_retained_until == late_day


async def test_purged_account_keeps_its_last_day(state: PaymentState) -> None:
    customer = await state.add_customer()
    past_day = state.clock.now().date() - timedelta(days=1)
    await _delete_account(state, customer.user_id, past_day, AccountStatus.PURGED)
    state.set_subscription(customer)
    state.set_invoice(customer)

    await state.process_event()

    user = await state.read_user(customer.user_id)
    assert user.identity_data_retained_until == past_day
    assert set(await state.read_invoices()) == {"in_1"}


async def test_active_account_gets_no_last_day(state: PaymentState) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)

    await state.process_event()

    user = await state.read_user(customer.user_id)
    assert user.identity_data_retained_until is None


# The repair.


async def test_repair_makes_no_call_when_nobody_is_due(state: PaymentState) -> None:
    assert await state.repair_due_users() == (0, 0)
    customer = await state.add_customer()
    state.set_subscription(customer)
    await state.process_event()
    state.stripe.calls.clear()

    assert await state.repair_due_users() == (0, 0)
    assert state.stripe.calls == []


async def test_repair_finds_a_payment_whose_events_are_all_lost(
    state: PaymentState,
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer)
    state.set_invoice(customer)

    assert await state.repair_due_users() == (1, 0)

    assert await state.has_access(customer.user_id)
    assert set(await state.read_invoices()) == {"in_1"}
    assert await state.read_event_ids() == set()


async def test_repair_looks_at_running_subscriptions_more_often(
    state: PaymentState,
) -> None:
    running = await state.add_customer("cus_running")
    await state.add_customer("cus_without")
    state.set_subscription(running)
    assert await state.repair_due_users() == (2, 0)

    state.clock.move_forward(timedelta(minutes=51))
    assert await state.repair_due_users() == (1, 0)
    assert (await state.read_user(running.user_id)).payment_state_saved_at is not None

    state.clock.move_forward(timedelta(hours=6))
    assert await state.repair_due_users() == (2, 0)


@pytest.mark.parametrize(
    ("pause", "checked_count"), [(timedelta(hours=1), 1), (timedelta(days=3), 2)]
)
async def test_first_repair_after_a_pause_checks_everybody_who_is_due(
    state: PaymentState, pause: timedelta, checked_count: int
) -> None:
    running = await state.add_customer("cus_running")
    await state.add_customer("cus_without")
    state.set_subscription(running)
    assert await state.repair_due_users() == (2, 0)

    state.clock.move_forward(pause)

    assert await state.repair_due_users() == (checked_count, 0)


async def test_repair_that_ended_in_the_middle_goes_on_in_the_next_run(
    state: PaymentState, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(3):
        await state.add_customer(f"cus_{number}")
    asked_customers: list[str] = []
    original = state.stripe.list_subscriptions

    async def end_at_second_customer(customer_id: str) -> object:
        asked_customers.append(customer_id)
        if len(asked_customers) == 2:
            raise RuntimeError("The run ends here.")
        return await original(customer_id)

    monkeypatch.setattr(state.stripe, "list_subscriptions", end_at_second_customer)
    with pytest.raises(RuntimeError, match="The run ends here"):
        await state.repair_due_users()

    # The first one is done, and the other two are still due.
    assert await state.repair_due_users() == (2, 0)
    assert len(asked_customers) == 4
    assert asked_customers[0] not in asked_customers[2:]


async def test_repair_starts_with_the_longest_waiting_and_has_a_limit(
    state: PaymentState, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(payment_state_service, "ACCOUNTS_PER_REPAIR_RUN", 2)
    customers = [await state.add_customer(f"cus_{number}") for number in range(4)]
    # The last one was checked first, and the first one never.
    for customer in reversed(customers[1:]):
        await state.repair_user(customer.user_id)
    state.clock.move_forward(timedelta(hours=7))
    asked_customers: list[str] = []
    original = state.stripe.list_subscriptions

    async def remember(customer_id: str) -> object:
        asked_customers.append(customer_id)
        return await original(customer_id)

    monkeypatch.setattr(state.stripe, "list_subscriptions", remember)

    assert await state.repair_due_users() == (2, 0)

    assert asked_customers == ["cus_0", "cus_3"]


async def test_repair_reports_an_ended_wrong_subscription_not_again(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer, user_id=None)
    with caplog.at_level(logging.WARNING, logger="app"):
        # While it can take money, every run says it.
        await state.repair_user(customer.user_id)
        assert len(_read_lines(caplog, logging.ERROR)) == 1
        caplog.clear()

        state.set_subscription(customer, "canceled", user_id=None)
        await state.repair_user(customer.user_id)

    assert caplog.records == []


async def test_repair_of_a_user_without_a_customer_does_nothing(
    state: PaymentState,
) -> None:
    await state.repair_user(uuid4())

    assert state.stripe.calls == []


def test_days_after_a_failed_payment_are_the_decided_ones() -> None:
    assert timedelta(days=7) == ACCESS_AFTER_FAILED_PAYMENT


async def test_lines_hold_no_private_value(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await state.add_customer()
    state.set_subscription(customer, user_id=None)
    state.set_subscription(customer, subscription_id="sub_2")
    state.set_subscription(customer, subscription_id="sub_3")
    state.set_invoice(customer, currency="USD", subscription_id="sub_2")

    with caplog.at_level(logging.DEBUG, logger="app"):
        await state.process_event()

    user = await state.read_user(customer.user_id)
    assert len(caplog.records) == 3
    for record in caplog.records:
        shown_text = str(vars(record))
        assert str(user.email) not in shown_text
        assert str(user.id) not in shown_text
        assert "invoice.stripe.com" not in shown_text
        assert customer.customer_id not in shown_text
