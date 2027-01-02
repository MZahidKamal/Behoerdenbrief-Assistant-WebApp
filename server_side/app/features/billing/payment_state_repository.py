"""Database queries that make our rows equal to Stripe (ARCHITECTURE §7.6)."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, exists, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.constants import PlanType, SubscriptionStatus
from app.features.billing.models import (
    Invoice,
    Plan,
    PlanPrice,
    StripeEvent,
    Subscription,
)

# A subscription in one of these states can still take money.
RUNNING_PAID_STATUSES = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)


@dataclass(frozen=True, kw_only=True)
class PaidPrice:
    """A price of a paid plan, for us and for Stripe."""

    id: UUID
    plan_id: UUID
    stripe_price_id: str | None


async def is_event_processed(database_session: AsyncSession, event_id: str) -> bool:
    """Tell whether an event has changed our rows already.

    Args:
        database_session: The session to read with.
        event_id: The event at Stripe.

    Returns:
        `True` when its row exists.
    """
    is_processed = await database_session.scalar(
        select(exists().where(StripeEvent.id == event_id))
    )
    return bool(is_processed)


async def add_processed_event(
    database_session: AsyncSession,
    *,
    event_id: str,
    event_type: str,
    processed_at: datetime,
) -> bool:
    """Save that an event is done, in the transaction of its change.

    When another transaction saves the same event at this moment, this statement
    waits for it.

    Args:
        database_session: The session that also saves the change.
        event_id: The event at Stripe.
        event_type: The kind of the event.
        processed_at: The current time.

    Returns:
        `False` when the event was done already.
    """
    new_event_id = await database_session.scalar(
        postgresql_insert(StripeEvent)
        .values(id=event_id, event_type=event_type, processed_at=processed_at)
        .on_conflict_do_nothing(index_elements=[StripeEvent.id])
        .returning(StripeEvent.id)
    )
    return new_event_id is not None


async def find_paid_prices(
    database_session: AsyncSession, plan_price_ids: Collection[UUID]
) -> dict[UUID, PaidPrice]:
    """Find prices of paid plans, also old ones and those of inactive plans.

    Args:
        database_session: The session to read with.
        plan_price_ids: Our prices.

    Returns:
        The prices by their id. An unknown id is missing.
    """
    rows = await database_session.execute(
        select(PlanPrice.id, PlanPrice.plan_id, PlanPrice.stripe_price_id)
        .join(Plan, Plan.id == PlanPrice.plan_id)
        .where(PlanPrice.id.in_(plan_price_ids), Plan.plan_type == PlanType.PAID)
    )
    return {row["id"]: PaidPrice(**row) for row in rows.mappings()}


async def list_paid_subscription_rows(
    database_session: AsyncSession, user_id: UUID
) -> list[Subscription]:
    """Load the paid subscriptions of a user. The caller can change them.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account.

    Returns:
        The rows, in any status.
    """
    subscriptions = await database_session.scalars(
        select(Subscription).where(
            Subscription.user_id == user_id, Subscription.is_trial.is_(False)
        )
    )
    return list(subscriptions)


async def list_invoice_rows(
    database_session: AsyncSession, user_id: UUID
) -> list[Invoice]:
    """Load the invoices of a user. The caller can change them.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account.

    Returns:
        The rows, in any status.
    """
    invoices = await database_session.scalars(
        select(Invoice).where(Invoice.user_id == user_id)
    )
    return list(invoices)


async def expire_running_trial(database_session: AsyncSession, user_id: UUID) -> None:
    """End the trial of a user who pays now.

    Args:
        database_session: The session that also saves the paid subscription.
        user_id: The account.
    """
    await database_session.execute(
        update(Subscription)
        .where(
            Subscription.user_id == user_id,
            Subscription.is_trial,
            Subscription.subscription_status == SubscriptionStatus.TRIALING,
        )
        .values(subscription_status=SubscriptionStatus.EXPIRED)
        .execution_options(synchronize_session=False)
    )


def select_users_with_running_subscription() -> Select[UUID]:
    """Build the query for all accounts with a running paid subscription.

    Returns:
        The query. It gives the ids of the accounts.
    """
    return select(Subscription.user_id).where(
        Subscription.subscription_status.in_(RUNNING_PAID_STATUSES)
    )
