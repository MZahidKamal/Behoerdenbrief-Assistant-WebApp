"""Task tests: the worker saves the payments (T-308 to T-310, ARCHITECTURE §7.6).

The database is the TestDB with committed rows. Stripe is a fake in memory.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

import allure
import pytest
from pydantic import SecretStr

from app.core.database import create_database_engine, create_session_factory
from app.features.billing import payment_state_service, tasks
from app.integrations.payment.base import (
    PaymentAccountRefusedError,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
)
from tests.support.payment_state import (
    PaymentState,
    SavedCustomer,
    build_payment_state,
)

pytestmark = [allure.feature("billing"), allure.story("ARCHITECTURE §7.6")]

CUSTOMER_ID = "cus_invented1"
EVENT_ARGUMENTS = ("evt_1", "customer.subscription.updated", CUSTOMER_ID)


@dataclass
class World:
    """The parts of a test, and a way to use the TestDB from a synchronous test."""

    database_url: SecretStr
    state: PaymentState

    def run[Value](self, work: Callable[[], Awaitable[Value]]) -> Value:
        """Run one step with connections of its own."""

        async def run_work() -> Value:
            engine = create_database_engine(self.database_url)
            self.state.session_factory = create_session_factory(engine)
            try:
                return await work()
            finally:
                await engine.dispose()

        return asyncio.run(run_work())

    def add_paying_customer(self, customer_id: str = CUSTOMER_ID) -> SavedCustomer:
        """Save a customer who has paid at Stripe, and nobody told us."""
        customer = self.run(lambda: self.state.add_customer(customer_id))
        self.state.set_subscription(
            customer, subscription_id=f"sub_{customer_id.removeprefix('cus_')}"
        )
        return customer

    def count_subscriptions(self) -> int:
        """Count the rows of `subscriptions`."""
        return len(self.run(self.state.read_subscriptions))

    def read_event_ids(self) -> set[str]:
        """Read the processed events."""
        return self.run(self.state.read_event_ids)


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> World:
    """Give the parts of a test. The tasks use the fake of Stripe and its clock."""
    engine = create_database_engine(worker_runtime_on_test_database)
    state = build_payment_state(create_session_factory(engine))
    monkeypatch.setattr(tasks, "build_payment_adapter", lambda _settings: state.stripe)
    monkeypatch.setattr(tasks, "build_clock", lambda: state.clock)
    return World(worker_runtime_on_test_database, state)


def _run_event_task() -> str:
    return str(
        tasks.process_stripe_event.apply(args=EVENT_ARGUMENTS, throw=False).state
    )


def _get_own_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    # Celery writes a line of its own after each task.
    return [record for record in caplog.records if record.name.startswith("app.")]


def _read_lines(caplog: pytest.LogCaptureFixture) -> list[tuple[int, str]]:
    return [
        (record.levelno, record.getMessage()) for record in _get_own_records(caplog)
    ]


def test_event_task_saves_the_subscription(world: World) -> None:
    customer = world.add_paying_customer()

    assert _run_event_task() == "SUCCESS"

    assert world.count_subscriptions() == 1
    assert world.read_event_ids() == {"evt_1"}
    assert world.run(lambda: world.state.has_access(customer.user_id))


def test_task_for_one_user_saves_the_subscription(world: World) -> None:
    customer = world.add_paying_customer()

    tasks.repair_payments_of_user.apply(args=(str(customer.user_id),), throw=True)

    assert world.count_subscriptions() == 1
    assert world.read_event_ids() == set()


def test_temporary_problem_is_tried_again(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.add_paying_customer()
    world.state.stripe.problems["list_subscriptions"] = [
        PaymentProviderUnavailableError("down"),
        PaymentProviderUnavailableError("down"),
    ]

    with caplog.at_level(logging.WARNING, logger="app"):
        _run_event_task()

    assert world.count_subscriptions() == 1
    assert world.read_event_ids() == {"evt_1"}
    retry_line = "A payment could not be saved and will be tried again"
    assert _read_lines(caplog) == [(logging.WARNING, retry_line)] * 2
    first_wait, second_wait = (
        float(vars(record).get("retry_in_seconds") or 0)
        for record in _get_own_records(caplog)
    )
    # Each wait has a random part, so that not all tasks come back at once.
    assert 5 < first_wait < 15
    assert 30 < second_wait < 90


def test_event_waits_for_the_repair_when_every_try_fails(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.add_paying_customer()
    world.state.stripe.problems["list_subscriptions"] = [
        PaymentProviderUnavailableError("down") for _ in range(4)
    ]

    with caplog.at_level(logging.WARNING, logger="app"):
        _run_event_task()

    assert world.state.stripe.calls == ["list_subscriptions"] * 4
    assert world.read_event_ids() == set()
    assert _read_lines(caplog)[-1] == (
        logging.WARNING,
        "A payment waits for the hourly repair",
    )

    # The next repair finds the payment without the event.
    tasks.repair_payments.apply(throw=True)
    assert world.count_subscriptions() == 1


@pytest.mark.parametrize(
    "problem",
    [
        PaymentAccountRefusedError("The key is wrong."),
        PaymentObjectNotFoundError("The customer is gone."),
    ],
)
def test_final_problem_is_reported_once_and_not_tried_again(
    world: World, caplog: pytest.LogCaptureFixture, problem: PaymentProviderError
) -> None:
    world.add_paying_customer()
    world.state.stripe.problems["list_subscriptions"] = [problem]

    with caplog.at_level(logging.WARNING, logger="app"):
        _run_event_task()

    assert world.state.stripe.calls == ["list_subscriptions"]
    assert _read_lines(caplog) == [
        (logging.ERROR, "Stripe refuses to show the payments of a customer")
    ]
    assert vars(caplog.records[0]).get("provider_ids") == ["evt_1"]
    assert world.read_event_ids() == set()


def test_programming_error_is_not_hidden(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(*_arguments: object, **_values: object) -> None:
        raise LookupError("a mistake")

    monkeypatch.setattr(payment_state_service, "process_event", fail)
    world.add_paying_customer()

    assert _run_event_task() == "FAILURE"


def test_without_a_key_no_task_makes_a_call(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world.add_paying_customer()
    monkeypatch.setattr(tasks, "build_payment_adapter", lambda _settings: None)

    with caplog.at_level(logging.INFO, logger="app"):
        _run_event_task()
        tasks.repair_payments.apply(throw=True)

    assert world.state.stripe.calls == []
    assert world.read_event_ids() == set()
    assert _read_lines(caplog) == [
        (logging.WARNING, "A payment was not saved: payments are off"),
        (logging.INFO, "No payment was repaired: payments are off"),
    ]


# The hourly repair.


def _run_repair(caplog: pytest.LogCaptureFixture) -> tuple[object, object]:
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        tasks.repair_payments.apply(throw=True)
    last_line = vars(_get_own_records(caplog)[-1])
    return last_line.get("checked_count"), last_line.get("failed_count")


def test_repair_goes_on_after_a_single_problem(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    for number in range(4):
        world.add_paying_customer(f"cus_{number}")
    world.state.stripe.problems["list_subscriptions"] = [
        PaymentProviderUnavailableError("down"),
        PaymentProviderUnavailableError("down"),
    ]

    assert _run_repair(caplog) == (2, 2)
    # Both are still the first ones in the next run.
    assert _run_repair(caplog) == (2, 0)
    assert world.count_subscriptions() == 4


def test_repair_stops_when_stripe_is_down(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    for number in range(5):
        world.add_paying_customer(f"cus_{number}")
    world.state.stripe.problems["list_subscriptions"] = [
        PaymentProviderUnavailableError("down") for _ in range(5)
    ]

    assert _run_repair(caplog) == (0, 3)
    assert len(world.state.stripe.calls) == 3
    assert {level for level, _ in _read_lines(caplog)[:-1]} == {logging.WARNING}


def test_repair_stops_at_once_when_the_key_is_refused(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    for number in range(3):
        world.add_paying_customer(f"cus_{number}")
    world.state.stripe.problems["list_subscriptions"] = [
        PaymentAccountRefusedError("The key is wrong.")
    ]

    assert _run_repair(caplog) == (0, 1)
    assert len(world.state.stripe.calls) == 1
    assert _read_lines(caplog)[0] == (
        logging.ERROR,
        "Stripe refuses our key, so the repair of payments stops",
    )


def test_lost_customer_does_not_block_the_others(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    lost_customer = world.add_paying_customer("cus_lost")
    world.add_paying_customer("cus_good")
    original = world.state.stripe.list_subscriptions

    async def lose_one(customer_id: str) -> object:
        if customer_id == "cus_lost":
            world.state.stripe.calls.append("lost")
            raise PaymentObjectNotFoundError("The customer is gone.")
        return await original(customer_id)

    world.state.stripe.list_subscriptions = lose_one  # type: ignore[method-assign,assignment]

    assert _run_repair(caplog) == (1, 1)
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert [vars(error).get("provider_ids") for error in errors] == [["cus_lost"]]

    # It waits like every other account, and the next run does not ask again.
    assert _run_repair(caplog) == (0, 0)
    assert world.state.stripe.calls.count("lost") == 1
    user = world.run(lambda: world.state.read_user(lost_customer.user_id))
    assert isinstance(user.payment_state_saved_at, datetime)


def test_lines_of_the_tasks_hold_no_private_value(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    customer = world.add_paying_customer()
    user = world.run(lambda: world.state.read_user(customer.user_id))
    world.state.stripe.problems["list_subscriptions"] = [
        PaymentProviderUnavailableError("down"),
        PaymentObjectNotFoundError("The customer is gone."),
    ]

    with caplog.at_level(logging.DEBUG, logger="app"):
        _run_event_task()
        tasks.repair_payments.apply(throw=True)

    assert len(caplog.records) >= 3
    for record in caplog.records:
        shown_text = str(vars(record))
        assert str(user.email) not in shown_text
        assert str(user.id) not in shown_text
