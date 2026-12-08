"""Database queries of the `users` feature (ARCHITECTURE §5, RULES §4.1).

A repository only reads and writes rows. It never commits: the request's
`DatabaseSession` commits once at the end (RULES §4.2).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.models import User


async def get_user_by_id(database_session: AsyncSession, user_id: UUID) -> User | None:
    """Load one account by its id.

    Args:
        database_session: The session of the current request.
        user_id: The account id, which is also the Supabase Auth user id.

    Returns:
        The account, or `None` when no row has this id.
    """
    return await database_session.scalar(select(User).where(User.id == user_id))


async def update_last_login_at(
    database_session: AsyncSession,
    user_id: UUID,
    last_login_at: datetime,
    outdated_before: datetime,
) -> None:
    """Set the last activity of one account, but only when it is outdated.

    The row changes only when its `last_login_at` is empty or older than
    `outdated_before` (API_DESIGN §2.5).

    Args:
        database_session: The session of the current request.
        user_id: The account id.
        last_login_at: The new value, normally "now" from the clock.
        outdated_before: A stored value older than this is replaced. A value
            equal to it or newer is kept.
    """
    # The database checks the age again. So when two requests come at the
    # same moment, only the first one writes (MEMORY D-179).
    await database_session.execute(
        update(User)
        .where(
            User.id == user_id,
            or_(User.last_login_at.is_(None), User.last_login_at < outdated_before),
        )
        .values(last_login_at=last_login_at)
    )
