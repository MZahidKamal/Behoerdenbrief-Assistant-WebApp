"""Database queries of the `users` feature (ARCHITECTURE §5, RULES §4.1).

A repository only reads and writes rows. It never commits: the request's
`DatabaseSession` commits once at the end (RULES §4.2).
"""

from uuid import UUID

from sqlalchemy import select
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
