"""Service tests: the payments of a deleted account end (T-338, ARCHITECTURE §7.4).

The database is the TestDB with committed rows. Stripe is a fake in memory.
"""

import asyncio
import logging
from datetime import timedelta
from uuid import uuid4

import allure
import pytest
from sqlalchemy import func, literal_column, select, table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.features.billing import payment_end_service
from app.features.billing.payment_end_service import (
    CLAIM_DURATION,
    SHORT_WAIT,
    WAIT_AFTER_REFUSAL,
    WAIT_FOR_PAYMENT,
    WAITING_TIME,
    close_accounts_without_customer,
    end_payments_of_account,
    end_payments_of_deleted_accounts,
)
from app.features.billing.payment_page_service import PAYMENT_PAGE_TIME_LIMIT_SECONDS
from app.features.users.constants import AccountStatus
from app.integrations.payment.base import (
    CheckoutSessionStatus,
    PaymentAccountRefusedError,
    PaymentObjectNotFoundError,
    PaymentProviderUnavailableError,
    PaymentRequestRefusedError,
)
from tests.support.payment_end import (
    CUSTOMER_ID,
    add_deleted_customer,
    add_open_page,
    add_running_subscription,
    add_subscription_of,
    change_account,
    reactivate_account,
    read_end_columns,
)
from tests.support.payment_state import (
    RETENTION,
    PaymentState,
    SavedCustomer,
    build_payment_state,
)

pytestmark = [allure.feature("billing"), allure.story("PRD H-05")]

ONE_SECOND = timedelta(seconds=1)
LONG_AGO = timedelta(days=30)
RUNNING_STATUSES = [
    "active",
    "past_due",
    "unpaid",
    "incomplete",
    "paused",
    "trialing",
    "new_state",
]
FIRST_LOOK_CALLS = [
    "list_customers_of_user",
    "list_checkout_sessions",
    "end_checkout_session",
    "list_subscriptions",
    "list_invoices",
    "list_running_subscriptions",
    "cancel_subscription",
    "has_payment_on_its_way",
    "list_payment_method_ids",
    "remove_payment_method",
    "list_subscriptions",
    "list_invoices",
]


@pytest.fixture
def state(test_database_session: AsyncSession) -> PaymentState:
    """Give the parts of a test on the emptied TestDB."""
    return build_payment_state(
        async_sessionmaker(test_database_session.bind, expire_on_commit=False)
    )


async def _run(state: PaymentState) -> tuple[int, int, int]:
    """Run the job once, and give the ended, the waiting and the failed count."""
    run = await end_payments_of_deleted_accounts(
        state.session_factory,
        state.stripe,
        identity_data_retention=RETENTION,
        clock=state.clock,
    )
    return run.ended_count, run.waiting_count, run.failed_count


def _add_everything(state: PaymentState, customer: SavedCustomer) -> None:
    """Give a customer an open page, a paid subscription and a card."""
    suffix = customer.customer_id.removeprefix("cus_")
    add_open_page(state, customer.customer_id, f"cs_{suffix}", customer.user_id)
    add_running_subscription(state, customer, subscription_id=f"sub_{suffix}")
    state.stripe.payment_method_ids[customer.customer_id] = [f"pm_{suffix}"]


def _read_errors(caplog: pytest.LogCaptureFixture) -> list[tuple[str, object]]:
    return [
        (record.getMessage(), vars(record).get("provider_ids"))
        for record in caplog.records
        if record.levelno == logging.ERROR
    ]


# The normal way.


async def test_first_look_ends_everything_in_order(state: PaymentState) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)

    assert await _run(state) == (0, 1, 0)

    assert state.stripe.changes == [
        ("end_checkout_session", "cs_invented1"),
        ("cancel_subscription", "sub_invented1"),
        ("remove_payment_method", "pm_invented1"),
    ]
    assert state.stripe.calls == FIRST_LOOK_CALLS
    assert await read_end_columns(state, customer.user_id) == (
        None,
        state.clock.now() + WAITING_TIME,
    )


async def test_second_look_after_the_waiting_time_closes(state: PaymentState) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)
    await _run(state)
    state.stripe.calls.clear()

    state.clock.move_forward(WAITING_TIME - ONE_SECOND)
    assert await _run(state) == (0, 0, 0)
    assert state.stripe.calls == []
    state.clock.move_forward(ONE_SECOND)
    assert await _run(state) == (1, 0, 0)

    assert await read_end_columns(state, customer.user_id) == (state.clock.now(), None)
    # A closed account is never asked again.
    state.stripe.calls.clear()
    state.clock.move_forward(timedelta(days=100))
    assert await _run(state) == (0, 0, 0)
    assert state.stripe.calls == []


