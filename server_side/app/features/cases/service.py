"""The rules of the cases of a user (PRD C-01, C-02; DATA_MODEL §5)."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.cases import repository


async def delete_all_cases_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete every case of a user, when the account is deleted.

    The row of the user stays after a deletion, so no cascade does this. The
    lock order is the user, then the letters, then the cases (MEMORY D-228,
    D-382). So the caller deletes the letters first.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account id.
    """
    await repository.delete_all_cases_of_user(database_session, user_id)
