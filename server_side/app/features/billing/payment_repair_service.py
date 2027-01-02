"""Start a comparison with Stripe for a user who looks at the own plan.

A user comes back from the payment page and waits for the plan. When the event of
Stripe is lost, the hourly repair would be too late. So reading the plan starts the
same repair for this one user (ARCHITECTURE §7.6).
"""

from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import run_after_commit
from app.core.rate_limit import (
    RateLimit,
    RateLimiter,
    RateLimitExceededError,
    RateLimitServiceUnavailableError,
)
from app.features.billing.constants import (
    REPAIR_PAYMENTS_OF_USER_TASK_NAME,
    SubscriptionStatus,
)
from app.features.billing.overview_service import SubscriptionOverview
from app.features.billing.payment_page_service import PayingUser


async def start_repair_when_needed(
    database_session: AsyncSession,
    paying_user: PayingUser,
    overview: SubscriptionOverview,
    *,
    rate_limiter: RateLimiter,
    repair_limit: RateLimit,
    task_sender: BackgroundTaskSender,
) -> None:
    """Let the worker compare the payments of this user with Stripe.

    Nothing happens for a user who never opened a payment page, for a user with an
    active paid subscription, and when the last comparison was a moment ago. The
    reader never sees a problem of this function.

    Args:
        database_session: The session of the request. The task is sent after its
            commit, and a failed send is only logged.
        paying_user: The user who reads the plan.
        overview: What the user sees now.
        rate_limiter: Counts the started comparisons.
        repair_limit: How often one user can start one.
        task_sender: Puts the work into the queue.
    """
    subscription = overview.subscription
    if paying_user.stripe_customer_id is None or (
        subscription is not None
        and not subscription.is_trial
        and subscription.subscription_status == SubscriptionStatus.ACTIVE
    ):
        return
    try:
        await rate_limiter.check_rate_limit(repair_limit, str(paying_user.user_id))
    except RateLimitExceededError, RateLimitServiceUnavailableError:
        return
    run_after_commit(
        database_session,
        partial(
            task_sender.send_task,
            REPAIR_PAYMENTS_OF_USER_TASK_NAME,
            paying_user.user_id,
        ),
    )
