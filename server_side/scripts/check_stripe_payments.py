"""Check in the sandbox of Stripe that our rows follow a payment (T-307 to T-310).

Run it from the repository root, inside the container of the server, as written in
`scripts/check_stripe_sandbox.py`. It has two parts:

    python -m scripts.check_stripe_payments follow
    python -m scripts.check_stripe_payments pay

`follow` needs nobody. An invented user pays, the month ends, a payment fails twice,
the user pays again and cancels. A test clock of Stripe lets the months pass in
seconds. After each step the real code of the worker reads Stripe, and our rows must
fit. It needs no listener.

`pay` needs a person and a listener for the events. It opens one payment page after
the other and prints each link, but only when the output is a terminal. So no link
gets into a file or a log. The person pays with test data, and the script waits until
the webhook and the worker have saved the payment. Then it ends this subscription, so
that the next page can open.

Both use one invented active user with an address at `example.test` and the cheapest
offered plan. What stays: the rows of this user in the local database, which nobody
can delete. `follow` deletes its clock at the end, and Stripe deletes the customer and
the subscription with it, so the user loses the customer number again. `pay` ends its
subscriptions, but the customer stays at Stripe.

Stop the worker and the listener before `follow`: they would save the same customer
with the real time. Start the worker again after it.
"""

import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Protocol
from uuid import UUID

import stripe
from pydantic import SecretStr
from sqlalchemy import exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import InvalidSettingsError, Settings, get_settings
from app.core.database import create_database_engine, create_session_factory
from app.core.date_and_time import SystemClock
from app.core.exceptions import AppException
from app.core.identity_data_retention import IdentityDataRetention
from app.core.logging import configure_logging
from app.features.billing import payment_state_service, repository, service
from app.features.billing.constants import (
    ACCESS_AFTER_FAILED_PAYMENT,
    InvoiceStatus,
    SubscriptionStatus,
)
from app.features.billing.models import Invoice, StripeEvent, Subscription
from app.features.billing.payment_page_service import PayingUser, open_checkout_page
from app.features.billing.subscription_page import build_subscription_page_url
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.payment.base import PaymentAdapter, PaymentProviderError
from app.integrations.payment.stripe_payment import (
    PLAN_PRICE_ID_METADATA_NAME,
    STRIPE_API_VERSION,
    USER_ID_METADATA_NAME,
)
from scripts.check_stripe_sandbox import (
    INVENTED_ADDRESS_ENDING,
    CheckStoppedError,
    build_adapter,
)

# Test payment methods of Stripe. The second one can be saved, but every payment with
# it fails.
GOOD_CARD: Final = "pm_card_visa"
FAILING_CARD: Final = "pm_card_chargeCustomerFail"

# A new invoice stays a draft for about an hour before Stripe takes the money.
TIME_AFTER_A_PERIOD: Final = timedelta(hours=3)
TIME_TO_THE_NEXT_TRY: Final = timedelta(days=4)

CLOCK_WAIT_SECONDS: Final = 180.0
PAYMENT_WAIT_SECONDS: Final = 15 * 60.0
PAUSE_SECONDS: Final = 2.0

PAYMENTS_BY_HAND: Final = ("card", "SEPA direct debit", "PayPal")


async def _pause() -> None:
    await asyncio.sleep(PAUSE_SECONDS)


class SandboxCustomer(Protocol):
    """One customer of the sandbox whose months a test clock lets pass."""

    async def start(self, user: PayingUser, now: datetime) -> str:
        """Create the clock and the customer, and give the customer number."""
        ...

    async def subscribe(self, user_id: UUID, plan_price_id: UUID, price: str) -> None:
        """Start a monthly subscription that a good card pays at once."""
        ...

    async def use_card(self, card: str) -> None:
        """Use this test card for the next payments."""
        ...

    async def pay_open_invoice(self) -> None:
        """Pay the invoice whose payment failed."""
        ...

    async def cancel_at_period_end(self) -> None:
        """Cancel like a user in the portal."""
        ...

    async def let_time_pass(self, moment: datetime) -> None:
        """Move the clock forward and wait until Stripe has done its work."""
        ...

    async def remove(self) -> None:
        """Delete the clock, and with it the customer and the subscription."""
        ...


