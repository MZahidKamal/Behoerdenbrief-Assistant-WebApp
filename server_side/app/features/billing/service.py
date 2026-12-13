"""Plans, trials and subscriptions (ARCHITECTURE §7.6, §7.8)."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


async def start_trial_if_eligible(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Start the free trial after the first profile completion (PRD A-09, B-01).

    T-093 only calls this hook. T-205 fills it with the rules of DATA_MODEL §5:
    once per account, never with `previous_user_id`, only with an active
    trial plan.

    Args:
        database_session: The session of the current request.
        user_id: The account whose profile was just completed.
    """