@pytest.mark.parametrize(
    ("pause", "ended_count"), [(timedelta(hours=1), 0), (timedelta(days=3), 1)]
)
async def test_first_run_after_a_pause_takes_old_and_new_accounts(
    state: PaymentState, pause: timedelta, ended_count: int
) -> None:
    allure.dynamic.story("MEMORY D-284")
    first = await add_deleted_customer(state, "cus_first")
    _add_everything(state, first)
    assert await _run(state) == (0, 1, 0)
    state.stripe.changes.clear()
    # This account is deleted right after the last run.
    second = await add_deleted_customer(state, "cus_second")
    _add_everything(state, second)

    state.clock.move_forward(pause)

    # The second look at the first account is due after the waiting time.
    assert await _run(state) == (ended_count, 1, 0)
    assert [object_id for _, object_id in state.stripe.changes] == [
        "cs_second",
        "sub_second",
        "pm_second",
    ]
    assert await _run(state) == (0, 0, 0)


async def test_account_without_anything_waits_too(state: PaymentState) -> None:
    customer = await add_deleted_customer(state)

    assert await _run(state) == (0, 1, 0)

    assert state.stripe.changes == []
    ended_at, _ = await read_end_columns(state, customer.user_id)
    assert ended_at is None


async def test_look_at_one_account_obeys_the_rules_of_the_job(
    state: PaymentState,
) -> None:
    active_customer = await state.add_customer("cus_active")
    _add_everything(state, active_customer)
    deleted_customer = await add_deleted_customer(state)
    _add_everything(state, deleted_customer)

    async def look_at(customer: SavedCustomer) -> None:
        await end_payments_of_account(
            state.session_factory,
            state.stripe,
            customer.user_id,
            identity_data_retention=RETENTION,
            clock=state.clock,
        )

    await look_at(active_customer)
    assert state.stripe.calls == []

    await look_at(deleted_customer)
    assert len(state.stripe.changes) == 3
    state.stripe.calls.clear()
    # The next look is not due.
    await look_at(deleted_customer)
    assert state.stripe.calls == []


@pytest.mark.parametrize("status", RUNNING_STATUSES)
async def test_every_running_state_is_canceled(
    status: str, state: PaymentState
) -> None:
    customer = await add_deleted_customer(state)
    add_running_subscription(state, customer, status)

    await _run(state)

    assert state.stripe.changes == [("cancel_subscription", "sub_1")]


async def test_our_rows_show_the_end_and_the_invoice(state: PaymentState) -> None:
    # The user has paid, and nobody told us before the deletion.
    customer = await add_deleted_customer(state)
    add_running_subscription(state, customer)
    state.set_invoice(customer)

    await _run(state)

    assert set(await state.read_invoices()) == {"in_1"}
    (subscription,) = (await state.read_subscriptions()).values()
    assert subscription.subscription_status == "canceled"
    assert subscription.canceled_at is not None
    user = await state.read_user(customer.user_id)
    assert user.identity_data_retained_until == RETENTION.find_last_day(
        deleted_at=state.clock.now(), newest_invoice_issued_at=state.clock.now()
    )


async def test_account_deleted_long_ago_is_handled(state: PaymentState) -> None:
    customer = await add_deleted_customer(state, deleted_before=LONG_AGO)
    _add_everything(state, customer)
    idle_customer = await add_deleted_customer(
        state, "cus_idle", deleted_before=LONG_AGO
    )

    # Only the account without any work is done at once.
    assert await _run(state) == (1, 1, 0)

    now = state.clock.now()
    assert await read_end_columns(state, idle_customer.user_id) == (now, None)
    assert await read_end_columns(state, customer.user_id) == (None, now + SHORT_WAIT)
    state.clock.move_forward(SHORT_WAIT)
    assert await _run(state) == (1, 0, 0)


async def test_account_without_a_deletion_time_is_an_old_one(
    state: PaymentState,
) -> None:
    customer = await add_deleted_customer(state)
    await change_account(state, customer.user_id, deleted_at=None)

    assert await _run(state) == (1, 0, 0)


# The gap around the deletion.


