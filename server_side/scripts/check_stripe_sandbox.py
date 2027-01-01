"""Run the real payment steps once in the sandbox of Stripe (T-302 to T-305).

Run it from the repository root, inside the container of the server. The address of
the database works only there, and the image holds only `app`, so the folder of the
scripts is copied first:

    docker compose exec -T server mkdir -p /tmp/payment
    docker compose cp server_side/scripts server:/tmp/payment/
    docker compose exec -T -e PYTHONPATH=/tmp/payment:/app \
        server python -m scripts.check_stripe_sandbox

It uses the same code as the app: the job for the prices, the payment page and the
portal. It needs the local database with a paid plan, and one invented active user
with an address at `example.test`. It pays nothing.

What it leaves: the product and the price, one customer with the invented address,
and their ids in the local database. The payment page is always ended.

It prints only our own words, counts, and yes or no: never an id, an address, a
link, a key or a text of Stripe. It accepts only a test key and only the
development environment.
"""

import asyncio
import sys
from dataclasses import dataclass, replace
from typing import Final
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import InvalidSettingsError, Settings, get_settings
from app.core.database import (
    DatabaseUnavailableError,
    create_database_engine,
    create_session_factory,
    open_database_connection,
)
from app.core.date_and_time import Clock, SystemClock
from app.core.exceptions import AppException
from app.core.logging import configure_logging
from app.features.billing import repository
from app.features.billing.constants import SubscriptionStatus
from app.features.billing.models import Subscription
from app.features.billing.payment_page_service import (
    PayingUser,
    open_checkout_page,
    open_portal_page,
)
from app.features.billing.stripe_price_service import create_missing_prices
from app.features.billing.subscription_page import build_subscription_page_url
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.integrations.payment.base import (
    CheckoutSession,
    CheckoutSessionStatus,
    PaymentAdapter,
    PaymentProviderError,
)
from app.integrations.payment.stripe_payment import create_payment_adapter

TEST_KEY_BEGINNINGS: Final = ("sk_test_", "rk_test_")
INVENTED_ADDRESS_ENDING: Final = "@example.test"

# The words that are printed for the kinds of payment. Every other kind is only
# counted.
PAYMENT_METHOD_WORDS: Final = {
    "card": "card",
    "paypal": "PayPal",
    "sepa_debit": "SEPA direct debit",
    "link": "Link",
}


class CheckStoppedError(Exception):
    """A step cannot run. The text is our own."""


@dataclass(frozen=True, kw_only=True)
class SandboxCheck:
    """Everything that the steps need.

    Attributes:
        session_factory: The local database.
        payment_adapter: Talks to the sandbox, or a fake in tests.
        return_url: Our subscription page.
        clock: The time of the app.
    """

    session_factory: async_sessionmaker[AsyncSession]
    payment_adapter: PaymentAdapter
    return_url: str
    clock: Clock

    async def run(self) -> bool:
        """Run all steps in order and print one line for each result.

        Returns:
            Whether every answer is yes.

        Raises:
            CheckStoppedError: The local database misses something.
        """
        await self._check_database()
        answers = [await self._check_prices()]
        paying_user = await self._find_invented_user()
        answers.append(await self._check_payment_page(paying_user))
        answers.append(await self._check_portal(paying_user))
        return all(answers)

    async def _check_database(self) -> None:
        try:
            async with self.session_factory() as session:
                await open_database_connection(session)
        except DatabaseUnavailableError:
            # The error itself can name the address of the database.
            raise CheckStoppedError(
                "The database cannot be reached. Run this check inside the container "
                "of the server."
            ) from None

    async def _check_prices(self) -> bool:
        first_run = await create_missing_prices(
            self.session_factory, self.payment_adapter
        )
        print(
            f"Prices, first run: {first_run.synced_count} created or found, "
            f"{first_run.failed_count} refused, "
            f"{first_run.temporary_problem_count} waiting."
        )
        second_run = await create_missing_prices(
            self.session_factory, self.payment_adapter
        )
        is_second_run_empty = second_run.synced_count == 0
        _print_answer("Second run creates nothing", is_second_run_empty)

        async with self.session_factory() as session:
            offered_plans = await repository.list_offered_plans(session)
            if not offered_plans:
                raise CheckStoppedError("No paid plan is ready in the local database.")
            plan = offered_plans[0]
            offered_price = await repository.find_offered_price(session, plan.id)
        if offered_price is None:
            raise CheckStoppedError("The plan was changed during the check.")
        # The second run makes no call, and the hourly job can have been faster than
        # the first one. So Stripe itself is asked what it has.
        price = await self.payment_adapter.find_price(offered_price.id)
        is_same_price = (
            price is not None and price.price_id == offered_price.stripe_price_id
        )
        _print_answer("Stripe knows the saved price", is_same_price)
        has_our_amount = price is not None and (
            price.amount_cents,
            price.currency,
        ) == (plan.price_amount_cents, plan.currency)
        _print_answer("The amount at Stripe is ours", has_our_amount)
        product_count, price_count = await self.payment_adapter.count_plan_copies(
            plan.id, offered_price.id
        )
        print(f"At Stripe for this plan: {product_count} product, {price_count} price.")
        is_created_once = (product_count, price_count) == (1, 1)
        _print_answer("Nothing was created twice", is_created_once)
        return (
            is_second_run_empty and is_same_price and has_our_amount and is_created_once
        )

    async def _find_invented_user(self) -> PayingUser:
        has_paid_subscription = exists().where(
            Subscription.user_id == User.id,
            Subscription.subscription_status.in_(
                (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)
            ),
        )
        async with self.session_factory() as session:
            user = await session.scalar(
                select(User)
                .where(
                    User.account_status == AccountStatus.ACTIVE,
                    User.email.endswith(INVENTED_ADDRESS_ENDING),
                    ~has_paid_subscription,
                )
                .order_by(User.created_at, User.id)
                .limit(1)
            )
        if user is None:
            raise CheckStoppedError("No invented active user without a paid plan.")
        return PayingUser(
            user_id=user.id,
            email_address=user.email,
            stripe_customer_id=user.stripe_customer_id,
        )

    async def _check_payment_page(self, paying_user: PayingUser) -> bool:
        async with self.session_factory() as session:
            plan = (await repository.list_offered_plans(session))[0]
        try:
            first_link = await self._open_checkout(paying_user, plan.id)
            _print_answer("Payment page opened", True)
            second_link = await self._open_checkout(paying_user, plan.id)
            is_same_page = first_link == second_link
            _print_answer("A second click gives the same page", is_same_page)
            open_sessions = await self._list_open_sessions(paying_user)
            is_only_page = len(open_sessions) == 1
            _print_answer("Exactly one page is open", is_only_page)
            for open_page in open_sessions:
                _print_payment_methods(open_page)
        finally:
            # Also after a problem: nobody may pay this page later.
            for open_page in await self._list_open_sessions(paying_user):
                await self.payment_adapter.end_checkout_session(open_page.session_id)
        is_ended = not await self._list_open_sessions(paying_user)
        _print_answer("Payment page ended", is_ended)
        return is_same_page and is_only_page and is_ended

    async def _check_portal(self, paying_user: PayingUser) -> bool:
        current_user = await self._read_again(paying_user)
        await open_portal_page(
            self.payment_adapter, current_user, return_url=self.return_url
        )
        _print_answer("Portal opened", True)
        return True

    async def _open_checkout(self, paying_user: PayingUser, plan_id: UUID) -> str:
        return await open_checkout_page(
            self.session_factory,
            self.payment_adapter,
            await self._read_again(paying_user),
            plan_id,
            return_url=self.return_url,
            clock=self.clock,
        )

    async def _list_open_sessions(
        self, paying_user: PayingUser
    ) -> list[CheckoutSession]:
        customer_id = (await self._read_again(paying_user)).stripe_customer_id
        if customer_id is None:
            return []
        return [
            session
            for session in await self.payment_adapter.list_checkout_sessions(
                customer_id
            )
            if session.status == CheckoutSessionStatus.OPEN
        ]

    async def _read_again(self, paying_user: PayingUser) -> PayingUser:
        # The first payment page saves the customer number.
        async with self.session_factory() as session:
            user = await session.get_one(User, paying_user.user_id)
        return replace(paying_user, stripe_customer_id=user.stripe_customer_id)


