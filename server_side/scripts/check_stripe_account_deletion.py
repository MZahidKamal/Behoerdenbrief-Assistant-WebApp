"""Check in the sandbox of Stripe that a deleted account stops paying (T-338).

Run it from the repository root, inside the container of the server, as written in
`scripts/check_stripe_sandbox.py`:

    python -m scripts.check_stripe_account_deletion

It needs no person, no listener and no webhook secret. Three invented accounts run at
the same time:

- card: a renewal has failed, so one invoice is open. A second subscription has an
  unfinished first payment. After the end, a test clock lets 21 days pass, and nobody
  may try to take the money again.
- bank: an open payment page, and a first direct debit that is on its way and works.
- bank fails: the same, but the bank refuses the direct debit.

The real code of the job looks at these three accounts only, never at another deleted
account of the local database. A direct debit of the sandbox needs up to seven
minutes, so the check needs about the same time.

What stays: three rows in `users` with the state `purged`, without an address and
without a name, and their subscriptions and invoices. Nobody can delete these rows.
The customers and the test clock at Stripe are deleted at the end.
"""

import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Final, Protocol
from uuid import UUID, uuid4

import stripe
from pydantic import SecretStr
from sqlalchemy import update

from app.core.config import InvalidSettingsError, Settings, get_settings
from app.core.database import create_database_engine, create_session_factory
from app.core.exceptions import AppException
from app.core.identity_data_retention import IdentityDataRetention
from app.core.logging import configure_logging
from app.features.billing import payment_end_service, payment_state_service
from app.features.billing.constants import InvoiceStatus, SubscriptionStatus
from app.features.billing.payment_page_service import PayingUser
from app.features.users import repository as users_repository
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.payment.base import (
    NewCheckoutSession,
    PaymentAdapter,
    PaymentProviderError,
)
from app.integrations.payment.stripe_payment import (
    PLAN_PRICE_ID_METADATA_NAME,
    STRIPE_API_VERSION,
    USER_ID_METADATA_NAME,
)
from scripts.check_stripe_payments import (
    FAILING_CARD,
    GOOD_CARD,
    TIME_AFTER_A_PERIOD,
    CheckedPrice,
    LocalRows,
    SimulatedClock,
)
from scripts.check_stripe_sandbox import (
    INVENTED_ADDRESS_ENDING,
    CheckStoppedError,
    build_adapter,
)

# Test data of Stripe. The bank works on both direct debits for some minutes.
UNFINISHED_CARD: Final = "pm_card_authenticationRequired"
GOOD_BANK_ACCOUNT: Final = "DE08370400440532013003"
FAILING_BANK_ACCOUNT: Final = "DE78370400440532013004"

TIME_FOR_MORE_TRIES: Final = timedelta(days=21)
CLOCK_WAIT_SECONDS: Final = 180.0
BANK_WAIT_SECONDS: Final = 10 * 60.0
PAUSE_SECONDS: Final = 2.0

ENDED_STATUSES: Final = frozenset({"canceled", "incomplete_expired"})


async def _pause() -> None:
    await asyncio.sleep(PAUSE_SECONDS)


@dataclass(frozen=True, kw_only=True)
class StateAtStripe:
    """What one customer has at Stripe now. It holds no id.

    Attributes:
        subscription_statuses: The state of every subscription, sorted.
        open_page_count: How many payment pages are open.
        payment_method_count: How many payment methods are saved.
        invoices: The state and the number of tries of every invoice, sorted.
    """

    subscription_statuses: tuple[str, ...]
    open_page_count: int
    payment_method_count: int
    invoices: tuple[tuple[str, int], ...]


class EndingSandbox(Protocol):
    """One customer of the sandbox with something to end."""

    async def start_with_card(
        self, user: PayingUser, price: CheckedPrice, now: datetime
    ) -> str:
        """Create a customer with a test clock and a paid subscription."""
        ...

    async def let_the_renewal_fail(
        self, user_id: UUID, price: CheckedPrice, moment: datetime
    ) -> None:
        """Let a month pass whose payment fails, and add an unfinished payment."""
        ...

    async def start_with_bank_account(
        self, user: PayingUser, price: CheckedPrice, bank_account: str
    ) -> str:
        """Create a customer whose first direct debit is on its way."""
        ...

    async def let_time_pass(self, moment: datetime) -> None:
        """Move the test clock and wait until Stripe has done its work."""
        ...

    async def wait_for_the_bank(self) -> None:
        """Wait until no payment is on its way any more."""
        ...

    async def read_state(self) -> StateAtStripe:
        """Read what the customer has now."""
        ...

    async def remove(self) -> None:
        """Delete the customer, and the test clock when there is one."""
        ...


