"""Task tests: the sandbox check of the payments, with a fake of Stripe (T-310).

The real run needs the sandbox and the developer. Here the same steps run against a
fake customer, so a mistake in the script itself shows up before.
"""

import sys
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import UUID

import allure
import pytest
import stripe
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.features.billing.payment_page_service import PayingUser
from scripts import check_stripe_payments
from scripts.check_stripe_payments import (
    FAILING_CARD,
    FollowedPayments,
    LocalRows,
    SimulatedClock,
    pay_by_hand,
)
from scripts.check_stripe_sandbox import CheckStoppedError
from tests.factories.billing import build_plan_price
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush, add_new_plan
from tests.support.payment_state import (
    RETENTION,
    PaymentState,
    SavedCustomer,
    build_payment_state,
)

pytestmark = [allure.feature("billing"), allure.story("ARCHITECTURE §7.6")]

CUSTOMER_ID = "cus_of_the_clock"
MONTH = timedelta(days=30)


class FakeSandboxCustomer:
    """Does what Stripe does, in the memory of the fake adapter."""

    def __init__(self, state: PaymentState, clock: SimulatedClock) -> None:
        self.state = state
        self.clock = clock
        self.is_card_good = True
        self.ignores_failures = False
        self.owner: SavedCustomer | None = None
        self.paid_count = 0
        self.is_canceled = False
        self.is_removed = False

    async def start(self, user: PayingUser, now: datetime) -> str:
        """Remember nothing: the number is fixed."""
        assert now == self.clock.moment
        assert user.stripe_customer_id is None
        return CUSTOMER_ID

    async def subscribe(self, user_id: UUID, plan_price_id: UUID, price: str) -> None:
        """Start the first month."""
        self.owner = SavedCustomer(
            user_id=user_id,
            customer_id=CUSTOMER_ID,
            plan_id=plan_price_id,
            plan_price_id=plan_price_id,
            provider_price_id=price,
        )
        self._start_month(self.clock.moment)
        self._pay(self.clock.moment)

    async def use_card(self, card: str) -> None:
        """Remember whether the next payment works."""
        self.is_card_good = card != FAILING_CARD

    async def pay_open_invoice(self) -> None:
        """Pay the failed month."""
        self._pay(self.clock.moment)
        self._change(status="active")

    async def cancel_at_period_end(self) -> None:
        """Cancel to the end of the month."""
        self.is_canceled = True
        self._change(canceled_at=self.clock.moment)

    async def let_time_pass(self, moment: datetime) -> None:
        """End the month when it is over."""
        [subscription] = self.state.stripe.subscriptions[CUSTOMER_ID]
        period_end = subscription.period_end
        assert period_end is not None
        if moment < period_end:
            return
        if self.is_canceled:
            self._change(status="canceled")
            return
        self._start_month(period_end)
        if self.is_card_good or self.ignores_failures:
            self._pay(moment)
        else:
            self._change(status="past_due")

    async def remove(self) -> None:
        """Forget the customer, as Stripe does with its clock."""
        self.state.stripe.subscriptions.pop(CUSTOMER_ID, None)
        self.is_removed = True

    def _start_month(self, moment: datetime) -> None:
        assert self.owner is not None
        self.state.set_subscription(
            self.owner, period_start=moment, period_end=moment + MONTH
        )

    def _pay(self, moment: datetime) -> None:
        assert self.owner is not None
        self.paid_count += 1
        self.state.set_invoice(
            self.owner,
            invoice_id=f"in_{self.paid_count}",
            issued_at=moment,
            paid_at=moment,
        )

    def _change(self, **values: object) -> None:
        subscriptions = self.state.stripe.subscriptions[CUSTOMER_ID]
        subscriptions[0] = replace(subscriptions[0], **values)  # type: ignore[arg-type]


@pytest.fixture
def state(test_database_session: AsyncSession) -> PaymentState:
    """Give the parts of a test on the emptied TestDB."""
    return build_payment_state(
        async_sessionmaker(test_database_session.bind, expire_on_commit=False)
    )


@pytest.fixture
def rows(state: PaymentState) -> LocalRows:
    """Give the database part of the script."""
    return LocalRows(
        session_factory=state.session_factory,
        payment_adapter=state.stripe,
        identity_data_retention=RETENTION,
    )


async def _save_invented_user(state: PaymentState, **user_values: object) -> UUID:
    async with state.session_factory.begin() as session:
        user = build_user(account_status="active", **user_values)
        await add_and_flush(session, user)
        plan = await add_new_plan(session)
        await add_and_flush(session, build_plan_price(plan.id, "synced"))
        return user.id


