"""The plan and the usage of one user, for the page of the plan (API_DESIGN §4.8).

A module of its own, because it asks `transactions` for the usage, and
`transactions` asks `billing.service` for the plan. In one module the imports
would run in a circle.
"""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import service as authorities_service
from app.features.billing import service as billing_service
from app.features.billing.constants import LimitScope
from app.features.billing.repository import SubscriptionWithPlan
from app.features.transactions import service as transactions_service
from app.features.transactions.service import AuthorityUsage, MonthlyUsage


@dataclass(frozen=True, kw_only=True)
class NamedAuthorityUsage:
    """The letters of this month for one authority, with its name."""

    authority_id: UUID
    display_name: str
    used_this_month: int
    remaining_this_month: int


@dataclass(frozen=True, kw_only=True)
class UsageOverview:
    """The limit and the used letters of this month.

    Attributes:
        limit_scope: Whether the limit counts in total or per authority.
        transaction_limit: The limit of the plan.
        used_this_month: All letters of this month that count.
        remaining_this_month: The free places, or `None` when the limit counts
            per authority.
        per_authority: The numbers per authority, sorted by name, or `None`
            when the limit counts in total.
        resets_on: The first day of the next month in Berlin.
    """

    limit_scope: LimitScope
    transaction_limit: int
    used_this_month: int
    remaining_this_month: int | None
    per_authority: list[NamedAuthorityUsage] | None
    resets_on: date


@dataclass(frozen=True, kw_only=True)
class SubscriptionOverview:
    """What a user sees about the own plan.

    Attributes:
        is_read_only: Whether no plan is usable now.
        subscription: The usable subscription. For a read-only account the one
            with a failed payment, or `None`.
        usage: The usage of this month; `None` for a read-only account.
        chat_message_limit_per_letter: The chat limit of the plan; `None` for
            a read-only account.
    """

    is_read_only: bool
    subscription: SubscriptionWithPlan | None
    usage: UsageOverview | None
    chat_message_limit_per_letter: int | None


async def get_subscription_overview(
    database_session: AsyncSession, user_id: UUID, now: datetime
) -> SubscriptionOverview:
    """Get the plan and the usage of a user. It only reads.

    Args:
        database_session: The session to read with.
        user_id: The account.
        now: The current time, from the app clock.

    Returns:
        The overview. It has no limits for a read-only account.
    """
    subscription = await billing_service.get_current_subscription(
        database_session, user_id, now
    )
    usage = await transactions_service.get_monthly_usage(database_session, user_id, now)
    if subscription is None or usage is None:
        # Without this, a user whose payment failed would not see what to repair.
        return SubscriptionOverview(
            is_read_only=True,
            subscription=await billing_service.get_past_due_subscription(
                database_session, user_id
            ),
            usage=None,
            chat_message_limit_per_letter=None,
        )
    return SubscriptionOverview(
        is_read_only=False,
        subscription=subscription,
        usage=await _build_usage_overview(database_session, usage),
        chat_message_limit_per_letter=subscription.chat_message_limit_per_letter,
    )


async def _build_usage_overview(
    database_session: AsyncSession, usage: MonthlyUsage
) -> UsageOverview:
    return UsageOverview(
        limit_scope=usage.limit_scope,
        transaction_limit=usage.transaction_limit,
        used_this_month=usage.used_count,
        remaining_this_month=usage.remaining_count,
        per_authority=(
            None
            if usage.per_authority is None
            else await _add_authority_names(database_session, usage.per_authority)
        ),
        resets_on=usage.resets_on,
    )


async def _add_authority_names(
    database_session: AsyncSession, authority_usages: tuple[AuthorityUsage, ...]
) -> list[NamedAuthorityUsage]:
    # Also the name of an authority that an admin has switched off: the
    # letters of this month still count for it.
    summaries = await authorities_service.get_authority_summaries(
        database_session, [usage.authority_id for usage in authority_usages]
    )
    named_usages = [
        NamedAuthorityUsage(
            authority_id=usage.authority_id,
            display_name=summaries[usage.authority_id].display_name,
            used_this_month=usage.used_count,
            remaining_this_month=usage.remaining_count,
        )
        for usage in authority_usages
    ]
    return sorted(
        named_usages,
        key=lambda usage: (usage.display_name.casefold(), usage.authority_id),
    )
