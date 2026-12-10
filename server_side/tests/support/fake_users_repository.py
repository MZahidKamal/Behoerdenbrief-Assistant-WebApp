"""A fake users repository for unit tests: the accounts live in a list."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.models import User


class FakeUsersRepository:
    """An in-memory stand-in for the module `app.features.users.repository`.

    It has the queries of the `UsersRepository` protocol (RULES §4.1), so a
    unit test of the service needs no database. It does not check the unique
    columns of the table; the repository integration tests do that.

    Args:
        stored_users: The accounts that exist before the test acts. They are
            transient `User` objects, never added to a database session.
    """

    def __init__(self, stored_users: list[User]) -> None:
        # A copy, so a test cannot change the list behind the fake's back.
        self._stored_users = list(stored_users)

    async def get_user_by_identity_hash(
        self, database_session: AsyncSession, identity_hash: str
    ) -> User | None:
        """Return the stored account with this identity hash.

        Args:
            database_session: Not used; the protocol needs it.
            identity_hash: The hash to look for.

        Returns:
            The first account with exactly this hash, or `None`.
        """
        for stored_user in self._stored_users:
            if stored_user.identity_hash == identity_hash:
                return stored_user
        return None

    async def get_user_by_email(
        self, database_session: AsyncSession, email: str
    ) -> User | None:
        """Return the stored account with this email.

        It compares exactly, like the database: the service must lowercase
        the email first (MEMORY D-174).

        Args:
            database_session: Not used; the protocol needs it.
            email: The email to look for.

        Returns:
            The first account with exactly this email, or `None`.
        """
        for stored_user in self._stored_users:
            if stored_user.email == email:
                return stored_user
        return None