class StripeEndingSandbox:
    """The real `EndingSandbox`. Only this script uses these calls.

    Args:
        secret_key: The checked key of the test mode.
    """

    def __init__(self, secret_key: SecretStr) -> None:
        self._api = stripe.StripeClient(
            secret_key.get_secret_value(), stripe_version=STRIPE_API_VERSION
        ).v1
        self._clock_id = ""
        self._customer_id = ""
        self._subscription_id = ""

    async def start_with_card(
        self, user: PayingUser, price: CheckedPrice, now: datetime
    ) -> str:
        """Create a customer with a test clock and a paid subscription."""
        clock = await self._api.test_helpers.test_clocks.create_async(
            {"frozen_time": int(now.timestamp()), "name": "account deletion check"}
        )
        self._clock_id = clock.id
        customer = await self._api.customers.create_async(
            {
                "email": user.email_address or "",
                "metadata": {USER_ID_METADATA_NAME: str(user.user_id)},
                "test_clock": clock.id,
            }
        )
        self._customer_id = customer.id
        await self._subscribe(user.user_id, price, await self._attach(GOOD_CARD))
        return customer.id

    async def let_the_renewal_fail(
        self, user_id: UUID, price: CheckedPrice, moment: datetime
    ) -> None:
        """Let a month pass whose payment fails, and add an unfinished payment."""
        await self._api.subscriptions.update_async(
            self._subscription_id,
            {"default_payment_method": await self._attach(FAILING_CARD)},
        )
        await self.let_time_pass(moment)
        await self._subscribe(user_id, price, await self._attach(UNFINISHED_CARD))

    async def start_with_bank_account(
        self, user: PayingUser, price: CheckedPrice, bank_account: str
    ) -> str:
        """Create a customer whose first direct debit is on its way."""
        customer = await self._api.customers.create_async(
            {
                "email": user.email_address or "",
                "metadata": {USER_ID_METADATA_NAME: str(user.user_id)},
            }
        )
        self._customer_id = customer.id
        payment_method = await self._api.payment_methods.create_async(
            {
                "type": "sepa_debit",
                "sepa_debit": {"iban": bank_account},
                "billing_details": {
                    "name": "Invented Person",
                    "email": user.email_address or "",
                },
            }
        )
        # The invented permission for the direct debit. 192.0.2.1 belongs to nobody.
        await self._api.setup_intents.create_async(
            {
                "customer": customer.id,
                "payment_method": payment_method.id,
                "confirm": True,
                "automatic_payment_methods": {
                    "enabled": True,
                    "allow_redirects": "never",
                },
                "usage": "off_session",
                "mandate_data": {
                    "customer_acceptance": {
                        "type": "online",
                        "online": {
                            "ip_address": "192.0.2.1",
                            "user_agent": "invented",
                        },
                    }
                },
            }
        )
        await self._subscribe(user.user_id, price, payment_method.id)
        return customer.id

    async def let_time_pass(self, moment: datetime) -> None:
        """Move the test clock and wait until Stripe has done its work."""
        clocks = self._api.test_helpers.test_clocks
        await clocks.advance_async(
            self._clock_id, {"frozen_time": int(moment.timestamp())}
        )
        try:
            async with asyncio.timeout(CLOCK_WAIT_SECONDS):
                while (await clocks.retrieve_async(self._clock_id)).status != "ready":
                    await _pause()
        except TimeoutError:
            raise CheckStoppedError("The test clock was not ready in time.") from None

    async def wait_for_the_bank(self) -> None:
        """Wait until no payment is on its way any more."""
        try:
            async with asyncio.timeout(BANK_WAIT_SECONDS):
                while await self._is_on_its_way():
                    await _pause()
        except TimeoutError:
            raise CheckStoppedError("The bank was not ready in time.") from None

    async def read_state(self) -> StateAtStripe:
        """Read what the customer has now."""
        customer_id = self._customer_id
        subscriptions = await self._api.subscriptions.list_async(
            {"customer": customer_id, "status": "all"}
        )
        sessions = await self._api.checkout.sessions.list_async(
            {"customer": customer_id, "status": "open"}
        )
        payment_methods = await self._api.customers.payment_methods.list_async(
            customer_id
        )
        invoices = await self._api.invoices.list_async({"customer": customer_id})
        return StateAtStripe(
            subscription_statuses=tuple(
                sorted(subscription.status for subscription in subscriptions.data)
            ),
            open_page_count=len(sessions.data),
            payment_method_count=len(payment_methods.data),
            invoices=tuple(
                sorted(
                    (str(invoice.status), invoice.attempt_count)
                    for invoice in invoices.data
                )
            ),
        )

    async def remove(self) -> None:
        """Delete the customer, and the test clock when there is one."""
        if self._clock_id:
            # Stripe deletes the customers of a clock together with it.
            await self._api.test_helpers.test_clocks.delete_async(self._clock_id)
        elif self._customer_id:
            await self._api.customers.delete_async(self._customer_id)

    async def _subscribe(
        self, user_id: UUID, price: CheckedPrice, payment_method_id: str
    ) -> None:
        subscription = await self._api.subscriptions.create_async(
            {
                "customer": self._customer_id,
                "items": [{"price": price.provider_price_id}],
                "default_payment_method": payment_method_id,
                "payment_behavior": "allow_incomplete",
                "metadata": {
                    USER_ID_METADATA_NAME: str(user_id),
                    PLAN_PRICE_ID_METADATA_NAME: str(price.plan_price_id),
                },
            }
        )
        self._subscription_id = subscription.id

    async def _attach(self, card: str) -> str:
        payment_method = await self._api.payment_methods.attach_async(
            card, {"customer": self._customer_id}
        )
        return payment_method.id

    async def _is_on_its_way(self) -> bool:
        payments = await self._api.payment_intents.list_async(
            {"customer": self._customer_id}
        )
        return any(payment.status == "processing" for payment in payments.data)