def _print_answer(question: str, answer: bool) -> None:
    print(f"{question}: {'yes' if answer else 'NO'}")


def _print_payment_methods(session: CheckoutSession) -> None:
    offered_methods = set(session.payment_method_types)
    for method, word in PAYMENT_METHOD_WORDS.items():
        _print_found(f"Offered on the page, {word}", method in offered_methods)
    other_count = len(offered_methods - PAYMENT_METHOD_WORDS.keys())
    print(f"Offered on the page, other kinds: {other_count}")


def _print_found(question: str, answer: bool) -> None:
    # Only information: a "no" here is not a failed check.
    print(f"{question}: {'yes' if answer else 'no'}")


def build_adapter(settings: Settings) -> PaymentAdapter:
    """Build the adapter, only for a test key and only for development.

    Args:
        settings: The settings of the app.

    Returns:
        The adapter for the sandbox.

    Raises:
        CheckStoppedError: The environment or the key is not allowed.
    """
    if settings.app_env != "development":
        raise CheckStoppedError("This check runs only in development.")
    secret_key = settings.stripe_secret_key
    payment_adapter = create_payment_adapter(settings)
    if secret_key is None or payment_adapter is None:
        raise CheckStoppedError("Payments are off: STRIPE_SECRET_KEY is not set.")
    # The settings check the same. Here it stands again, because the settings will
    # accept a live key one day, and this script never may.
    if not secret_key.get_secret_value().startswith(TEST_KEY_BEGINNINGS):
        raise CheckStoppedError("STRIPE_SECRET_KEY is not a test key.")
    return payment_adapter


async def _run(settings: Settings, payment_adapter: PaymentAdapter) -> bool:
    engine = create_database_engine(settings.database_url)
    try:
        return await SandboxCheck(
            session_factory=create_session_factory(engine),
            payment_adapter=payment_adapter,
            return_url=build_subscription_page_url(settings.frontend_base_url),
            clock=SystemClock(),
        ).run()
    finally:
        await engine.dispose()


def main() -> int:
    """Check the settings, run the steps and print the result.

    Returns:
        0 when every answer is yes, otherwise 1.
    """
    try:
        settings = get_settings()
        payment_adapter = build_adapter(settings)
        # The log lines of the app hold only short codes, never a private value.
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
    print("Result: everything is good." if is_good else "Result: NOT good.")
    return 0 if is_good else 1


if __name__ == "__main__":
    sys.exit(main())
