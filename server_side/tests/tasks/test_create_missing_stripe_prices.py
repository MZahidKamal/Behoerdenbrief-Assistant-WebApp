"""Task tests: the hourly job `create_missing_stripe_prices` (T-303).

The database is the TestDB with committed rows. Stripe is a fake in memory.
"""

import asyncio
import logging
from dataclasses import dataclass, field, replace
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import func, literal_column, select, table
from sqlalchemy.ext.asyncio import AsyncSession

from app import command_line
from app.core.config import InvalidSettingsError, load_settings
from app.core.database import create_database_engine, create_session_factory
from app.features.billing import tasks
from app.features.billing.models import Plan, PlanPrice
from app.features.billing.stripe_price_service import (
    MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW,
    PriceRunStopReason,
    StripePriceRun,
    create_missing_prices,
    retry_failed_prices,
)
from app.integrations.payment.base import (
    PaymentAccountRefusedError,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
)
from app.integrations.payment.fake import FakePaymentAdapter
from tests.factories.billing import build_plan, build_plan_price
from tests.support.database_rows import add_and_flush
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("billing")]

PRICE_STORY = "ARCHITECTURE §7.6"
STATUS_STORY = "DATA_MODEL §11"
LOG_STORY = "SECURITY §15"

PLAN_NAME = "Invented monthly plan"


@dataclass(frozen=True)
class SavedPrice:
    """The ids of a saved paid plan and its price."""

    id: UUID
    plan_id: UUID


@dataclass(frozen=True)
class StripeValues:
    """What our database says about one price."""

    sync_status: str
    price_id: str | None
    product_id: str | None


@dataclass
class World:
    """The TestDB and the fake of Stripe."""

    database_url: SecretStr
    stripe: FakePaymentAdapter = field(default_factory=FakePaymentAdapter)

    async def run_job(self) -> StripePriceRun:
        """Run the service like one worker process, with its own connections."""
        engine = create_database_engine(self.database_url)
        try:
            return await create_missing_prices(
                create_session_factory(engine), self.stripe
            )
        finally:
            await engine.dispose()

    def run(self) -> StripePriceRun:
        """Run the service from a synchronous test."""
        return asyncio.run(self.run_job())

    def retry(self) -> int:
        """Give the failed prices a new chance."""

        async def run_retry() -> int:
            engine = create_database_engine(self.database_url)
            try:
                return await retry_failed_prices(create_session_factory(engine))
            finally:
                await engine.dispose()

        return asyncio.run(run_retry())

    def add_price(
        self,
        stripe_sync_status: str = "pending",
        *,
        amount_cents: int = 499,
        is_current: bool = True,
        stripe_product_id: str | None = None,
    ) -> SavedPrice:
        """Save a paid plan with one price."""

        async def save(session: AsyncSession) -> SavedPrice:
            plan = build_plan(
                display_name=PLAN_NAME, stripe_product_id=stripe_product_id
            )
            await add_and_flush(session, plan)
            price = build_plan_price(
                plan.id,
                stripe_sync_status,
                price_amount_cents=amount_cents,
                is_current=is_current,
            )
            await add_and_flush(session, price)
            return SavedPrice(price.id, plan.id)

        return asyncio.run(use_own_session(self.database_url, save))

    def read(self, saved_price: SavedPrice) -> StripeValues:
        """Read the values about Stripe from the database."""

        async def read_values(session: AsyncSession) -> StripeValues:
            price = await session.get_one(PlanPrice, saved_price.id)
            plan = await session.get_one(Plan, saved_price.plan_id)
            return StripeValues(
                price.stripe_sync_status, price.stripe_price_id, plan.stripe_product_id
            )

        return asyncio.run(use_own_session(self.database_url, read_values))


@pytest.fixture
def world(worker_runtime_on_test_database: SecretStr) -> World:
    """Give the empty TestDB and a new fake of Stripe."""
    return World(worker_runtime_on_test_database)


