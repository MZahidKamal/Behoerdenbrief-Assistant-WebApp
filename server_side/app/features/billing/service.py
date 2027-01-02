"""Plans, trials and subscriptions (ARCHITECTURE §7.6, §7.8)."""

import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import convert_to_utc
from app.features.billing import repository
from app.features.billing.constants import PlanType, SubscriptionStatus
from app.features.billing.models import Plan
from app.features.billing.repository import (
    OfferedPlan,
    SubscriptionWithPlan,
    UserSubscription,
)

logger = logging.getLogger(__name__)


class NoActiveTrialPlanError(Exception):
    """No trial can start, because no trial plan is active."""


async def start_trial_if_eligible(
    database_session: AsyncSession,
    user_id: UUID,
    *,
    previous_user_id: UUID | None,
    completed_at: datetime,
) -> None:
    """Start the free trial after the first profile completion (PRD A-09, B-01).

    The rules are in DATA_MODEL §5: once per account, never for a person with
    an earlier account, only with an active trial plan. Without a trial the
    profile change still succeeds.

    The caller commits, so the trial and the completed profile are saved
    together or not at all.

    Args:
        database_session: The session of the current request.
        user_id: The account whose profile was just completed.
        previous_user_id: The earlier account of the same person, or `None`.
            The caller gives it, because billing never reads the users table.
        completed_at: The time of the completion. The trial starts then.
    """
    if previous_user_id is not None:
        return
    if await repository.user_has_subscription(database_session, user_id):
        return
    trial_plan = await repository.find_active_trial_plan(database_session)
    if trial_plan is None:
        # No id: the command `start_missing_trials` finds these accounts.
        logger.warning("A user got no trial: no trial plan is active.")
        return
    await _start_trial(database_session, user_id, trial_plan, completed_at)


async def start_missing_trials(
    database_session: AsyncSession, user_ids: Sequence[UUID], now: datetime
) -> int:
    """Start a trial now for each user who has no subscription row yet.

    The caller commits.

    Args:
        database_session: The session to write with.
        user_ids: Accounts with a completed profile and without an earlier
            account. In a fixed order, so two runs never block each other.
        now: The current time. The trials start then.

    Returns:
        The number of started trials.

    Raises:
        NoActiveTrialPlanError: No trial plan is active. Nothing was changed.
    """
    trial_plan = await repository.find_active_trial_plan(database_session)
    if trial_plan is None:
        raise NoActiveTrialPlanError

    started_count = 0
    for user_id in user_ids:
        if await repository.user_has_subscription(database_session, user_id):
            continue
        if await _start_trial(database_session, user_id, trial_plan, now):
            started_count += 1
    return started_count


async def get_current_subscription(
    database_session: AsyncSession, user_id: UUID, now: datetime
) -> SubscriptionWithPlan | None:
    """Get the subscription that gives the user access and limits now.

    This is the only place with the rule for a usable account (DATA_MODEL §5).

    Args:
        database_session: The session to read with.
        user_id: The account.
        now: The current time, from the app clock.

    Returns:
        The usable subscription, or `None` for a read-only account. It can have a
        failed payment for some days. With several usable rows: a paid one before
        the trial, then an active one before one with a failed payment, then the
        one that ends last, then the one with the greatest id.
    """
    subscriptions = await repository.list_subscriptions_with_plan(
        database_session, user_id
    )
    return _choose_current_subscription(subscriptions, now)


async def get_shown_subscription_statuses(
    database_session: AsyncSession, user_ids: Sequence[UUID], now: datetime
) -> dict[UUID, SubscriptionStatus | None]:
    """Get the subscription status that an admin sees, for several users at once.

    It needs one query for all users. The first match counts:

    1. The usable subscription, by the rule of `get_current_subscription`.
    2. The one whose payment failed, by the rule of `get_past_due_subscription`.
    3. The one that ends last, then the one with the greatest id.

    Args:
        database_session: The session to read with.
        user_ids: The accounts.
        now: The current time, from the app clock.

    Returns:
        The status of each user; `None` for a user who never had a subscription.
        A trial whose time is over is `expired`, also before the hourly job.
    """
    subscriptions_by_user: dict[UUID, list[UserSubscription]] = defaultdict(list)
    for subscription in await repository.list_subscriptions_of_users(
        database_session, user_ids
    ):
        subscriptions_by_user[subscription.user_id].append(subscription)
    return {
        user_id: _choose_shown_status(subscriptions_by_user[user_id], now)
        for user_id in user_ids
    }


async def is_account_read_only(
    database_session: AsyncSession, user_id: UUID, now: datetime
) -> bool:
    """Tell whether the user can only read (API_DESIGN §2.2).

    Args:
        database_session: The session to read with.
        user_id: The account.
        now: The current time, from the app clock.

    Returns:
        `True` when no subscription of the user is usable now.
    """
    current_subscription = await get_current_subscription(
        database_session, user_id, now
    )
    return current_subscription is None


