"""Database queries for the prices that Stripe must know (DATA_MODEL §3.8, §11)."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.constants import PlanType, StripeSyncStatus
from app.features.billing.models import Plan, PlanPrice


@dataclass(frozen=True, kw_only=True)
class PendingPrice:
    """One current price of a paid plan that Stripe does not know yet."""

    id: UUID
    plan_id: UUID
    plan_name: str
    stripe_product_id: str | None
    price_amount_cents: int
    currency: str


async def list_pending_prices(database_session: AsyncSession) -> list[PendingPrice]:
    """Read the current prices that wait for Stripe.

    An old price is left out: nobody can subscribe to it any more.

    Args:
        database_session: The session to read with.

    Returns:
        The prices, the oldest first. Also those of an inactive plan, so an
        admin can turn the plan on later.
    """
    rows = await database_session.execute(
        select(
            PlanPrice.id,
            PlanPrice.plan_id,
            Plan.display_name.label("plan_name"),
            Plan.stripe_product_id,
            PlanPrice.price_amount_cents,
            PlanPrice.currency,
        )
        .join(Plan, Plan.id == PlanPrice.plan_id)
        .where(
            PlanPrice.stripe_sync_status == StripeSyncStatus.PENDING,
            PlanPrice.is_current,
            Plan.plan_type == PlanType.PAID,
        )
        .order_by(PlanPrice.created_at, PlanPrice.id)
    )
    return [PendingPrice(**row) for row in rows.mappings()]


async def save_synced_price(
    database_session: AsyncSession,
    pending_price: PendingPrice,
    *,
    stripe_product_id: str,
    stripe_price_id: str,
) -> bool:
    """Save the ids of Stripe and set the price to `synced`. The caller commits.

    Args:
        database_session: The session to write with.
        pending_price: The price that Stripe knows now.
        stripe_product_id: The product at Stripe.
        stripe_price_id: The price at Stripe.

    Returns:
        `True` when this call has changed the price. `False` when another run was
        faster; then nothing changes.
    """
    changed_price_id = await database_session.scalar(
        update(PlanPrice)
        .where(
            PlanPrice.id == pending_price.id,
            PlanPrice.stripe_sync_status == StripeSyncStatus.PENDING,
        )
        .values(
            stripe_price_id=stripe_price_id,
            stripe_sync_status=StripeSyncStatus.SYNCED,
        )
        .returning(PlanPrice.id)
        .execution_options(synchronize_session=False)
    )
    if changed_price_id is None:
        return False
    await database_session.execute(
        update(Plan)
        .where(Plan.id == pending_price.plan_id, Plan.stripe_product_id.is_(None))
        .values(stripe_product_id=stripe_product_id)
        .execution_options(synchronize_session=False)
    )
    return True


async def set_price_failed(database_session: AsyncSession, plan_price_id: UUID) -> bool:
    """Set a price to `failed`, so no later run tries it. The caller commits.

    Args:
        database_session: The session to write with.
        plan_price_id: The price that Stripe refuses.

    Returns:
        `True` when this call has changed the price.
    """
    changed_price_id = await database_session.scalar(
        update(PlanPrice)
        .where(
            PlanPrice.id == plan_price_id,
            PlanPrice.stripe_sync_status == StripeSyncStatus.PENDING,
        )
        .values(stripe_sync_status=StripeSyncStatus.FAILED)
        .returning(PlanPrice.id)
        .execution_options(synchronize_session=False)
    )
    return changed_price_id is not None


async def set_failed_prices_pending(database_session: AsyncSession) -> int:
    """Give every `failed` current price a new chance. The caller commits.

    Args:
        database_session: The session to write with.

    Returns:
        The number of changed prices.
    """
    changed_price_ids = await database_session.scalars(
        update(PlanPrice)
        .where(
            PlanPrice.stripe_sync_status == StripeSyncStatus.FAILED,
            PlanPrice.is_current,
        )
        .values(stripe_sync_status=StripeSyncStatus.PENDING)
        .returning(PlanPrice.id)
        .execution_options(synchronize_session=False)
    )
    return len(changed_price_ids.all())