def test_waiting_time_is_longer_than_everything_that_still_runs() -> None:
    # A link to the portal: 5 minutes until the first click, then one hour.
    life_of_a_portal_link = timedelta(minutes=5) + timedelta(hours=1)
    request_time = timedelta(seconds=PAYMENT_PAGE_TIME_LIMIT_SECONDS)

    assert WAITING_TIME > request_time + life_of_a_portal_link


async def test_second_look_finds_what_came_later(state: PaymentState) -> None:
    customer = await add_deleted_customer(state)
    await _run(state)
    _add_everything(state, customer)

    state.clock.move_forward(WAITING_TIME)
    assert await _run(state) == (0, 1, 0)

    assert [name for name, _ in state.stripe.changes] == [
        "end_checkout_session",
        "cancel_subscription",
        "remove_payment_method",
    ]
    state.clock.move_forward(SHORT_WAIT)
    assert await _run(state) == (1, 0, 0)


async def test_customer_that_was_never_saved_is_handled(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await add_deleted_customer(state)
    await change_account(state, customer.user_id, stripe_customer_id=None)
    add_open_page(state, CUSTOMER_ID, "cs_1", customer.user_id)
    add_running_subscription(state, customer)
    state.stripe.payment_method_ids[CUSTOMER_ID] = ["pm_1"]

    with caplog.at_level(logging.WARNING, logger="app"):
        await _run(state)

    assert len(state.stripe.changes) == 3
    assert _read_errors(caplog) == [
        (
            "A subscription of a customer that we never saved was canceled",
            [CUSTOMER_ID, "sub_1"],
        )
    ]


async def test_second_customer_is_handled_and_stays(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await add_deleted_customer(state)
    state.stripe.customer_user_ids["cus_second"] = customer.user_id
    state.stripe.payment_method_ids["cus_second"] = ["pm_second"]
    # Its first payment was never done, so there is no invoice to look at.
    add_subscription_of(
        state, "cus_second", "sub_second", customer.user_id, "incomplete"
    )

    with caplog.at_level(logging.WARNING, logger="app"):
        await _run(state)

    assert state.stripe.changes == [
        ("cancel_subscription", "sub_second"),
        ("remove_payment_method", "pm_second"),
    ]
    assert "cus_second" in state.stripe.customer_user_ids
    assert caplog.records == []


async def test_saved_customer_is_found_when_the_search_is_late(
    state: PaymentState, monkeypatch: pytest.MonkeyPatch
) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)

    async def find_nothing(*_arguments: object) -> list[str]:
        return []

    monkeypatch.setattr(state.stripe, "list_customers_of_user", find_nothing)

    await _run(state)

    assert len(state.stripe.changes) == 3


# Safety: only the own customer of a deleted account.


@pytest.mark.parametrize(
    "account_status",
    [status for status in AccountStatus if status != AccountStatus.DELETED],
)
async def test_account_that_is_not_deleted_is_never_touched(
    account_status: AccountStatus, state: PaymentState
) -> None:
    customer = await state.add_customer(account_status=account_status)
    state.stripe.customer_user_ids[CUSTOMER_ID] = customer.user_id
    _add_everything(state, customer)

    assert await _run(state) == (0, 0, 0)

    assert state.stripe.calls == []
    assert await read_end_columns(state, customer.user_id) == (None, None)


@pytest.mark.parametrize("has_an_owner", [True, False])
async def test_customer_of_somebody_else_stays_as_it_is(
    has_an_owner: bool, state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await add_deleted_customer(state, deleted_before=LONG_AGO)
    _add_everything(state, customer)
    state.stripe.customer_user_ids[CUSTOMER_ID] = uuid4() if has_an_owner else None

    with caplog.at_level(logging.WARNING, logger="app"):
        assert await _run(state) == (0, 1, 0)

    assert state.stripe.changes == []
    assert _read_errors(caplog) == [
        ("Objects at Stripe do not belong to the deleted account", [CUSTOMER_ID])
    ]
    assert await read_end_columns(state, customer.user_id) == (
        None,
        state.clock.now() + WAIT_AFTER_REFUSAL,
    )


@pytest.mark.parametrize("has_an_owner", [True, False])
async def test_foreign_objects_of_the_own_customer_stay(
    has_an_owner: bool, state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await add_deleted_customer(state, deleted_before=LONG_AGO)
    owner_id = uuid4() if has_an_owner else None
    add_open_page(state, CUSTOMER_ID, "cs_foreign", owner_id)
    add_subscription_of(state, CUSTOMER_ID, "sub_foreign", owner_id)
    add_running_subscription(state, customer, subscription_id="sub_own")
    # The foreign subscription needs the card.
    state.stripe.payment_method_ids[CUSTOMER_ID] = ["pm_1"]

    with caplog.at_level(logging.WARNING, logger="app"):
        assert await _run(state) == (0, 1, 0)

    assert state.stripe.changes == [("cancel_subscription", "sub_own")]
    assert _read_errors(caplog) == [
        (
            "Objects at Stripe do not belong to the deleted account",
            ["cs_foreign", "sub_foreign"],
        )
    ]
    ended_at, _ = await read_end_columns(state, customer.user_id)
    assert ended_at is None


# Already done is a success.


async def test_customer_that_is_gone_is_a_success(state: PaymentState) -> None:
    await add_deleted_customer(state, deleted_before=LONG_AGO)
    state.stripe.customer_user_ids.clear()

    assert await _run(state) == (1, 0, 0)


@pytest.mark.parametrize(
    "call_name",
    ["end_checkout_session", "cancel_subscription", "remove_payment_method"],
)
async def test_end_by_somebody_else_in_the_meantime_is_a_success(
    call_name: str, state: PaymentState
) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)

    async def come_first(name: str) -> None:
        if name != call_name:
            return
        if name == "end_checkout_session":
            state.stripe.set_session_status(
                "cs_invented1", CheckoutSessionStatus.EXPIRED
            )
        elif name == "cancel_subscription":
            state.stripe.running_subscriptions.clear()
        else:
            state.stripe.payment_method_ids.clear()

    state.stripe.during_call = come_first

    assert await _run(state) == (0, 1, 0)

    assert call_name not in {name for name, _ in state.stripe.changes}
    assert len(state.stripe.changes) == 2


async def test_payment_just_before_the_end_of_its_page_is_canceled(
    state: PaymentState,
) -> None:
    customer = await add_deleted_customer(state)
    add_open_page(state, CUSTOMER_ID, "cs_1", customer.user_id)

    async def pay(name: str) -> None:
        if name == "end_checkout_session":
            state.stripe.set_session_status("cs_1", CheckoutSessionStatus.COMPLETE)
            add_running_subscription(state, customer)

    state.stripe.during_call = pay

    await _run(state)

    assert state.stripe.changes == [("cancel_subscription", "sub_1")]


# Problems with Stripe.


@pytest.mark.parametrize("call_name", sorted(set(FIRST_LOOK_CALLS)))
async def test_temporary_problem_of_every_call_is_tried_again(
    call_name: str, state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)
    state.stripe.problems[call_name] = [PaymentProviderUnavailableError("down")]

    with caplog.at_level(logging.WARNING, logger="app"):
        assert await _run(state) == (0, 0, 1)

    assert [record.levelno for record in caplog.records] == [logging.WARNING]
    assert await read_end_columns(state, customer.user_id) == (
        None,
        state.clock.now() + SHORT_WAIT,
    )
    state.clock.move_forward(SHORT_WAIT)
    assert await _run(state) == (0, 1, 0)
    assert len(state.stripe.changes) == 3


@pytest.mark.parametrize(
    "call_name",
    ["end_checkout_session", "cancel_subscription", "remove_payment_method"],
)
async def test_refused_change_is_one_error_and_others_go_on(
    call_name: str, state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    broken_customer = await add_deleted_customer(
        state, "cus_broken", deleted_before=LONG_AGO
    )
    _add_everything(state, broken_customer)
    good_customer = await add_deleted_customer(
        state, "cus_good", deleted_before=timedelta(days=1)
    )
    _add_everything(state, good_customer)
    state.stripe.problems[call_name] = [PaymentRequestRefusedError("no")]

    with caplog.at_level(logging.WARNING, logger="app"):
        assert await _run(state) == (0, 1, 1)

    assert _read_errors(caplog) == [
        ("The payments of a deleted account cannot be ended", ["cus_broken"])
    ]
    assert await read_end_columns(state, broken_customer.user_id) == (
        None,
        state.clock.now() + WAIT_AFTER_REFUSAL,
    )
    assert state.stripe.payment_method_ids["cus_good"] == []


async def test_three_temporary_problems_in_a_row_stop_the_run(
    state: PaymentState,
) -> None:
    for number in range(5):
        await add_deleted_customer(state, f"cus_{number}")
    state.stripe.problems["list_customers_of_user"] = [
        PaymentProviderUnavailableError("down") for _ in range(5)
    ]

    assert await _run(state) == (0, 0, 3)

    assert state.stripe.calls == ["list_customers_of_user"] * 3


async def test_refused_key_is_one_error_and_stops_the_run(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    for number in range(3):
        await add_deleted_customer(state, f"cus_{number}")
    state.stripe.problems["list_customers_of_user"] = [
        PaymentAccountRefusedError("The key is wrong.")
    ]

    with caplog.at_level(logging.WARNING, logger="app"):
        assert await _run(state) == (0, 0, 1)

    assert state.stripe.calls == ["list_customers_of_user"]
    assert _read_errors(caplog) == [
        ("Stripe refuses our key, so no payments of deleted accounts end", None)
    ]


async def test_slow_account_is_stopped_and_tried_again(
    state: PaymentState, monkeypatch: pytest.MonkeyPatch
) -> None:
    customer = await add_deleted_customer(state)
    monkeypatch.setattr(payment_end_service, "ACCOUNT_TIME_LIMIT_SECONDS", 0.2)

    async def wait_long(_name: str) -> None:
        await asyncio.sleep(10)

    state.stripe.during_call = wait_long

    assert await _run(state) == (0, 0, 1)

    assert await read_end_columns(state, customer.user_id) == (
        None,
        state.clock.now() + SHORT_WAIT,
    )


async def test_one_run_takes_the_newest_deletion_first(
    state: PaymentState, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(payment_end_service, "ACCOUNTS_PER_RUN", 1)
    waiting_customer = await add_deleted_customer(state, "cus_waiting")
    await _run(state)
    state.clock.move_forward(WAITING_TIME)
    new_customer = await add_deleted_customer(state, "cus_new")

    assert await _run(state) == (0, 1, 0)

    _, next_look = await read_end_columns(state, new_customer.user_id)
    assert next_look == state.clock.now() + WAITING_TIME
    # The next run takes the other one, so nobody waits for ever.
    assert await _run(state) == (1, 0, 0)
    ended_at, _ = await read_end_columns(state, waiting_customer.user_id)
    assert ended_at == state.clock.now()


# A payment on its way.


async def test_payment_methods_wait_for_a_payment_on_its_way(
    state: PaymentState,
) -> None:
    customer = await add_deleted_customer(state, deleted_before=LONG_AGO)
    _add_everything(state, customer)
    state.stripe.customers_with_payment_on_its_way.add(CUSTOMER_ID)

    assert await _run(state) == (0, 1, 0)

    assert state.stripe.payment_method_ids[CUSTOMER_ID] == ["pm_invented1"]
    assert state.stripe.running_subscriptions[CUSTOMER_ID] == []
    assert await read_end_columns(state, customer.user_id) == (
        None,
        state.clock.now() + WAIT_FOR_PAYMENT,
    )

    state.stripe.customers_with_payment_on_its_way.clear()
    state.clock.move_forward(WAIT_FOR_PAYMENT)
    assert await _run(state) == (0, 1, 0)
    assert state.stripe.payment_method_ids[CUSTOMER_ID] == []


# A reactivation, a second worker and the locks.


@pytest.mark.parametrize(
    ("call_name", "expected_changes"),
    [
        ("list_checkout_sessions", []),
        ("list_running_subscriptions", ["end_checkout_session"]),
        (
            "list_payment_method_ids",
            ["end_checkout_session", "cancel_subscription"],
        ),
    ],
)
async def test_reactivated_account_is_not_changed_any_more(
    call_name: str, expected_changes: list[str], state: PaymentState
) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)

    async def reactivate(name: str) -> None:
        if name == call_name:
            await reactivate_account(state, customer.user_id)

    state.stripe.during_call = reactivate

    assert await _run(state) == (0, 0, 0)

    assert [name for name, _ in state.stripe.changes] == expected_changes
    assert await read_end_columns(state, customer.user_id) == (None, None)


async def test_reactivation_in_the_last_call_keeps_the_column_empty(
    state: PaymentState,
) -> None:
    customer = await add_deleted_customer(state, deleted_before=LONG_AGO)

    async def reactivate(name: str) -> None:
        if name == "list_payment_method_ids":
            await reactivate_account(state, customer.user_id)

    state.stripe.during_call = reactivate

    assert await _run(state) == (0, 0, 0)

    assert await read_end_columns(state, customer.user_id) == (None, None)


async def test_second_deletion_does_not_belong_to_the_old_run(
    state: PaymentState,
) -> None:
    customer = await add_deleted_customer(state, deleted_before=LONG_AGO)
    _add_everything(state, customer)

    async def delete_again(name: str) -> None:
        if name == "list_running_subscriptions":
            await reactivate_account(state, customer.user_id)
            await change_account(
                state,
                customer.user_id,
                account_status=AccountStatus.DELETED,
                deleted_at=state.clock.now(),
            )

    state.stripe.during_call = delete_again

    assert await _run(state) == (0, 0, 0)

    assert await read_end_columns(state, customer.user_id) == (None, None)
    state.stripe.during_call = None
    # The next run does the whole work for the new deletion.
    assert await _run(state) == (0, 1, 0)
    assert len(state.stripe.changes) == 3


async def test_two_workers_never_take_the_same_account(state: PaymentState) -> None:
    for number in range(4):
        _add_everything(state, await add_deleted_customer(state, f"cus_{number}"))

    async def let_the_other_work(_name: str) -> None:
        await asyncio.sleep(0.01)

    state.stripe.during_call = let_the_other_work

    async with asyncio.timeout(30):
        results = await asyncio.gather(_run(state), _run(state))

    assert sum(waiting for _, waiting, _ in results) == 4
    assert state.stripe.calls.count("list_customers_of_user") == 4
    assert len(state.stripe.changes) == len(set(state.stripe.changes)) == 12


async def test_account_of_a_dead_worker_is_taken_again(state: PaymentState) -> None:
    customer = await add_deleted_customer(state)
    claimed_until = state.clock.now() + CLAIM_DURATION
    await change_account(
        state, customer.user_id, payment_end_next_attempt_at=claimed_until
    )

    state.clock.move_forward(CLAIM_DURATION - ONE_SECOND)
    assert await _run(state) == (0, 0, 0)
    state.clock.move_forward(ONE_SECOND)
    assert await _run(state) == (0, 1, 0)


async def test_no_transaction_is_open_during_a_call(state: PaymentState) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)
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
        async with state.session_factory() as session:
            open_transactions[name] = (await session.execute(statement)).scalar_one()

    state.stripe.during_call = look

    await _run(state)

    assert open_transactions == dict.fromkeys(FIRST_LOOK_CALLS, 0)


# Late events, no key and the log.


async def test_late_event_after_the_end_changes_no_end(state: PaymentState) -> None:
    customer = await add_deleted_customer(state, deleted_before=LONG_AGO)
    add_running_subscription(state, customer)
    await _run(state)
    state.clock.move_forward(SHORT_WAIT)
    await _run(state)
    ended_columns = await read_end_columns(state, customer.user_id)

    await state.process_event()

    assert ended_columns[0] is not None
    assert await read_end_columns(state, customer.user_id) == ended_columns
    (subscription,) = (await state.read_subscriptions()).values()
    assert subscription.subscription_status == "canceled"


async def test_without_a_key_only_accounts_without_a_customer_close(
    state: PaymentState,
) -> None:
    customer = await add_deleted_customer(state)
    free_customer = await add_deleted_customer(state, "cus_free")
    await change_account(state, free_customer.user_id, stripe_customer_id=None)
    open_customer = await state.add_customer("cus_open")
    await change_account(state, open_customer.user_id, stripe_customer_id=None)

    closed_count = await close_accounts_without_customer(
        state.session_factory, clock=state.clock
    )

    assert closed_count == 1
    now = state.clock.now()
    assert await read_end_columns(state, free_customer.user_id) == (now, None)
    assert await read_end_columns(state, customer.user_id) == (None, None)
    assert await read_end_columns(state, open_customer.user_id) == (None, None)


async def test_log_holds_no_address_and_no_account(
    state: PaymentState, caplog: pytest.LogCaptureFixture
) -> None:
    customer = await add_deleted_customer(state)
    _add_everything(state, customer)
    email_address = (await state.read_user(customer.user_id)).email
    state.stripe.problems["cancel_subscription"] = [
        PaymentProviderUnavailableError("down"),
        PaymentObjectNotFoundError("gone"),
    ]
    add_open_page(state, CUSTOMER_ID, "cs_foreign", None)

    with caplog.at_level(logging.DEBUG, logger="app"):
        await _run(state)
        state.clock.move_forward(SHORT_WAIT)
        await _run(state)

    assert len(caplog.records) == 2
    for record in caplog.records:
        shown_text = str(vars(record))
        assert str(email_address) not in shown_text
        assert str(customer.user_id) not in shown_text
