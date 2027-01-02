"""Tests of the script that checks the end of payments in the sandbox (T-338).

The database is the TestDB with committed rows. Stripe is a fake in memory.
"""

from collections.abc import Callable
from datetime import datetime
from functools import partial

import allure
import pytest
import stripe
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import InvalidSettingsError
from app.features.billing.exceptions import PlanNotAvailableError
from app.features.billing.payment_page_service import PayingUser
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.payment.base import PaymentRequestRefusedError
from scripts import check_stripe_account_deletion as script
from scripts.check_stripe_account_deletion import (
    FAILING_BANK_ACCOUNT,
    InventedAccounts,
    StateAtStripe,
    check_all,
)
from scripts.check_stripe_payments import CheckedPrice
from scripts.check_stripe_sandbox import CheckStoppedError
from tests.support.payment_end import (
    add_deleted_customer,
    add_running_subscription,
    read_end_columns,
)
from tests.support.payment_state import (
    RETENTION,
    PaymentState,
    SavedCustomer,
    build_payment_state,
)

pytestmark = [allure.feature("billing"), allure.story("PRD H-05")]


class FakeSandbox:
    """One customer in the fake of Stripe.

    Args:
        state: The parts of the test.
        number: Makes the ids of this customer.
        tries_later: How often Stripe tries again after the end.
    """

    def __init__(self, state: PaymentState, number: int, tries_later: int = 0) -> None:
        self.state = state
        self.number = number
        self.customer_id = f"cus_check{number}"
        self.tries_later = tries_later
        self.attempt_count = 1
        self.is_removed = False
        self.bank_account = ""
        self.customer: SavedCustomer | None = None

    def _start(self, user: PayingUser, price: CheckedPrice) -> SavedCustomer:
        self.customer = SavedCustomer(
            user_id=user.user_id,
            customer_id=self.customer_id,
            plan_id=price.plan_id,
            plan_price_id=price.plan_price_id,
            provider_price_id=price.provider_price_id,
        )
        stripe_fake = self.state.stripe
        stripe_fake.customer_user_ids[self.customer_id] = user.user_id
        stripe_fake.payment_method_ids[self.customer_id] = [f"pm_{self.number}"]
        add_running_subscription(
            self.state, self.customer, subscription_id=f"sub_{self.number}"
        )
        return self.customer

    def _set_invoice(self, customer: SavedCustomer, name: str, status: str) -> None:
        self.state.set_invoice(
            customer, status, f"in_{name}{self.number}", f"sub_{self.number}"
        )

    async def start_with_card(
        self, user: PayingUser, price: CheckedPrice, now: datetime
    ) -> str:
        """Let the customer pay with a card."""
        del now
        self._set_invoice(self._start(user, price), "first", "paid")
        return self.customer_id

    async def let_the_renewal_fail(
        self, user_id: object, price: CheckedPrice, moment: datetime
    ) -> None:
        """Let a renewal fail, and add an unfinished payment."""
        del user_id, price, moment
        assert self.customer is not None
        self.state.stripe.running_subscriptions[self.customer_id] = []
        add_running_subscription(
            self.state, self.customer, "past_due", f"sub_{self.number}"
        )
        add_running_subscription(
            self.state, self.customer, "incomplete", f"sub_second{self.number}"
        )
        self._set_invoice(self.customer, "second", "open")

    async def start_with_bank_account(
        self, user: PayingUser, price: CheckedPrice, bank_account: str
    ) -> str:
        """Put a direct debit on its way."""
        self.bank_account = bank_account
        self._set_invoice(self._start(user, price), "first", "open")
        self.state.stripe.customers_with_payment_on_its_way.add(self.customer_id)
        return self.customer_id

    async def let_time_pass(self, moment: datetime) -> None:
        """Let Stripe try again, when the test wants it."""
        del moment
        self.attempt_count += self.tries_later

    async def wait_for_the_bank(self) -> None:
        """Let the bank answer."""
        assert self.customer is not None
        self.state.stripe.customers_with_payment_on_its_way.remove(self.customer_id)
        if self.bank_account != FAILING_BANK_ACCOUNT:
            self._set_invoice(self.customer, "first", "paid")

    async def read_state(self) -> StateAtStripe:
        """Read the fake of Stripe."""
        stripe_fake = self.state.stripe
        return StateAtStripe(
            subscription_statuses=tuple(
                sorted(
                    subscription.status
                    for subscription in stripe_fake.subscriptions[self.customer_id]
                )
            ),
            open_page_count=sum(
                session.status == "open"
                for session in stripe_fake.sessions.get(self.customer_id, [])
            ),
            payment_method_count=len(stripe_fake.payment_method_ids[self.customer_id]),
            invoices=tuple(
                sorted(
                    (invoice.status, self.attempt_count)
                    for invoice in stripe_fake.invoices[self.customer_id]
                )
            ),
        )

    async def remove(self) -> None:
        """Remember the clean-up."""
        self.is_removed = True


