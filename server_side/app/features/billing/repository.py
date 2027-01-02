"""Database queries of the `billing` feature (ARCHITECTURE §5)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, select, text, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing.constants import (
    ACCESS_AFTER_FAILED_PAYMENT,
    Currency,
    LimitScope,
    PlanType,
    StripeSyncStatus,
    SubscriptionStatus,
)
from app.features.billing.models import Plan, PlanPrice, Subscription


@dataclass(frozen=True, kw_only=True)
class SubscriptionWithFailedPayment:
    """The part of a subscription that says how long a failed payment is no problem.

    Attributes:
        past_due_since: When the failed payment began. `None` without a failed
            payment, and also when no payment was ever successful.
    """

    past_due_since: datetime | None

    @property
    def access_ends_at(self) -> datetime | None:
        """Give the end of the full access after a failed payment.

        Returns:
            The moment, or `None` when `past_due_since` is empty.
        """
        if self.past_due_since is None:
            return None
        return self.past_due_since + ACCESS_AFTER_FAILED_PAYMENT


@dataclass(frozen=True, kw_only=True)
class SubscriptionWithPlan(SubscriptionWithFailedPayment):
    """One subscription of a user, with its plan and its own price.

    The price is the one that the user pays, also when the plan has a newer
    price now. The trial has none.
    """

    id: UUID
    plan_id: UUID
    plan_name: str
    is_trial: bool
    subscription_status: str
    current_period_end: datetime
    canceled_at: datetime | None
    payment_method_type: str | None
    price_amount_cents: int | None
    currency: str | None
    transaction_limit: int
    limit_scope: str
    chat_message_limit_per_letter: int


@dataclass(frozen=True, kw_only=True)
class UserSubscription(SubscriptionWithFailedPayment):
    """Only the values that decide which subscription of a user counts."""

    id: UUID
    user_id: UUID
    is_trial: bool
    subscription_status: str
    current_period_end: datetime


@dataclass(frozen=True, kw_only=True)
class OfferedPlan:
    """One plan that a user can subscribe to, with its current price."""

    id: UUID
    display_name: str
    price_amount_cents: int
    currency: str
    transaction_limit: int
    limit_scope: str
    chat_message_limit_per_letter: int


@dataclass(frozen=True)
class OfferedPrice:
    """The current price of an offered plan, for us and for Stripe."""

    id: UUID
    stripe_price_id: str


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


async def find_active_trial_plan(database_session: AsyncSession) -> Plan | None:
    """Find the trial plan that new users get.

    Args:
        database_session: The session to read with.

    Returns:
        The plan, or `None`. A unique index allows only one.
    """
    plan: Plan | None = await database_session.scalar(
        select(Plan).where(Plan.plan_type == PlanType.TRIAL, Plan.is_active)
    )
    return plan


async def user_has_subscription(database_session: AsyncSession, user_id: UUID) -> bool:
    """Tell whether a user has any subscription row, in any status.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        `True` for a trial or a paid row, also when it has ended.
    """
    has_subscription = await database_session.scalar(
        select(exists().where(Subscription.user_id == user_id))
    )
    return bool(has_subscription)


async def list_subscriptions_with_plan(
    database_session: AsyncSession, user_id: UUID
) -> list[SubscriptionWithPlan]:
    """Read all subscriptions of a user, in any status, with their plans.

    The service decides which one counts, so the rule is only there.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The trial and the paid rows, in no fixed order.
    """
    rows = await database_session.execute(
        select(
            Subscription.id,
            Subscription.plan_id,
            Plan.display_name.label("plan_name"),
            Subscription.is_trial,
            Subscription.subscription_status,
            Subscription.current_period_end,
            Subscription.canceled_at,
            Subscription.past_due_since,
            Subscription.payment_method_type,
            PlanPrice.price_amount_cents,
            PlanPrice.currency,
            Plan.transaction_limit,
            Plan.limit_scope,
            Plan.chat_message_limit_per_letter,
        )
        .join(Plan, Plan.id == Subscription.plan_id)
        # An outer join, because the trial has no price.
        .outerjoin(PlanPrice, PlanPrice.id == Subscription.plan_price_id)
        .where(Subscription.user_id == user_id)
    )
    return [SubscriptionWithPlan(**row) for row in rows.mappings()]


async def list_subscriptions_of_users(
    database_session: AsyncSession, user_ids: Sequence[UUID]
) -> list[UserSubscription]:
    """Read all subscriptions of several users, in any status, with one query.

    Args:
        database_session: The session to read with.
        user_ids: The accounts.

    Returns:
        The trial and the paid rows, in no fixed order.
    """
    rows = await database_session.execute(
        select(
            Subscription.id,
            Subscription.user_id,
            Subscription.is_trial,
            Subscription.subscription_status,
            Subscription.current_period_end,
            Subscription.past_due_since,
        ).where(Subscription.user_id.in_(user_ids))
    )
    return [UserSubscription(**row) for row in rows.mappings()]


async def list_offered_plans(database_session: AsyncSession) -> list[OfferedPlan]:
    """Read the plans that a user can subscribe to now (DATA_MODEL §5).

    Args:
        database_session: The session to read with.

    Returns:
        The active paid plans whose current price Stripe knows. The cheapest
        plan is first, then the order is by name and by id.
    """
    rows = await database_session.execute(
        select(
            Plan.id,
            Plan.display_name,
            PlanPrice.price_amount_cents,
            PlanPrice.currency,
            Plan.transaction_limit,
            Plan.limit_scope,
            Plan.chat_message_limit_per_letter,
        )
        .join(PlanPrice, PlanPrice.plan_id == Plan.id)
        .where(
            Plan.is_active,
            Plan.plan_type == PlanType.PAID,
            PlanPrice.is_current,
            PlanPrice.stripe_sync_status == StripeSyncStatus.SYNCED,
        )
        .order_by(PlanPrice.price_amount_cents, Plan.display_name, Plan.id)
    )
    return [OfferedPlan(**row) for row in rows.mappings()]


async def find_offered_price(
    database_session: AsyncSession, plan_id: UUID
) -> OfferedPrice | None:
    """Find the price for a new subscription to one plan.

    Args:
        database_session: The session to read with.
        plan_id: The plan that the user has chosen.

    Returns:
        The current price, or `None` when `list_offered_plans` would not show
        this plan.
    """
    row = (
        await database_session.execute(
            select(PlanPrice.id, PlanPrice.stripe_price_id)
            .join(Plan, Plan.id == PlanPrice.plan_id)
            .where(
                Plan.id == plan_id,
                Plan.is_active,
                Plan.plan_type == PlanType.PAID,
                PlanPrice.is_current,
                PlanPrice.stripe_sync_status == StripeSyncStatus.SYNCED,
                # A CHECK says the same. Here it is for the type of the result.
                PlanPrice.stripe_price_id.is_not(None),
            )
        )
    ).one_or_none()
    return None if row is None else OfferedPrice(row.id, row.stripe_price_id)


async def create_trial_if_missing(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    plan_id: UUID,
    started_at: datetime,
    ends_at: datetime,
) -> bool:
    """Save the trial of a user, unless the user already has one.

    When another transaction saves a trial of this user at the same moment,
    this statement waits for it. Then it does nothing, without an error, and
    the session stays usable. The caller commits.

    Args:
        database_session: The session to insert with.
        user_id: The account.
        plan_id: The active trial plan.
        started_at: The start of the trial, in UTC.
        ends_at: The end of the trial, in UTC.

    Returns:
        `True` when the trial was saved.
    """
    new_subscription_id = await database_session.scalar(
        postgresql_insert(Subscription)
        .values(
            user_id=user_id,
            plan_id=plan_id,
            is_trial=True,
            subscription_status=SubscriptionStatus.TRIALING,
            current_period_start=started_at,
            current_period_end=ends_at,
        )
        # Only the index "one trial per user". Every other broken rule is an
        # error.
        .on_conflict_do_nothing(
            index_elements=[Subscription.user_id], index_where=text("is_trial")
        )
        .returning(Subscription.id)
    )
    return new_subscription_id is not None


async def expire_trials_that_ended(
    database_session: AsyncSession, now: datetime
) -> int:
    """Set every running trial whose end is reached to `expired`.

    It is one statement and never touches a paid row. The caller commits.

    Args:
        database_session: The session to write with.
        now: The current time. A trial that ends exactly now has ended.

    Returns:
        The number of changed trials.
    """
    expired_ids = await database_session.scalars(
        update(Subscription)
        .where(
            Subscription.is_trial,
            Subscription.subscription_status == SubscriptionStatus.TRIALING,
            Subscription.current_period_end <= now,
        )
        .values(subscription_status=SubscriptionStatus.EXPIRED)
        .returning(Subscription.id)
        .execution_options(synchronize_session=False)
    )
    return len(expired_ids.all())
