"""A customer of Stripe with rows in the TestDB, for tests of the payment state."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.identity_data_retention import IdentityDataRetention
from app.features.billing import payment_state_service
from app.features.billing import service as billing_service
from app.features.billing.models import Invoice, StripeEvent, Subscription
from app.features.users.models import User
from app.integrations.payment.base import (
    PaymentEvent,
    ProviderInvoice,
    ProviderSubscription,
)
from app.integrations.payment.fake import FakePaymentAdapter
from tests.factories.billing import build_plan_price
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush, add_new_plan
from tests.support.manual_clock import ManualClock

RETENTION = IdentityDataRetention(years_after_invoice=8, days_after_deletion=90)
INVOICE_PAGE_URL = "https://invoice.stripe.com/i/acct_1/test_link"


@dataclass(frozen=True, kw_only=True)
class SavedCustomer:
    """A user with a customer number, and a paid plan with its price."""

    user_id: UUID
    customer_id: str
    plan_id: UUID
    plan_price_id: UUID
    provider_price_id: str


@dataclass
class PaymentState:
    """The fake of Stripe, the TestDB and one clock."""

    session_factory: async_sessionmaker[AsyncSession]
    stripe: FakePaymentAdapter
    clock: ManualClock

    async def add_customer(
        self, customer_id: str = "cus_invented1", **user_values: object
    ) -> SavedCustomer:
        """Save a user with a customer number, a paid plan and its price."""
        async with self.session_factory.begin() as session:
            user = build_user(stripe_customer_id=customer_id, **user_values)
            await add_and_flush(session, user)
            plan = await add_new_plan(session)
            price = build_plan_price(plan.id, "synced")
            await add_and_flush(session, price)
            assert price.stripe_price_id is not None
            return SavedCustomer(
                user_id=user.id,
                customer_id=customer_id,
                plan_id=plan.id,
                plan_price_id=price.id,
                provider_price_id=price.stripe_price_id,
            )

    def set_subscription(
        self,
        customer: SavedCustomer,
        status: str = "active",
        subscription_id: str = "sub_1",
        **changes: object,
    ) -> ProviderSubscription:
        """Let Stripe have this subscription. An older one with this id goes."""
        now = self.clock.now()
        subscription = replace(
            ProviderSubscription(
                subscription_id=subscription_id,
                status=status,
                user_id=customer.user_id,
                plan_price_id=customer.plan_price_id,
                provider_price_id=customer.provider_price_id,
                period_start=now - timedelta(days=1),
                period_end=now + timedelta(days=29),
                canceled_at=None,
                payment_method_type="visa",
            ),
            **changes,  # type: ignore[arg-type]
        )
        others = self.stripe.subscriptions.get(customer.customer_id, [])
        self.stripe.subscriptions[customer.customer_id] = [
            subscription,
            *(other for other in others if other.subscription_id != subscription_id),
        ]
        return subscription

    def set_invoice(
        self,
        customer: SavedCustomer,
        status: str = "paid",
        invoice_id: str = "in_1",
        subscription_id: str | None = "sub_1",
        **changes: object,
    ) -> ProviderInvoice:
        """Let Stripe have this invoice. An older one with this id goes."""
        now = self.clock.now()
        invoice = replace(
            ProviderInvoice(
                invoice_id=invoice_id,
                subscription_id=subscription_id,
                status=status,
                number=f"R-{invoice_id}",
                total_cents=999,
                currency="EUR",
                page_url=INVOICE_PAGE_URL,
                pdf_url=INVOICE_PAGE_URL + "/pdf",
                issued_at=now,
                paid_at=now if status == "paid" else None,
            ),
            **changes,  # type: ignore[arg-type]
        )
        others = self.stripe.invoices.get(customer.customer_id, [])
        self.stripe.invoices[customer.customer_id] = [
            invoice,
            *(other for other in others if other.invoice_id != invoice_id),
        ]
        return invoice

    async def process_event(
        self, customer_id: str | None = "cus_invented1", event_id: str = "evt_1"
    ) -> None:
        """Do the work of one event."""
        await payment_state_service.process_event(
            self.session_factory,
            self.stripe,
            PaymentEvent(
                event_id=event_id,
                event_type="customer.subscription.updated",
                customer_id=customer_id,
            ),
            identity_data_retention=RETENTION,
            clock=self.clock,
        )

    async def repair_user(self, user_id: UUID) -> None:
        """Compare one user with Stripe, without an event."""
        await payment_state_service.repair_user(
            self.session_factory,
            self.stripe,
            user_id,
            identity_data_retention=RETENTION,
            clock=self.clock,
        )

    async def repair_due_users(self) -> tuple[int, int]:
        """Run the hourly repair, and give the checked and the failed count."""
        result = await payment_state_service.repair_due_users(
            self.session_factory,
            self.stripe,
            identity_data_retention=RETENTION,
            clock=self.clock,
        )
        return result.checked_count, result.failed_count

    async def read_subscriptions(self) -> dict[str | None, Subscription]:
        """Read all rows of `subscriptions`. A trial has the key `None`."""
        async with self.session_factory() as session:
            rows = (await session.execute(select(Subscription))).scalars()
            return {row.stripe_subscription_id: row for row in rows}

    async def read_invoices(self) -> dict[str, Invoice]:
        """Read all rows of `invoices`."""
        async with self.session_factory() as session:
            rows = (await session.execute(select(Invoice))).scalars()
            return {row.stripe_invoice_id: row for row in rows}

    async def read_event_ids(self) -> set[str]:
        """Read the ids of all processed events."""
        async with self.session_factory() as session:
            return set((await session.execute(select(StripeEvent.id))).scalars())

    async def read_user(self, user_id: UUID) -> User:
        """Read one account."""
        async with self.session_factory() as session:
            return await session.get_one(User, user_id)

    async def has_access(self, user_id: UUID) -> bool:
        """Ask the one rule of the app whether the user may use it now."""
        async with self.session_factory() as session:
            return (
                await billing_service.get_current_subscription(
                    session, user_id, self.clock.now()
                )
                is not None
            )


def build_payment_state(
    session_factory: async_sessionmaker[AsyncSession],
) -> PaymentState:
    """Build the parts of a test. The clock starts at the real time.

    Postgres sets the time of a save itself, so an invented day would not fit.

    Args:
        session_factory: The factory for the TestDB.

    Returns:
        The parts.
    """
    return PaymentState(
        session_factory=session_factory,
        stripe=FakePaymentAdapter(),
        clock=ManualClock(datetime.now(UTC)),
    )