class StripeSandboxCustomer:
    """The real `SandboxCustomer`. Only this script uses these calls.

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

    async def start(self, user: PayingUser, now: datetime) -> str:
        """Create the clock and the customer, and give the customer number."""
        clock = await self._api.test_helpers.test_clocks.create_async(
            {"frozen_time": int(now.timestamp()), "name": "payment check"}
        )
        self._clock_id = clock.id
        customer = await self._api.customers.create_async(
            {
                # Every active user has one. Only the type does not know it.
                "email": user.email_address or "",
                "metadata": {USER_ID_METADATA_NAME: str(user.user_id)},
                "test_clock": clock.id,
            }
        )
        self._customer_id = customer.id
        return customer.id

    async def subscribe(self, user_id: UUID, plan_price_id: UUID, price: str) -> None:
        """Start a monthly subscription that a good card pays at once."""
        card_id = await self._attach(GOOD_CARD)
        subscription = await self._api.subscriptions.create_async(
            {
                "customer": self._customer_id,
                "items": [{"price": price}],
                "default_payment_method": card_id,
                "metadata": {
                    USER_ID_METADATA_NAME: str(user_id),
                    PLAN_PRICE_ID_METADATA_NAME: str(plan_price_id),
                },
            }
        )
        self._subscription_id = subscription.id

    async def use_card(self, card: str) -> None:
        """Use this test card for the next payments."""
        await self._api.subscriptions.update_async(
            self._subscription_id, {"default_payment_method": await self._attach(card)}
        )

    async def pay_open_invoice(self) -> None:
        """Pay the invoice whose payment failed."""
        invoices = await self._api.invoices.list_async(
            {"subscription": self._subscription_id, "status": "open"}
        )
        for invoice in invoices.data:
            await self._api.invoices.pay_async(str(invoice.id))

    async def cancel_at_period_end(self) -> None:
        """Cancel like a user in the portal."""
        await self._api.subscriptions.update_async(
            self._subscription_id, {"cancel_at_period_end": True}
        )

    async def let_time_pass(self, moment: datetime) -> None:
        """Move the clock forward and wait until Stripe has done its work."""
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

    async def remove(self) -> None:
        """Delete the clock, and with it the customer and the subscription."""
        if self._clock_id:
            await self._api.test_helpers.test_clocks.delete_async(self._clock_id)
            self._clock_id = ""

    async def _attach(self, card: str) -> str:
        payment_method = await self._api.payment_methods.attach_async(
            card, {"customer": self._customer_id}
        )
        return payment_method.id


class SimulatedClock:
    """The time of the app, which follows the test clock.

    Args:
        moment: The start.
    """

    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def now(self) -> datetime:
        """Return the time of the test clock."""
        return self.moment


@dataclass(frozen=True, kw_only=True)
class CheckedPrice:
    """The plan that the invented user pays for."""

    plan_id: UUID
    plan_price_id: UUID
    provider_price_id: str


@dataclass(frozen=True, kw_only=True)
class LocalRows:
    """The local database, for both parts.

    Attributes:
        session_factory: The database.
        payment_adapter: Talks to the sandbox, or a fake in tests.
        identity_data_retention: The periods of a deleted account.
    """

    session_factory: async_sessionmaker[AsyncSession]
    payment_adapter: PaymentAdapter
    identity_data_retention: IdentityDataRetention

    async def find_price(self) -> CheckedPrice:
        """Find the cheapest offered plan."""
        async with self.session_factory() as session:
            plans = await repository.list_offered_plans(session)
            if plans:
                price = await repository.find_offered_price(session, plans[0].id)
                if price is not None and price.stripe_price_id is not None:
                    return CheckedPrice(
                        plan_id=plans[0].id,
                        plan_price_id=price.id,
                        provider_price_id=price.stripe_price_id,
                    )
        raise CheckStoppedError(
            "No paid plan is ready. Run check_stripe_sandbox first."
        )

    async def find_invented_user(self, *, needs_no_customer: bool) -> PayingUser:
        """Find an invented active user without a running paid subscription."""
        has_running_subscription = exists().where(
            Subscription.user_id == User.id,
            Subscription.subscription_status.in_(
                (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)
            ),
        )
        statement = select(User).where(
            User.account_status == AccountStatus.ACTIVE,
            User.email.endswith(INVENTED_ADDRESS_ENDING),
            ~has_running_subscription,
        )
        if needs_no_customer:
            statement = statement.where(User.stripe_customer_id.is_(None))
        async with self.session_factory() as session:
            user = await session.scalar(
                statement.order_by(User.created_at, User.id).limit(1)
            )
        if user is None:
            raise CheckStoppedError("No free invented active user was found.")
        return PayingUser(
            user_id=user.id,
            email_address=user.email,
            stripe_customer_id=user.stripe_customer_id,
        )

    async def read_user(self, user_id: UUID) -> PayingUser:
        """Read the user again, because a payment page saves the customer number."""
        async with self.session_factory() as session:
            user = await session.get_one(User, user_id)
        return PayingUser(
            user_id=user.id,
            email_address=user.email,
            stripe_customer_id=user.stripe_customer_id,
        )

    async def set_customer(self, user_id: UUID, customer_id: str | None) -> None:
        """Save the customer number, or take it away again."""
        async with self.session_factory.begin() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(stripe_customer_id=customer_id, payment_state_saved_at=None)
            )

    async def read_newest_subscription(self, user_id: UUID) -> Subscription | None:
        """Read the paid subscription that was saved last."""
        async with self.session_factory() as session:
            return await session.scalar(
                select(Subscription)
                .where(Subscription.user_id == user_id, ~Subscription.is_trial)
                .order_by(Subscription.created_at.desc())
                .limit(1)
            )

    async def count_invoices(self, user_id: UUID, status: InvoiceStatus) -> int:
        """Count the invoices of the user in one state."""
        async with self.session_factory() as session:
            result = await session.execute(
                select(func.count(Invoice.id)).where(
                    Invoice.user_id == user_id, Invoice.invoice_status == status
                )
            )
            return result.scalar_one()

    async def count_events(self) -> int:
        """Count all processed events."""
        async with self.session_factory() as session:
            result = await session.execute(select(func.count(StripeEvent.id)))
            return result.scalar_one()

    async def has_access(self, user_id: UUID, now: datetime) -> bool:
        """Ask the one rule of the app."""
        async with self.session_factory() as session:
            current = await service.get_current_subscription(session, user_id, now)
        return current is not None


@dataclass
class FollowedPayments:
    """The part without a person: each step at Stripe, then our rows."""

    rows: LocalRows
    customer: SandboxCustomer
    clock: SimulatedClock
    customer_id: str = ""
    is_good: bool = True

    async def run(self) -> bool:
        """Run all steps in order and print one line for each answer.

        Returns:
            Whether every answer is yes.
        """
        price = await self.rows.find_price()
        user = await self.rows.find_invented_user(needs_no_customer=True)
        try:
            self.customer_id = await self.customer.start(user, self.clock.moment)
            await self.rows.set_customer(user.user_id, self.customer_id)
            await self._run_steps(user.user_id, price)
        finally:
            # This customer is deleted now. The hourly repair must not ask for it.
            await self.rows.set_customer(user.user_id, None)
            await self.customer.remove()
            print("Clean-up: the clock and its customer are deleted", flush=True)
        return self.is_good

    async def _run_steps(self, user_id: UUID, price: CheckedPrice) -> None:
        paid_before = await self.rows.count_invoices(user_id, InvoiceStatus.PAID)

        await self.customer.subscribe(
            user_id, price.plan_price_id, price.provider_price_id
        )
        first = await self._save(user_id)
        await self._check("Paid", user_id, SubscriptionStatus.ACTIVE, has_access=True)
        self._print("Paid: the type is a card", first.payment_method_type == "visa")
        await self._check_paid_invoices("Paid", user_id, paid_before + 1)

        await self._pass_until(first.current_period_end + TIME_AFTER_A_PERIOD)
        second = await self._save(user_id)
        await self._check(
            "Renewed", user_id, SubscriptionStatus.ACTIVE, has_access=True
        )
        self._print(
            "Renewed: the next period has started",
            second.current_period_start == first.current_period_end,
        )
        await self._check_paid_invoices("Renewed", user_id, paid_before + 2)

        await self.customer.use_card(FAILING_CARD)
        await self._pass_until(second.current_period_end + TIME_AFTER_A_PERIOD)
        failed = await self._save(user_id)
        await self._check(
            "Failed", user_id, SubscriptionStatus.PAST_DUE, has_access=True
        )
        await self._pass_until(self.clock.moment + TIME_TO_THE_NEXT_TRY)
        failed_again = await self._save(user_id)
        await self._check(
            "Failed again", user_id, SubscriptionStatus.PAST_DUE, has_access=True
        )
        self._print(
            "Failed again: the days did not start again",
            failed.past_due_since is not None
            and failed_again.past_due_since == failed.past_due_since,
        )
        after_the_days = (
            failed.past_due_since or self.clock.moment
        ) + ACCESS_AFTER_FAILED_PAYMENT
        self._print(
            "Failed: one second before the seven days end there is full access",
            await self.rows.has_access(user_id, after_the_days - timedelta(seconds=1)),
        )
        self._print(
            "Failed: after seven days there is no access",
            not await self.rows.has_access(user_id, after_the_days),
        )

        await self.customer.use_card(GOOD_CARD)
        await self.customer.pay_open_invoice()
        paid_again = await self._save(user_id)
        await self._check(
            "Paid again", user_id, SubscriptionStatus.ACTIVE, has_access=True
        )
        self._print(
            "Paid again: the failure is gone", paid_again.past_due_since is None
        )
        await self._check_paid_invoices("Paid again", user_id, paid_before + 3)

        await self.customer.cancel_at_period_end()
        canceled = await self._save(user_id)
        await self._check(
            "Canceled", user_id, SubscriptionStatus.ACTIVE, has_access=True
        )
        self._print("Canceled: the page can show it", canceled.canceled_at is not None)
        await self._pass_until(canceled.current_period_end + TIME_AFTER_A_PERIOD)
        await self._save(user_id)
        await self._check(
            "Ended", user_id, SubscriptionStatus.CANCELED, has_access=False
        )

    async def _pass_until(self, moment: datetime) -> None:
        await self.customer.let_time_pass(moment)
        self.clock.moment = moment

    async def _save(self, user_id: UUID) -> Subscription:
        await payment_state_service.repair_user(
            self.rows.session_factory,
            self.rows.payment_adapter,
            user_id,
            identity_data_retention=self.rows.identity_data_retention,
            clock=self.clock,
        )
        subscription = await self.rows.read_newest_subscription(user_id)
        if subscription is None:
            raise CheckStoppedError("The paid subscription was not saved.")
        return subscription

    async def _check(
        self, step: str, user_id: UUID, status: SubscriptionStatus, *, has_access: bool
    ) -> None:
        subscription = await self.rows.read_newest_subscription(user_id)
        our_status = None if subscription is None else subscription.subscription_status
        real_access = await self.rows.has_access(user_id, self.clock.moment)
        at_stripe = await self.rows.payment_adapter.list_subscriptions(self.customer_id)
        print(
            f"\n{step} ({self.clock.moment:%Y-%m-%d}) | at Stripe: "
            f"{', '.join(item.status for item in at_stripe)} | ours: {our_status} | "
            f"access: {'full' if real_access else 'none'}",
            flush=True,
        )
        self._print(f"{step}: our state is {status.value}", our_status == status)
        self._print(
            f"{step}: {'full access' if has_access else 'no access'}",
            real_access is has_access,
        )

    async def _check_paid_invoices(
        self, step: str, user_id: UUID, expected_count: int
    ) -> None:
        count = await self.rows.count_invoices(user_id, InvoiceStatus.PAID)
        self._print(f"{step}: one more paid invoice", count == expected_count)

    def _print(self, question: str, answer: bool) -> None:
        print(f"{question}: {'yes' if answer else 'NO'}", flush=True)
        self.is_good = self.is_good and answer


async def end_running_subscriptions(api: stripe.StripeClient, customer_id: str) -> None:
    """End every subscription of one sandbox customer at once.

    Args:
        api: The client with the checked test key.
        customer_id: The customer of the invented user.
    """
    subscriptions = await api.v1.subscriptions.list_async({"customer": customer_id})
    for subscription in subscriptions.data:
        await api.v1.subscriptions.cancel_async(subscription.id)


async def pay_by_hand(rows: LocalRows, api: stripe.StripeClient, page_url: str) -> bool:
    """Open one page after the other and wait for each payment of the person.

    Args:
        rows: The local database.
        api: Ends each subscription, so that the next page can open.
        page_url: Our subscription page.

    Returns:
        Whether the events have brought every payment into our rows.

    Raises:
        CheckStoppedError: The output is not a terminal, or nothing came in time.
    """
    if not sys.stdout.isatty():
        # A file or a log must never hold a link to a payment page.
        raise CheckStoppedError("Run this part in a terminal, without `-T`.")
    price = await rows.find_price()
    user = await rows.find_invented_user(needs_no_customer=False)
    for payment in PAYMENTS_BY_HAND:
        events_before = await rows.count_events()
        previous = await rows.read_newest_subscription(user.user_id)
        link = await open_checkout_page(
            rows.session_factory,
            rows.payment_adapter,
            await rows.read_user(user.user_id),
            price.plan_id,
            return_url=page_url,
            clock=SystemClock(),
        )
        print(f"\nPay now with: {payment}\n{link}\n", flush=True)
        saved = await _wait_for_subscription(
            rows,
            user.user_id,
            SubscriptionStatus.ACTIVE,
            not_this_id=None if previous is None else previous.id,
        )
        has_access = await rows.has_access(user.user_id, datetime.now(UTC))
        open_count = await rows.count_invoices(user.user_id, InvoiceStatus.OPEN)
        event_count = await rows.count_events() - events_before
        print(
            f"Saved by the events: {event_count} events, type "
            f"{saved.payment_method_type}, open invoices {open_count}, access "
            f"{'yes' if has_access else 'NO'}",
            flush=True,
        )
        customer_id = (await rows.read_user(user.user_id)).stripe_customer_id
        if customer_id is None or not has_access:
            return False
        await end_running_subscriptions(api, customer_id)
        await _wait_for_subscription(
            rows, user.user_id, SubscriptionStatus.CANCELED, not_this_id=None
        )
        print("Ended again: yes", flush=True)
    return True


async def _wait_for_subscription(
    rows: LocalRows,
    user_id: UUID,
    status: SubscriptionStatus,
    *,
    not_this_id: UUID | None,
) -> Subscription:
    # The script saves nothing itself here. Only the webhook and the worker do.
    try:
        async with asyncio.timeout(PAYMENT_WAIT_SECONDS):
            while True:
                subscription = await rows.read_newest_subscription(user_id)
                if (
                    subscription is not None
                    and subscription.id != not_this_id
                    and subscription.subscription_status == status
                ):
                    return subscription
                await _pause()
    except TimeoutError:
        raise CheckStoppedError(
            "No event has changed our rows in time. Is the listener running?"
        ) from None


async def _run(part: str, settings: Settings, payment_adapter: PaymentAdapter) -> bool:
    secret_key = settings.stripe_secret_key
    if secret_key is None:
        raise CheckStoppedError("Payments are off: STRIPE_SECRET_KEY is not set.")
    engine = create_database_engine(settings.database_url)
    rows = LocalRows(
        session_factory=create_session_factory(engine),
        payment_adapter=payment_adapter,
        identity_data_retention=IdentityDataRetention.from_settings(settings),
    )
    try:
        if part == "follow":
            return await FollowedPayments(
                rows=rows,
                customer=StripeSandboxCustomer(secret_key),
                clock=SimulatedClock(datetime.now(UTC).replace(microsecond=0)),
            ).run()
        if settings.stripe_webhook_secret is None:
            raise CheckStoppedError("STRIPE_WEBHOOK_SECRET is not set.")
        return await pay_by_hand(
            rows,
            stripe.StripeClient(
                secret_key.get_secret_value(), stripe_version=STRIPE_API_VERSION
            ),
            build_subscription_page_url(settings.frontend_base_url),
        )
    finally:
        await engine.dispose()


def main(arguments: list[str]) -> int:
    """Check the settings, run one part and print the result.

    Args:
        arguments: The name of the part.

    Returns:
        0 when every answer is yes, otherwise 1.
    """
    if arguments not in (["follow"], ["pay"]):
        print("Use: check_stripe_payments follow | pay", file=sys.stderr)
        return 1
    try:
        settings = get_settings()
        payment_adapter = build_adapter(settings)
        configure_logging(settings, log_stream=sys.stderr)
        is_good = asyncio.run(_run(arguments[0], settings, payment_adapter))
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
    sys.exit(main(sys.argv[1:]))