@pytest.fixture
def state(test_database_session: AsyncSession) -> PaymentState:
    """Give the parts of a test on the emptied TestDB."""
    return build_payment_state(
        async_sessionmaker(test_database_session.bind, expire_on_commit=False)
    )


async def _check(state: PaymentState, sandboxes: tuple[FakeSandbox, ...]) -> bool:
    return await check_all(
        InventedAccounts(
            session_factory=state.session_factory,
            payment_adapter=state.stripe,
            identity_data_retention=RETENTION,
        ),
        sandboxes,
        state.clock.now(),
    )


async def _read_invented_users(state: PaymentState) -> list[User]:
    async with state.session_factory() as session:
        users = await session.scalars(
            select(User).where(User.stripe_customer_id.is_(None))
        )
        return list(users)


async def test_good_run_answers_every_question_with_yes(
    state: PaymentState, capsys: pytest.CaptureFixture[str]
) -> None:
    # It has the offered plan, and it is another deleted account.
    other_customer = await add_deleted_customer(state, "cus_other")
    add_running_subscription(state, other_customer, subscription_id="sub_other")
    sandboxes = tuple(FakeSandbox(state, number) for number in range(3))

    assert await _check(state, sandboxes) is True

    output = capsys.readouterr().out
    # Seven for the card and nine for each bank account.
    assert output.count(": yes\n") == 25
    assert ": NO\n" not in output
    assert all(sandbox.is_removed for sandbox in sandboxes)
    # The check never works on another account.
    assert ("cancel_subscription", "sub_other") not in state.stripe.changes
    assert await read_end_columns(state, other_customer.user_id) == (None, None)
    # No id, no address and no link is printed.
    users = await _read_invented_users(state)
    assert len(users) == 3
    for private_text in ["cus_", "sub_", "in_", "pm_", "@", "https://"]:
        assert private_text not in output
    for user in users:
        assert str(user.id) not in output
        assert (user.account_status, user.email, user.identity_hash) == (
            AccountStatus.PURGED,
            None,
            None,
        )


async def test_later_try_to_take_the_money_is_found(
    state: PaymentState, capsys: pytest.CaptureFixture[str]
) -> None:
    await add_deleted_customer(state, "cus_other")
    sandboxes = tuple(FakeSandbox(state, number, tries_later=1) for number in range(3))

    assert await _check(state, sandboxes) is False

    output = capsys.readouterr().out
    assert "[card] nobody tried to take the money again: NO\n" in output
    assert output.count(": NO\n") == 1


async def test_problem_of_one_account_still_cleans_up_all(
    state: PaymentState,
) -> None:
    await add_deleted_customer(state, "cus_other")
    sandboxes = tuple(FakeSandbox(state, number) for number in range(3))
    state.stripe.problems["create_checkout_session"] = [
        PaymentRequestRefusedError("Invented.")
    ]

    with pytest.raises(PaymentRequestRefusedError):
        await _check(state, sandboxes)

    assert all(sandbox.is_removed for sandbox in sandboxes)
    assert {user.account_status for user in await _read_invented_users(state)} == {
        AccountStatus.PURGED
    }


@pytest.mark.parametrize(
    ("build_error", "text"),
    [
        (lambda: InvalidSettingsError("invented"), "Cannot read the settings"),
        (lambda: CheckStoppedError("No plan."), "Stopped: No plan."),
        (PlanNotAvailableError, "Stopped: the app answers plan_not_available."),
        (lambda: PaymentRequestRefusedError("Refused."), "Stopped: Refused."),
        (
            partial(stripe.InvalidRequestError, "secret text", "x", code="bad"),
            "Stopped: Stripe answers InvalidRequestError. Code: bad.",
        ),
    ],
    ids=["settings", "stopped", "app", "provider", "stripe"],
)
def test_problem_gives_one_line_and_the_code_1(
    build_error: Callable[[], Exception],
    text: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail() -> None:
        raise build_error()

    monkeypatch.setattr(script, "get_settings", fail)

    assert script.main() == 1

    output = capsys.readouterr()
    assert output.out == ""
    assert text in output.err
    assert "secret text" not in output.err
