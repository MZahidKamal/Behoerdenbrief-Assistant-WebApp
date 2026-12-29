"""Database queries for the data export of the subscriptions (T-340).

No query reads an id or a link of Stripe. A link opens the invoice without a
login, and the export is not protected after its download.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.models import Invoice, Plan, PlanPrice, Subscription


@dataclass(frozen=True, kw_only=True)
class ExportedSubscription:
    """The trial or one paid subscription of a user, with its plan and price."""

    plan_name: str
    is_trial: bool
    subscription_status: str
    price_amount_cents: int | None
    currency: str | None
    payment_method_type: str | None
    current_period_start: datetime
    current_period_end: datetime
    canceled_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class ExportedInvoice:
    """One invoice of a user."""

    invoice_number: str | None
    amount_cents: int
    currency: str
    invoice_status: str
    issued_at: datetime | None
    paid_at: datetime | None


async def list_subscriptions(
    database_session: AsyncSession, user_id: UUID
) -> list[ExportedSubscription]:
    """Read the trial and all paid subscriptions of a user, the oldest first.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The subscriptions in any status.
    """
    rows = await database_session.execute(
        select(
            Plan.display_name.label("plan_name"),
            Subscription.is_trial,
            Subscription.subscription_status,
            PlanPrice.price_amount_cents,
            PlanPrice.currency,
            Subscription.payment_method_type,
            Subscription.current_period_start,
            Subscription.current_period_end,
            Subscription.canceled_at,
        )
        .join(Plan, Plan.id == Subscription.plan_id)
        # An outer join, because the trial has no price.
        .outerjoin(PlanPrice, PlanPrice.id == Subscription.plan_price_id)
        .where(Subscription.user_id == user_id)
        .order_by(Subscription.created_at, Subscription.id)
    )
    return [ExportedSubscription(**row) for row in rows.mappings()]


async def list_invoices(
    database_session: AsyncSession, user_id: UUID
) -> list[ExportedInvoice]:
    """Read all invoices of a user, the oldest first.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The invoices in any status.
    """
    rows = await database_session.execute(
        select(
            Invoice.invoice_number,
            Invoice.amount_cents,
            Invoice.currency,
            Invoice.invoice_status,
            Invoice.issued_at,
            Invoice.paid_at,
        )
        .where(Invoice.user_id == user_id)
        .order_by(Invoice.created_at, Invoice.id)
    )
    return [ExportedInvoice(**row) for row in rows.mappings()]