@dataclass(frozen=True, kw_only=True)
class InventedAccounts(LocalRows):
    """The local rows of the invented accounts."""

    async def add_account(self, now: datetime) -> PayingUser:
        """Save an active account with invented values."""
        user_id = uuid4()
        email_address = f"payment-end-{user_id.hex}{INVENTED_ADDRESS_ENDING}"
        async with self.session_factory.begin() as session:
            session.add(
                User(
                    id=user_id,
                    email=email_address,
                    first_name_encrypted=b"invented",
                    last_name_encrypted=b"invented",
                    date_of_birth_encrypted=b"invented",
                    identity_hash=user_id.hex * 2,
                    account_status=AccountStatus.ACTIVE,
                    disclaimer_accepted_at=now,
                    privacy_terms_accepted_at=now,
                )
            )
        return PayingUser(
            user_id=user_id, email_address=email_address, stripe_customer_id=None
        )

    async def delete_account(self, user_id: UUID, now: datetime) -> date:
        """Delete the account like the app, and give the last day of its identity."""
        last_day = self.identity_data_retention.find_last_day(
            deleted_at=now, newest_invoice_issued_at=None
        )
        async with self.session_factory.begin() as session:
            await users_repository.set_account_deleted(
                session, user_id, now, identity_data_retained_until=last_day
            )
            # There is no login, so the other job has nothing to do.
            await users_repository.set_login_disabled(session, user_id, now)
        return last_day

    async def read_account(self, user_id: UUID) -> User:
        """Read the row of an account."""
        async with self.session_factory() as session:
            return await session.get_one(User, user_id)

    async def purge_account(self, user_id: UUID) -> None:
        """Leave only an empty row, so that no job ever finds it again."""
        async with self.session_factory.begin() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(
                    account_status=AccountStatus.PURGED,
                    email=None,
                    first_name_encrypted=None,
                    last_name_encrypted=None,
                    date_of_birth_encrypted=None,
                    identity_hash=None,
                    stripe_customer_id=None,
                    payment_state_saved_at=None,
                    payment_end_next_attempt_at=None,
                )
            )


