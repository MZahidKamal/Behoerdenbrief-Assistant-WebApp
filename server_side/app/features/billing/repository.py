"""Database queries of the `billing` feature (ARCHITECTURE §5)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.constants import (
    Currency,
    LimitScope,
    PlanType,
    StripeSyncStatus,
)
from app.features.billing.models import Plan, PlanPrice


async def list_plan_names_by_type(
    database_session: AsyncSession, plan_type: PlanType
) -> list[str]:
    """Read the names of all plans of one type, active or not.

    Args:
        database_session: The session to read with.
        plan_type: Free trial or paid plan.

    Returns:
        The names, the oldest plan first. Empty when no such plan exists.
    """
    display_names = await database_session.scalars(
        select(Plan.display_name)
        .where(Plan.plan_type == plan_type)
        .order_by(Plan.created_at, Plan.id)
    )
    return list(display_names)


async def create_plan(
    database_session: AsyncSession,
    *,
    display_name: str,
    plan_type: PlanType,
    trial_duration_days: int | None,
    transaction_limit: int,
    limit_scope: LimitScope,
    chat_message_limit_per_letter: int,
    is_active: bool,
) -> Plan:
    """Save a new plan. The caller commits.

    Args:
        database_session: The session to insert with.
        display_name: The name, already trimmed.
        plan_type: Free trial or paid plan.
        trial_duration_days: The days of the trial, or `None` for a paid plan.
        transaction_limit: The transactions per calendar month.
        limit_scope: Whether the limit counts per authority or in total.
        chat_message_limit_per_letter: The messages a user can write per letter.
        is_active: Whether the plan is offered.

    Returns:
        The new plan.

    Raises:
        IntegrityError: A rule of the table fails, for example a second active
            trial plan.
    """
    plan = Plan(
        display_name=display_name,
        plan_type=plan_type,
        trial_duration_days=trial_duration_days,
        transaction_limit=transaction_limit,
        limit_scope=limit_scope,
        chat_message_limit_per_letter=chat_message_limit_per_letter,
        is_active=is_active,
    )
    database_session.add(plan)
    await database_session.flush()
    return plan


async def create_current_plan_price(
    database_session: AsyncSession,
    *,
    plan: Plan,
    price_amount_cents: int,
    currency: Currency,
) -> PlanPrice:
    """Save the current price of a plan that has none yet. The caller commits.

    The price is `pending`: the worker creates it in Stripe later, and only
    then the plan is offered (DATA_MODEL §5).

    Args:
        database_session: The session to insert with.
        plan: The saved plan.
        price_amount_cents: The price per month in cents.
        currency: The currency of the price.

    Returns:
        The new price.

    Raises:
        IntegrityError: A rule of the table fails, for example a second current
            price.
    """
    plan_price = PlanPrice(
        plan_id=plan.id,
        price_amount_cents=price_amount_cents,
        currency=currency,
        stripe_sync_status=StripeSyncStatus.PENDING,
        is_current=True,
    )
    database_session.add(plan_price)
    await database_session.flush()
    return plan_price