async def test_followed_payments_are_good_and_leave_no_customer_number(
    state: PaymentState, rows: LocalRows, capsys: pytest.CaptureFixture[str]
) -> None:
    user_id = await _save_invented_user(state, email="invented@example.test")
    clock = SimulatedClock(state.clock.now())

    customer = FakeSandboxCustomer(state, clock)

    is_good = await FollowedPayments(rows=rows, customer=customer, clock=clock).run()

    output = capsys.readouterr().out
    assert is_good, output
    assert output.count(": yes") == 24
    assert "at Stripe: past_due | ours: past_due | access: full" in output
    assert "at Stripe: canceled | ours: canceled | access: none" in output
    assert customer.is_removed
    user = await state.read_user(user_id)
    assert (user.stripe_customer_id, user.payment_state_saved_at) == (None, None)
    for private_text in ("invented@example.test", CUSTOMER_ID, str(user_id), "http"):
        assert private_text not in output


async def test_error_in_the_middle_still_cleans_up(
    state: PaymentState, rows: LocalRows, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id = await _save_invented_user(state, email="invented@example.test")
    clock = SimulatedClock(state.clock.now())
    customer = FakeSandboxCustomer(state, clock)

    async def fail(_moment: datetime) -> None:
        raise CheckStoppedError("the clock stands still")

    monkeypatch.setattr(customer, "let_time_pass", fail)

    with pytest.raises(CheckStoppedError, match="stands still"):
        await FollowedPayments(rows=rows, customer=customer, clock=clock).run()

    assert customer.is_removed
    assert (await state.read_user(user_id)).stripe_customer_id is None


async def test_wrong_behaviour_of_stripe_is_seen(
    state: PaymentState, rows: LocalRows, capsys: pytest.CaptureFixture[str]
) -> None:
    await _save_invented_user(state, email="invented@example.test")
    clock = SimulatedClock(state.clock.now())
    customer = FakeSandboxCustomer(state, clock)
    customer.ignores_failures = True

    is_good = await FollowedPayments(rows=rows, customer=customer, clock=clock).run()

    assert not is_good
    assert "Failed: our state is past_due: NO" in capsys.readouterr().out


@pytest.mark.parametrize(
    "user_values",
    [
        {"email": "real-person@example.org"},
        {"email": "invented@example.test", "stripe_customer_id": "cus_old"},
    ],
)
async def test_only_a_free_invented_user_is_used(
    state: PaymentState, rows: LocalRows, user_values: dict[str, str]
) -> None:
    await _save_invented_user(state, **user_values)
    clock = SimulatedClock(state.clock.now())

    with pytest.raises(CheckStoppedError, match="No free invented active user"):
        await FollowedPayments(
            rows=rows, customer=FakeSandboxCustomer(state, clock), clock=clock
        ).run()


async def test_link_is_never_printed_outside_a_terminal(
    state: PaymentState, rows: LocalRows, capsys: pytest.CaptureFixture[str]
) -> None:
    await _save_invented_user(state, email="invented@example.test")

    with pytest.raises(CheckStoppedError, match="in a terminal"):
        await pay_by_hand(rows, stripe.StripeClient("sk_test_" + "x"), "https://a.test")

    assert capsys.readouterr().out == ""
    assert state.stripe.calls == []


async def test_three_payments_by_hand_are_followed(
    state: PaymentState,
    rows: LocalRows,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    user_id = await _save_invented_user(state, email="invented@example.test")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    price = await rows.find_price()
    round_number = 0

    async def pay_when_the_script_waits() -> None:
        # The person pays, and the worker saves it, while the script sleeps.
        nonlocal round_number
        round_number += 1
        customer_id = (await state.read_user(user_id)).stripe_customer_id
        assert customer_id is not None
        owner = SavedCustomer(
            user_id=user_id,
            customer_id=customer_id,
            plan_id=price.plan_id,
            plan_price_id=price.plan_price_id,
            provider_price_id=price.provider_price_id,
        )
        for session in state.stripe.list_open_sessions():
            await state.stripe.end_checkout_session(session.session_id)
        state.set_subscription(owner, subscription_id=f"sub_{round_number}")
        await state.process_event(customer_id, f"evt_{round_number}")

    async def end_all(_api: object, customer_id: str) -> None:
        subscriptions = state.stripe.subscriptions[customer_id]
        subscriptions[:] = [replace(item, status="canceled") for item in subscriptions]
        await state.process_event(customer_id, f"evt_end_{round_number}")

    monkeypatch.setattr(check_stripe_payments, "_pause", pay_when_the_script_waits)
    monkeypatch.setattr(check_stripe_payments, "end_running_subscriptions", end_all)

    is_good = await pay_by_hand(
        rows, stripe.StripeClient("sk_test_" + "x"), "https://app.test/subscription"
    )

    output = capsys.readouterr().out
    assert is_good, output
    assert output.count("https://checkout.stripe.com/") == 3
    assert output.count("access yes") == 3
    assert output.count("Ended again: yes") == 3


@pytest.mark.parametrize("arguments", [[], ["all"], ["follow", "pay"]])
def test_script_needs_the_name_of_one_part(
    arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert check_stripe_payments.main(arguments) == 1
    assert "follow | pay" in capsys.readouterr().err
