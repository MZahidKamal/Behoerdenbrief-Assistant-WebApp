"""Read and write the tables of the `cases` feature (DATA_MODEL §3.12)."""

from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.cases.models import UserAuthorityCase


async def delete_all_cases_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete every case of a user, with its links and its history.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account id.
    """
    await database_session.execute(
        delete(UserAuthorityCase).where(UserAuthorityCase.user_id == user_id)
    )