def _build_synced_values(saved_price: SavedPrice) -> StripeValues:
    return StripeValues(
        "synced", f"price_{saved_price.id.hex}", f"plan_{saved_price.plan_id}"
    )


PENDING_VALUES = StripeValues("pending", None, None)
FAILED_VALUES = StripeValues("failed", None, None)


# What is created.


def test_product_comes_first_and_the_price_is_synced(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price(amount_cents=499)

    run = world.run()

    assert run == StripePriceRun(synced_count=1)
    assert world.stripe.calls == [
        "create_product",
        "find_price",
        "create_monthly_price",
    ]
    assert world.stripe.products == {f"plan_{saved_price.plan_id}": PLAN_NAME}
    created_price = world.stripe.prices[saved_price.id]
    assert (created_price.amount_cents, created_price.currency) == (499, "EUR")
    assert world.read(saved_price) == _build_synced_values(saved_price)


def test_second_run_makes_no_call(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    world.add_price()
    world.run()
    world.stripe.calls.clear()

    run = world.run()

    assert run == StripePriceRun()
    assert world.stripe.calls == []


def test_existing_product_is_used_again(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price(stripe_product_id="plan_earlier")

    world.run()

    assert "create_product" not in world.stripe.calls
    assert world.stripe.prices[saved_price.id].product_id == "plan_earlier"
    assert world.read(saved_price).product_id == "plan_earlier"


def test_old_and_failed_prices_are_left_out(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    old_price = world.add_price(is_current=False)
    failed_price = world.add_price("failed")

    run = world.run()

    assert run == StripePriceRun()
    assert world.stripe.calls == []
    assert world.read(old_price) == PENDING_VALUES
    assert world.read(failed_price) == FAILED_VALUES


def test_price_of_a_trial_is_left_out(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)

    async def save_trial_with_price(session: AsyncSession) -> None:
        trial = build_plan("trial")
        await add_and_flush(session, trial)
        await add_and_flush(session, build_plan_price(trial.id))

    asyncio.run(use_own_session(world.database_url, save_trial_with_price))

    run = world.run()

    assert run == StripePriceRun()
    assert world.stripe.calls == []


def test_price_of_an_earlier_broken_run_is_found_again(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price()

    async def create_without_saving() -> None:
        product_id = await world.stripe.create_product(saved_price.plan_id, PLAN_NAME)
        await world.stripe.create_monthly_price(
            saved_price.id, product_id=product_id, amount_cents=499, currency="EUR"
        )

    asyncio.run(create_without_saving())
    world.stripe.calls.clear()

    world.run()

    assert "create_monthly_price" not in world.stripe.calls
    assert world.read(saved_price) == _build_synced_values(saved_price)


@pytest.mark.parametrize(
    "other_values",
    [
        {"amount_cents": 498},
        {"currency": "USD"},
        {"product_id": "plan_other"},
        {"is_monthly": False},
        {"is_active": False},
    ],
    ids=["amount", "currency", "product", "interval", "inactive"],
)
def test_price_with_other_values_is_never_saved(
    world: World, other_values: dict[str, object]
) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price()

    async def create_other_price() -> None:
        price = await world.stripe.create_monthly_price(
            saved_price.id,
            product_id=f"plan_{saved_price.plan_id}",
            amount_cents=499,
            currency="EUR",
        )
        world.stripe.prices[saved_price.id] = replace(
            price,
            **other_values,  # type: ignore[arg-type]  # one field of the price
        )

    asyncio.run(create_other_price())

    run = world.run()

    assert run == StripePriceRun(failed_count=1)
    assert world.read(saved_price) == FAILED_VALUES


def test_two_runs_at_once_create_nothing_twice(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price()

    async def run_twice() -> list[StripePriceRun]:
        # Both runs have read the price before one of them creates it.
        both_are_here = asyncio.Barrier(2)

        async def wait_for_the_other(name: str) -> None:
            if name == "create_product":
                await both_are_here.wait()

        world.stripe.during_call = wait_for_the_other
        async with asyncio.timeout(20):
            return list(await asyncio.gather(world.run_job(), world.run_job()))

    runs = asyncio.run(run_twice())

    assert sorted(run.synced_count for run in runs) == [0, 1]
    assert len(world.stripe.products) == 1
    assert len(world.stripe.prices) == 1
    assert world.read(saved_price) == _build_synced_values(saved_price)


def test_price_that_another_run_created_a_minute_ago_is_used(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price()

    async def let_another_run_create_it(name: str) -> None:
        # Our run has found no price. Now the other run creates it with the key of
        # the minute before, and has not saved it yet.
        if name == "create_monthly_price":
            world.stripe.during_call = None
            await world.stripe.create_monthly_price(
                saved_price.id,
                product_id=f"plan_{saved_price.plan_id}",
                amount_cents=499,
                currency="EUR",
            )
            world.stripe.key_minute += 1

    world.stripe.during_call = let_another_run_create_it

    run = world.run()

    assert run == StripePriceRun(synced_count=1)
    assert len(world.stripe.prices) == 1
    assert world.read(saved_price) == _build_synced_values(saved_price)


@pytest.mark.parametrize("call_name", ["create_product", "create_monthly_price"])
@pytest.mark.parametrize("was_created", [True, False], ids=["created", "nothing"])
def test_broken_answer_does_not_block_the_next_run(
    was_created: bool, call_name: str, world: World
) -> None:
    allure.dynamic.story(STATUS_STORY)
    saved_price = world.add_price()
    world.stripe.broken_answers[call_name] = was_created

    first_run = world.run()
    world.stripe.key_minute += 60
    second_run = world.run()

    assert first_run == StripePriceRun(temporary_problem_count=1)
    assert second_run == StripePriceRun(synced_count=1)
    assert world.read(saved_price) == _build_synced_values(saved_price)


def test_no_transaction_is_open_during_a_call(world: World) -> None:
    allure.dynamic.story(PRICE_STORY)
    world.add_price()
    open_transactions: list[int] = []

    async def count_open_transactions(session: AsyncSession) -> int:
        statement = (
            select(func.count())
            .select_from(table("pg_stat_activity"))
            .where(
                literal_column("datname") == func.current_database(),
                literal_column("state").like("idle in transaction%"),
            )
        )
        return (await session.execute(statement)).scalar_one()

    async def look(_name: str) -> None:
        open_transactions.append(
            await use_own_session(world.database_url, count_open_transactions)
        )

    world.stripe.during_call = look

    world.run()

    assert open_transactions == [0, 0, 0]


# Problems.


@pytest.mark.parametrize(
    "error",
    [
        PaymentProviderUnavailableError("Invented."),
        PaymentRequestConflictError("Invented."),
    ],
    ids=["temporary", "conflict"],
)
@pytest.mark.parametrize(
    "call_name", ["create_product", "find_price", "create_monthly_price"]
)
def test_temporary_problem_leaves_the_price_pending(
    world: World, call_name: str, error: PaymentProviderError
) -> None:
    allure.dynamic.story(STATUS_STORY)
    saved_price = world.add_price()
    world.stripe.problems[call_name] = [error]

    first_run = world.run()
    values_after_first_run = world.read(saved_price)
    second_run = world.run()

    assert first_run == StripePriceRun(temporary_problem_count=1)
    assert values_after_first_run == PENDING_VALUES
    assert second_run == StripePriceRun(synced_count=1)
    assert world.read(saved_price) == _build_synced_values(saved_price)


def test_many_temporary_problems_in_a_row_stop_the_run(world: World) -> None:
    allure.dynamic.story(STATUS_STORY)
    for _ in range(MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW + 1):
        world.add_price()
    world.stripe.problems["create_product"] = [
        PaymentProviderUnavailableError("Invented.")
        for _ in range(MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW)
    ]

    run = world.run()

    assert run == StripePriceRun(
        temporary_problem_count=MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW,
        stop_reason=PriceRunStopReason.TEMPORARY_PROBLEMS,
    )
    assert world.stripe.calls == (
        ["create_product"] * MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW
    )


@pytest.mark.parametrize(
    "error",
    [
        PaymentRequestRefusedError(
            "Invented.", error_code="invented_code", provider_request_id="req_1"
        ),
        PaymentObjectNotFoundError(
            "Invented.", error_code="invented_code", provider_request_id="req_1"
        ),
    ],
    ids=["refused", "not-found"],
)
def test_refused_price_fails_with_one_error_and_the_next_goes_on(
    world: World, caplog: pytest.LogCaptureFixture, error: PaymentProviderError
) -> None:
    allure.dynamic.story(STATUS_STORY)
    refused_price = world.add_price()
    next_price = world.add_price()
    world.stripe.problems["create_monthly_price"] = [error]

    with caplog.at_level(logging.WARNING, logger="app"):
        first_run = world.run()
        second_run = world.run()

    assert first_run == StripePriceRun(synced_count=1, failed_count=1)
    assert second_run == StripePriceRun()
    assert world.read(refused_price) == FAILED_VALUES
    assert world.read(next_price) == _build_synced_values(next_price)
    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    assert vars(record).get("error_code") == "invented_code"
    assert vars(record).get("provider_request_id") == "req_1"


def test_wrong_key_stops_the_run_and_changes_no_row(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(STATUS_STORY)
    saved_prices = [world.add_price(), world.add_price()]
    world.stripe.problems["create_product"] = [PaymentAccountRefusedError("Invented.")]

    with caplog.at_level(logging.WARNING, logger="app"):
        run = world.run()

    assert run == StripePriceRun(stop_reason=PriceRunStopReason.ACCOUNT_REFUSED)
    assert world.stripe.calls == ["create_product"]
    assert [world.read(price) for price in saved_prices] == [PENDING_VALUES] * 2
    assert [record.levelno for record in caplog.records] == [logging.ERROR]


def test_slow_refusal_does_not_undo_a_synced_price(world: World) -> None:
    allure.dynamic.story(STATUS_STORY)
    saved_price = world.add_price()
    world.stripe.problems["create_product"] = [PaymentRequestRefusedError("Invented.")]

    async def let_another_run_finish(name: str) -> None:
        if name == "create_product":
            world.stripe.during_call = None
            problems = world.stripe.problems.pop("create_product")
            await world.run_job()
            world.stripe.problems["create_product"] = problems

    world.stripe.during_call = let_another_run_finish

    run = world.run()

    assert run == StripePriceRun()
    assert world.read(saved_price) == _build_synced_values(saved_price)


def test_failed_price_gets_a_new_chance_only_on_demand(world: World) -> None:
    allure.dynamic.story(STATUS_STORY)
    failed_price = world.add_price("failed")
    old_price = world.add_price("failed", is_current=False)
    synced_price = world.add_price("synced")
    synced_values = world.read(synced_price)

    retried_count = world.retry()
    values_after_retry = world.read(failed_price)
    run = world.run()

    assert retried_count == 1
    assert values_after_retry == PENDING_VALUES
    assert run == StripePriceRun(synced_count=1)
    assert world.read(failed_price) == _build_synced_values(failed_price)
    assert world.read(old_price) == FAILED_VALUES
    assert world.read(synced_price) == synced_values


# The task and the command.


def test_task_logs_only_counts(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(LOG_STORY)
    world.add_price()
    monkeypatch.setattr(tasks, "build_payment_adapter", lambda _settings: world.stripe)

    with caplog.at_level(logging.INFO, logger="app"):
        tasks.create_missing_stripe_prices.apply(throw=True)

    summary = [record for record in caplog.records if record.name.startswith("app.")][
        -1
    ]
    assert summary.getMessage() == "Missing Stripe prices were handled"
    assert {
        name: vars(summary).get(name)
        for name in (
            "synced_count",
            "failed_count",
            "temporary_problem_count",
            "stop_reason",
        )
    } == {
        "synced_count": 1,
        "failed_count": 0,
        "temporary_problem_count": 0,
        "stop_reason": None,
    }


def test_task_does_nothing_when_payments_are_off(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price()

    # The test settings have no key, so the real function gives no adapter.
    with caplog.at_level(logging.DEBUG, logger="app"):
        tasks.create_missing_stripe_prices.apply(throw=True)

    assert [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name.startswith("app.")
    ] == [(logging.INFO, "No Stripe price was created: payments are off")]
    assert world.read(saved_price) == PENDING_VALUES


def test_task_has_time_to_end_by_itself() -> None:
    allure.dynamic.story(PRICE_STORY)

    assert (
        tasks.CREATE_MISSING_STRIPE_PRICES_TIMEOUT_SECONDS
        < tasks.CREATE_MISSING_STRIPE_PRICES_TIME_LIMIT_SECONDS
    )


def _use_command_settings(
    monkeypatch: pytest.MonkeyPatch, world: World, adapter: FakePaymentAdapter | None
) -> None:
    # Without this the command would write into the local database.
    settings = load_settings().model_copy(update={"database_url": world.database_url})
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.integrations.payment.stripe_payment.create_payment_adapter",
        lambda _settings: adapter,
    )
    # The setup of the log would stay for the other tests.
    monkeypatch.setattr(
        "app.core.logging.configure_logging", lambda *_args, **_kwargs: None
    )


def test_command_creates_the_prices_and_prints_only_counts(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PRICE_STORY)
    saved_price = world.add_price("failed")
    _use_command_settings(monkeypatch, world, world.stripe)

    first_exit_code = command_line.main(["create_missing_stripe_prices"])
    values_without_retry = world.read(saved_price)
    second_exit_code = command_line.main(
        ["create_missing_stripe_prices", "--retry-failed"]
    )

    assert (first_exit_code, second_exit_code) == (0, 0)
    assert values_without_retry == FAILED_VALUES
    assert world.read(saved_price) == _build_synced_values(saved_price)
    assert capsys.readouterr().out.splitlines() == [
        "Prices that Stripe knows now: 0. Refused: 0. Waiting for the next run: 0.",
        "Failed prices that get a new chance: 1.",
        "Prices that Stripe knows now: 1. Refused: 0. Waiting for the next run: 0.",
    ]


def test_command_reports_a_stopped_run(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PRICE_STORY)
    world.add_price()
    world.stripe.problems["create_product"] = [PaymentAccountRefusedError("Invented.")]
    _use_command_settings(monkeypatch, world, world.stripe)

    exit_code = command_line.main(["create_missing_stripe_prices"])

    assert exit_code == 1
    assert "The run stopped early: account_refused." in capsys.readouterr().err


def test_command_makes_no_call_when_payments_are_off(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PRICE_STORY)
    _use_command_settings(monkeypatch, world, None)

    exit_code = command_line.main(["create_missing_stripe_prices"])

    assert exit_code == 1
    assert capsys.readouterr().err == (
        "Payments are off: STRIPE_SECRET_KEY is not set.\n"
    )


def test_command_names_only_the_wrong_setting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PRICE_STORY)

    def refuse_settings() -> None:
        raise InvalidSettingsError("STRIPE_SECRET_KEY")

    monkeypatch.setattr("app.core.config.get_settings", refuse_settings)

    exit_code = command_line.main(["create_missing_stripe_prices"])

    assert exit_code == 1
    assert capsys.readouterr().err == "Cannot read the settings: STRIPE_SECRET_KEY\n"