@dataclass
class AccountCheck:
    """One invented account from its first payment to the end of everything."""

    name: str
    accounts: InventedAccounts
    sandbox: EndingSandbox
    clock: SimulatedClock
    is_good: bool = True

    async def run_with_card(self) -> bool:
        """Delete an account with an open invoice and an unfinished payment.

        Returns:
            Whether every answer is yes.
        """
        price = await self.accounts.find_price()
        user = await self.accounts.add_account(self.clock.moment)
        try:
            customer_id = await self.sandbox.start_with_card(
                user, price, self.clock.moment
            )
            await self.accounts.set_customer(user.user_id, customer_id)
            await self._save_our_rows(user.user_id)
            subscription = await self.accounts.read_newest_subscription(user.user_id)
            if subscription is None:
                raise CheckStoppedError("The paid subscription was not saved.")
            self.clock.moment = subscription.current_period_end + TIME_AFTER_A_PERIOD
            await self.sandbox.let_the_renewal_fail(
                user.user_id, price, self.clock.moment
            )
            await self._save_our_rows(user.user_id)
            before = await self._show_state("before the deletion")
            self._print(
                "a failed and an unfinished subscription are there",
                before.subscription_statuses == ("incomplete", "past_due"),
            )

            await self._delete_and_look(user.user_id)
            after = await self._show_state("after the first look")
            self._check_everything_has_ended(after)
            self._print(
                "the invoice is still open at Stripe and in our rows",
                _count_open(after) == 1
                and await self.accounts.count_invoices(user.user_id, InvoiceStatus.OPEN)
                == 1,
            )
            await self._check_second_look(
                user.user_id, payment_end_service.WAITING_TIME
            )

            await self.sandbox.let_time_pass(self.clock.moment + TIME_FOR_MORE_TRIES)
            later = await self._show_state("21 days later")
            self._print(
                "nobody tried to take the money again", later.invoices == after.invoices
            )
        finally:
            await self._clean_up(user.user_id)
        return self.is_good

    async def run_with_bank_account(
        self, bank_account: str, expected_invoice_status: InvoiceStatus
    ) -> bool:
        """Delete an account while its first direct debit is on its way.

        Args:
            bank_account: The invented bank account.
            expected_invoice_status: The state after the answer of the bank.

        Returns:
            Whether every answer is yes.
        """
        price = await self.accounts.find_price()
        user = await self.accounts.add_account(self.clock.moment)
        try:
            customer_id = await self.sandbox.start_with_bank_account(
                user, price, bank_account
            )
            await self.accounts.set_customer(user.user_id, customer_id)
            await self.accounts.payment_adapter.create_checkout_session(
                NewCheckoutSession(
                    user_id=user.user_id,
                    customer_id=customer_id,
                    plan_price_id=price.plan_price_id,
                    provider_price_id=price.provider_price_id,
                    previous_session_id=None,
                    return_url="https://app.example.test/subscription",
                )
            )
            before = await self._show_state("before the deletion")
            self._print("a payment page is open", before.open_page_count == 1)

            # Our rows do not know this subscription yet.
            first_last_day = await self._delete_and_look(user.user_id)
            after = await self._show_state("after the first look")
            self._print(
                "the subscription and the page have ended",
                set(after.subscription_statuses) <= ENDED_STATUSES
                and after.open_page_count == 0,
            )
            self._print(
                "the bank account waits for the payment on its way",
                after.payment_method_count == 1,
            )
            account = await self.accounts.read_account(user.user_id)
            self._print(
                "the identity data stays longer because of the invoice",
                account.identity_data_retained_until is not None
                and account.identity_data_retained_until > first_last_day,
            )

            await self.sandbox.wait_for_the_bank()
            self.clock.moment += payment_end_service.WAIT_FOR_PAYMENT
            await self._look(user.user_id)
            later = await self._show_state("after the answer of the bank")
            self._check_everything_has_ended(later)
            self._print(
                f"our invoice is {expected_invoice_status.value}, after one try",
                later.invoices == ((expected_invoice_status.value, 1),)
                and await self.accounts.count_invoices(
                    user.user_id, expected_invoice_status
                )
                == 1,
            )
            await self._check_second_look(user.user_id, payment_end_service.SHORT_WAIT)
        finally:
            await self._clean_up(user.user_id)
        return self.is_good

    async def _save_our_rows(self, user_id: UUID) -> None:
        await payment_state_service.repair_user(
            self.accounts.session_factory,
            self.accounts.payment_adapter,
            user_id,
            identity_data_retention=self.accounts.identity_data_retention,
            clock=self.clock,
        )

    async def _look(self, user_id: UUID) -> None:
        await payment_end_service.end_payments_of_account(
            self.accounts.session_factory,
            self.accounts.payment_adapter,
            user_id,
            identity_data_retention=self.accounts.identity_data_retention,
            clock=self.clock,
        )

    async def _delete_and_look(self, user_id: UUID) -> date:
        last_day = await self.accounts.delete_account(user_id, self.clock.moment)
        await self._look(user_id)
        subscription = await self.accounts.read_newest_subscription(user_id)
        self._print(
            "our subscription is canceled",
            subscription is not None
            and subscription.subscription_status == SubscriptionStatus.CANCELED,
        )
        account = await self.accounts.read_account(user_id)
        self._print(
            "the first look does not close the account",
            account.payments_ended_at is None,
        )
        return last_day

    async def _check_second_look(self, user_id: UUID, wait: timedelta) -> None:
        self.clock.moment += wait
        await self._look(user_id)
        account = await self.accounts.read_account(user_id)
        self._print(
            "a later look finds nothing and closes the account",
            account.payments_ended_at == self.clock.moment,
        )

    def _check_everything_has_ended(self, state: StateAtStripe) -> None:
        self._print(
            "every subscription has ended and no payment method is left",
            set(state.subscription_statuses) <= ENDED_STATUSES
            and state.payment_method_count == 0,
        )

    async def _show_state(self, step: str) -> StateAtStripe:
        state = await self.sandbox.read_state()
        invoices = ", ".join(
            f"{status} after {attempt_count} tries"
            for status, attempt_count in state.invoices
        )
        print(
            f"[{self.name}] {step} | subscriptions: "
            f"{', '.join(state.subscription_statuses)} | open pages: "
            f"{state.open_page_count} | payment methods: "
            f"{state.payment_method_count} | invoices: {invoices}",
            flush=True,
        )
        return state

    async def _clean_up(self, user_id: UUID) -> None:
        try:
            await self.accounts.purge_account(user_id)
        finally:
            await self.sandbox.remove()
        print(f"[{self.name}] clean-up: the customer at Stripe is deleted", flush=True)

    def _print(self, question: str, answer: bool) -> None:
        print(f"[{self.name}] {question}: {'yes' if answer else 'NO'}", flush=True)
        self.is_good = self.is_good and answer


