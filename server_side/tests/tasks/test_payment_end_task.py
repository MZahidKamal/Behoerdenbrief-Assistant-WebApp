"""Task tests: the worker ends the payments of deleted accounts (T-338).

The database is the TestDB with committed rows. Stripe is a fake in memory.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

import allure
import pytest
from pydantic import SecretStr

from app.core.database import create_database_engine, create_session_factory
from app.features.billing import payment_end_service, tasks
from tests.support.payment_end import (
    add_deleted_customer,
    add_running_subscription,
    change_account,
    read_end_columns,
)
from tests.support.payment_state import (
    PaymentState,
    SavedCustomer,
    build_payment_state,
)

pytestmark = [allure.feature("billing"), allure.story("PRD H-05")]


class World:
    """The parts of a test, and a way to use the TestDB from a synchronous test."""

    def __init__(self, database_url: SecretStr, state: PaymentState) -> None:
        self.database_url = database_url
        self.state = state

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


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> World:
    """Give the parts of a test. The task uses the fake of Stripe and its clock."""
    engine = create_database_engine(worker_runtime_on_test_database)
    state = build_payment_state(create_session_factory(engine))
    monkeypatch.setattr(tasks, "build_payment_adapter", lambda _settings: state.stripe)
    monkeypatch.setattr(tasks, "build_clock", lambda: state.clock)
    return World(worker_runtime_on_test_database, state)


def _run_task(caplog: pytest.LogCaptureFixture) -> tuple[str, dict[str, object]]:
    """Run the task, and give the text and the fields of its only line."""
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="app"):
        tasks.end_payments_of_deleted_accounts.apply(throw=True)
    # Celery writes a line of its own after each task.
    (record,) = [item for item in caplog.records if item.name.startswith("app.")]
    return record.getMessage(), vars(record)


def test_task_ends_the_payments_and_closes_later(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    customer = world.run(lambda: add_deleted_customer(world.state))
    add_running_subscription(world.state, customer)

    message, fields = _run_task(caplog)

    assert message == "Payments of deleted accounts were handled"
    assert (fields.get("ended_count"), fields.get("waiting_count")) == (0, 1)
    assert fields.get("failed_count") == 0
    assert world.state.stripe.changes == [("cancel_subscription", "sub_1")]

    world.state.clock.move_forward(payment_end_service.WAITING_TIME)
    _, later_fields = _run_task(caplog)

    assert later_fields.get("ended_count") == 1
    ended_at, _ = world.run(lambda: read_end_columns(world.state, customer.user_id))
    assert ended_at == world.state.clock.now()


def test_without_a_key_the_task_makes_no_call(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def save_accounts() -> tuple[SavedCustomer, SavedCustomer]:
        customer = await add_deleted_customer(world.state)
        free_customer = await add_deleted_customer(world.state, "cus_free")
        await change_account(
            world.state, free_customer.user_id, stripe_customer_id=None
        )
        return customer, free_customer

    customer, free_customer = world.run(save_accounts)
    monkeypatch.setattr(tasks, "build_payment_adapter", lambda _settings: None)

    message, fields = _run_task(caplog)

    assert message == "No payments were ended at Stripe: payments are off"
    assert fields.get("ended_count") == 1
    assert world.state.stripe.calls == []
    ended_at, _ = world.run(
        lambda: read_end_columns(world.state, free_customer.user_id)
    )
    assert ended_at == world.state.clock.now()
    assert world.run(lambda: read_end_columns(world.state, customer.user_id)) == (
        None,
        None,
    )


def test_one_look_ends_before_another_worker_can_take_the_account() -> None:
    time_limit = payment_end_service.ACCOUNT_TIME_LIMIT_SECONDS

    assert time_limit < payment_end_service.CLAIM_DURATION.total_seconds()
    # Two runs of Beat are 10 minutes apart.
    assert tasks.END_PAYMENTS_TIMEOUT_SECONDS < tasks.END_PAYMENTS_TIME_LIMIT_SECONDS
    assert tasks.END_PAYMENTS_TIME_LIMIT_SECONDS < 10 * 60