async def get_past_due_subscription(
    database_session: AsyncSession, user_id: UUID
) -> SubscriptionWithPlan | None:
    """Get the paid subscription whose payment the user must repair.

    Ask for it only when `get_current_subscription` finds nothing. Then the days
    after the failed payment are over, or nothing was ever paid, and the user sees
    why the account is read-only.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The subscription with the status `past_due`, or `None`. With several:
        the one that ends last, then the one with the greatest id.
    """
    subscriptions = await repository.list_subscriptions_with_plan(
        database_session, user_id
    )
    return _choose_past_due_subscription(subscriptions)


async def list_offered_plans(database_session: AsyncSession) -> list[OfferedPlan]:
    """List the plans that a user can subscribe to now (API_DESIGN §4.8).

    Args:
        database_session: The session to read with.

    Returns:
        The plans, the cheapest first.
    """
    return await repository.list_offered_plans(database_session)


async def expire_ended_trials(database_session: AsyncSession, now: datetime) -> int:
    """Set all trials that have ended to `expired` (ARCHITECTURE §7.6).

    The access of a user does not wait for this: `get_current_subscription`
    checks the end of a trial itself. The caller commits.

    Args:
        database_session: The session to write with.
        now: The current time.

    Returns:
        The number of changed trials. A second run changes nothing.
    """
    return await repository.expire_trials_that_ended(database_session, now)


def _choose_current_subscription[
    SubscriptionRow: (SubscriptionWithPlan, UserSubscription)
](subscriptions: Sequence[SubscriptionRow], now: datetime) -> SubscriptionRow | None:
    # The rule of `get_current_subscription`, for the rows of one user.
    return max(
        (
            subscription
            for subscription in subscriptions
            if _is_usable(subscription, now)
        ),
        key=lambda subscription: (
            not subscription.is_trial,
            subscription.subscription_status == SubscriptionStatus.ACTIVE,
            subscription.current_period_end,
            subscription.id,
        ),
        default=None,
    )


def _choose_past_due_subscription[
    SubscriptionRow: (SubscriptionWithPlan, UserSubscription)
](subscriptions: Sequence[SubscriptionRow]) -> SubscriptionRow | None:
    # The rule of `get_past_due_subscription`, for the rows of one user.
    return _choose_last_ending_subscription(
        [
            subscription
            for subscription in subscriptions
            if subscription.subscription_status == SubscriptionStatus.PAST_DUE
        ]
    )


def _choose_last_ending_subscription[
    SubscriptionRow: (SubscriptionWithPlan, UserSubscription)
](subscriptions: Sequence[SubscriptionRow]) -> SubscriptionRow | None:
    return max(
        subscriptions,
        key=lambda subscription: (subscription.current_period_end, subscription.id),
        default=None,
    )


def _choose_shown_status(
    subscriptions: Sequence[UserSubscription], now: datetime
) -> SubscriptionStatus | None:
    # The rule of `get_shown_subscription_statuses`, for the rows of one user.
    current_subscription = _choose_current_subscription(subscriptions, now)
    if current_subscription is not None:
        return SubscriptionStatus(current_subscription.subscription_status)

    shown_subscription = _choose_past_due_subscription(
        subscriptions
    ) or _choose_last_ending_subscription(subscriptions)
    if shown_subscription is None:
        return None
    # A trial that is not usable has ended: only the hourly job is late.
    if shown_subscription.subscription_status == SubscriptionStatus.TRIALING:
        return SubscriptionStatus.EXPIRED
    return SubscriptionStatus(shown_subscription.subscription_status)


def _is_usable(
    subscription: SubscriptionWithPlan | UserSubscription, now: datetime
) -> bool:
    if subscription.is_trial:
        # The time counts, not only the status: the job that sets `expired`
        # runs once an hour and can be late.
        return (
            subscription.subscription_status == SubscriptionStatus.TRIALING
            and subscription.current_period_end > now
        )
    if subscription.subscription_status == SubscriptionStatus.PAST_DUE:
        # Some days to repair a failed monthly payment. A subscription that was
        # never paid has no such moment, and so no access.
        return (
            subscription.access_ends_at is not None
            and subscription.access_ends_at > now
        )
    # Not the end of the period: a late webhook of Stripe must not lock out a
    # user who pays.
    return subscription.subscription_status == SubscriptionStatus.ACTIVE


async def _start_trial(
    database_session: AsyncSession, user_id: UUID, trial_plan: Plan, moment: datetime
) -> bool:
    # A CHECK of the database sees only one table, so it cannot refuse a trial
    # with a paid plan (DATA_MODEL §5).
    if trial_plan.plan_type != PlanType.TRIAL or trial_plan.trial_duration_days is None:
        raise RuntimeError("The plan for the trial is not a trial plan.")

    # In UTC a day always has 24 hours, also when the clock changes in Berlin.
    started_at = convert_to_utc(moment)
    return await repository.create_trial_if_missing(
        database_session,
        user_id=user_id,
        plan_id=trial_plan.id,
        started_at=started_at,
        ends_at=started_at + timedelta(days=trial_plan.trial_duration_days),
    )
