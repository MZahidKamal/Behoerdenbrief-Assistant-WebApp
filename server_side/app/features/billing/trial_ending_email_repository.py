"""Database queries for the email before the end of a trial (T-314)."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnExpressionArgument, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.features.billing.constants import SubscriptionStatus
from app.features.billing.models import Subscription


@dataclass(frozen=True, kw_only=True)
class DueTrial:
    """A trial whose user should get the email now."""

    id: UUID
    user_id: UUID


@dataclass(frozen=True, kw_only=True)
class TrialClaim:
    """The right of one run to send the email of one trial.

    Attributes:
        subscription_id: The trial.
        trial_ends_at: The end of the trial.
        claimed_until: The value that this run has written. While the column has
            it, no other run has taken the trial.
        previous_next_attempt_at: The value from before, to give the trial back.
    """

    subscription_id: UUID
    trial_ends_at: datetime
    claimed_until: datetime
    previous_next_attempt_at: datetime | None


async def list_due_trials(
    database_session: AsyncSession, *, now: datetime, ends_until: datetime
) -> list[DueTrial]:
    """List the trials whose email can be tried now. It locks nothing.

    Args:
        database_session: The session to read with.
        now: The current time.
        ends_until: The last end of a trial that is near enough.

    Returns:
        The trials that were never tried first, then the ones that wait longest.
    """
    rows = await database_session.execute(
        select(Subscription.id, Subscription.user_id)
        .where(*_build_due_conditions(now=now, ends_until=ends_until))
        .order_by(
            Subscription.trial_ending_email_next_attempt_at.asc().nulls_first(),
            Subscription.current_period_end,
            Subscription.id,
        )
    )
    return [DueTrial(**row) for row in rows.mappings()]


async def claim_trial(
    database_session: AsyncSession,
    subscription_id: UUID,
    *,
    now: datetime,
    ends_until: datetime,
    claimed_until: datetime,
) -> TrialClaim | None:
    """Take one trial for this run, when it is still due. The caller commits.

    It is one statement, so two runs never get the same trial. It never waits
    for a lock: a row that somebody changes right now is left for the next run.

    Args:
        database_session: The session to write with.
        subscription_id: The trial.
        now: The current time.
        ends_until: The last end of a trial that is near enough.
        claimed_until: Until when no other run may take the trial.

    Returns:
        The claim, or `None` when the trial is not due any more.
    """
    due_trial = (
        select(
            Subscription.id,
            Subscription.trial_ending_email_next_attempt_at.label("previous_value"),
        )
        .where(
            Subscription.id == subscription_id,
            *_build_due_conditions(now=now, ends_until=ends_until),
        )
        .with_for_update(key_share=True, skip_locked=True)
        .cte("due_trial")
    )
    result = await database_session.execute(
        update(Subscription)
        .where(Subscription.id == due_trial.c.id)
        .values(trial_ending_email_next_attempt_at=claimed_until)
        .returning(Subscription.current_period_end, due_trial.c.previous_value)
        .execution_options(synchronize_session=False)
    )
    row = result.one_or_none()
    if row is None:
        return None
    return TrialClaim(
        subscription_id=subscription_id,
        trial_ends_at=row.current_period_end,
        claimed_until=claimed_until,
        previous_next_attempt_at=row.previous_value,
    )


async def set_email_sent(
    database_session: AsyncSession, subscription_id: UUID, sent_at: datetime
) -> None:
    """Save that the email is out. The caller commits.

    It does not look at the claim: also when a newer run has taken the trial,
    the email is out, and no later run may send it again.

    Args:
        database_session: The session to write with.
        subscription_id: The trial.
        sent_at: When the provider accepted the email. An earlier time stays.
    """
    await database_session.execute(
        update(Subscription)
        .where(
            Subscription.id == subscription_id,
            Subscription.trial_ending_email_sent_at.is_(None),
        )
        .values(
            trial_ending_email_sent_at=sent_at, trial_ending_email_next_attempt_at=None
        )
        .execution_options(synchronize_session=False)
    )


async def set_next_attempt_of_claim(
    database_session: AsyncSession,
    claim: TrialClaim,
    next_attempt_at: datetime | None,
) -> None:
    """Save when the email can be tried again. The caller commits.

    Nothing happens when the claim is over and a newer run has taken the trial.

    Args:
        database_session: The session to write with.
        claim: The claim of this run.
        next_attempt_at: The next time, or `None` for "at once".
    """
    await database_session.execute(
        update(Subscription)
        .where(
            Subscription.id == claim.subscription_id,
            Subscription.trial_ending_email_next_attempt_at == claim.claimed_until,
        )
        .values(trial_ending_email_next_attempt_at=next_attempt_at)
        .execution_options(synchronize_session=False)
    )


def _build_due_conditions(
    *, now: datetime, ends_until: datetime
) -> tuple[ColumnExpressionArgument[bool], ...]:
    # The same rule for the list and for the claim. Billing does not read the
    # users table, so the service checks the account itself.
    paid_subscription = aliased(Subscription)
    return (
        Subscription.is_trial,
        Subscription.subscription_status == SubscriptionStatus.TRIALING,
        Subscription.current_period_end > now,
        Subscription.current_period_end <= ends_until,
        Subscription.trial_ending_email_sent_at.is_(None),
        or_(
            Subscription.trial_ending_email_next_attempt_at.is_(None),
            Subscription.trial_ending_email_next_attempt_at <= now,
        ),
        # A failed payment counts too: this user has chosen a plan already.
        ~exists().where(
            paid_subscription.user_id == Subscription.user_id,
            paid_subscription.subscription_status.in_(
                (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)
            ),
        ),
    )