def _count_open(state: StateAtStripe) -> int:
    return sum(status == InvoiceStatus.OPEN for status, _ in state.invoices)


async def check_all(
    accounts: InventedAccounts, sandboxes: tuple[EndingSandbox, ...], now: datetime
) -> bool:
    """Run the three accounts at the same time.

    Args:
        accounts: The local database.
        sandboxes: One sandbox customer for each account.
        now: The start of all clocks.

    Returns:
        Whether every answer is yes.
    """
    card, bank, failing_bank = (
        AccountCheck(name, accounts, sandbox, SimulatedClock(now))
        for name, sandbox in zip(("card", "bank", "bank fails"), sandboxes, strict=True)
    )
    # Every account does its clean-up, also when another one has a problem.
    results = await asyncio.gather(
        card.run_with_card(),
        bank.run_with_bank_account(GOOD_BANK_ACCOUNT, InvoiceStatus.PAID),
        failing_bank.run_with_bank_account(FAILING_BANK_ACCOUNT, InvoiceStatus.OPEN),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, BaseException):
            raise result
    return all(results)


async def _run(settings: Settings, payment_adapter: PaymentAdapter) -> bool:
    secret_key = settings.stripe_secret_key
    if secret_key is None:
        raise CheckStoppedError("Payments are off: STRIPE_SECRET_KEY is not set.")
    engine = create_database_engine(settings.database_url)
    try:
        return await check_all(
            InventedAccounts(
                session_factory=create_session_factory(engine),
                payment_adapter=payment_adapter,
                identity_data_retention=IdentityDataRetention.from_settings(settings),
            ),
            tuple(StripeEndingSandbox(secret_key) for _ in range(3)),
            datetime.now(UTC).replace(microsecond=0),
        )
    finally:
        await engine.dispose()


def main() -> int:
    """Check the settings, run the check and print the result.

    Returns:
        0 when every answer is yes, otherwise 1.
    """
    try:
        settings = get_settings()
        payment_adapter = build_adapter(settings)
        configure_logging(settings, log_stream=sys.stderr)
        is_good = asyncio.run(_run(settings, payment_adapter))
    except InvalidSettingsError as error:
        print(f"Cannot read the settings: {error}", file=sys.stderr)
        return 1
    except CheckStoppedError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    except AppException as error:
        print(f"Stopped: the app answers {error.code}.", file=sys.stderr)
        return 1
    except PaymentProviderError as error:
        print(f"Stopped: {error} Code: {error.error_code or 'none'}.", file=sys.stderr)
        return 1
    except stripe.StripeError as error:
        # The text of Stripe can hold an id or a part of the key.
        print(
            f"Stopped: Stripe answers {type(error).__name__}. "
            f"Code: {error.code or 'none'}.",
            file=sys.stderr,
        )
        return 1
    print("Result: everything is good." if is_good else "Result: NOT good.")
    return 0 if is_good else 1


if __name__ == "__main__":
    sys.exit(main())
