"""A fake users repository for unit tests: the accounts live in a list."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.repository import (
    DecryptedUser,
    LockedAccount,
    NewUser,
    UserAddress,
    UserIdentity,
)

# The fake has no database defaults, so `create_user` returns these invented
# values. Tests check `created_users`, not these values.
FAKE_CREATED_AT = datetime(2026, 1, 1, tzinfo=UTC)
FAKE_CUSTOMER_NUMBER = "fake-customer-number"


class FakeUsersRepository:
    """An in-memory stand-in for the module `app.features.users.repository`.

    It has the queries of the `UsersRepository` protocol (RULES §4.1), so a
    unit test of the service needs no database. It does not check the unique
    columns of the table; the repository integration tests do that.

    Args:
        stored_users: The accounts that exist before the test acts. They are
            transient `User` objects, never added to a database session.
        stored_decrypted_users: The plain accounts that the reads and the
            identity change of `PATCH /me` use; empty when not given.
        lose_profile_completion_race: `True` makes `complete_user_profile` return
            `None`, as when another request completed the profile first.
        permissions: The unused permissions for a shared identity: each email
            with the end of its permission.
        lose_permission_race: `True` makes `use_shared_identity_permission`
            return `False`, as when another request used the permission first.

    Attributes:
        created_users: Every `NewUser` given to `create_user`, in order.
        recorded_operations: The name of every write, in order, so a test
            can check the order of the writes, for example that the old hash
            is cleared before the insert.
        permissions: The permissions that are still not used.
    """

    def __init__(
        self,
        stored_users: list[User],
        *,
        stored_decrypted_users: list[DecryptedUser] | None = None,
        lose_profile_completion_race: bool = False,
        permissions: dict[str, datetime] | None = None,
        lose_permission_race: bool = False,
    ) -> None:
        # Copies, so a test cannot change the lists behind the fake's back.
        self._stored_users = list(stored_users)
        self._stored_decrypted_users = list(stored_decrypted_users or [])
        self.created_users: list[NewUser] = []
        self.recorded_operations: list[str] = []
        self.permissions = dict(permissions or {})
        self._lose_profile_completion_race = lose_profile_completion_race
        self._lose_permission_race = lose_permission_race

    async def list_users_by_identity_hash(
        self, database_session: AsyncSession, identity_hash: str
    ) -> list[User]:
        """Return the stored accounts with this identity hash.

        Args:
            database_session: Not used; the protocol needs it.
            identity_hash: The hash to look for.

        Returns:
            Every account with exactly this hash, in the stored order.
        """
        return [
            stored_user
            for stored_user in self._stored_users
            if stored_user.identity_hash == identity_hash
        ]

    async def has_open_shared_identity_permission(
        self, database_session: AsyncSession, email: str, now: datetime
    ) -> bool:
        """Tell whether this email has a permission that is not over.

        Args:
            database_session: Not used; the protocol needs it.
            email: The email to look for, compared exactly.
            now: The current time.

        Returns:
            `True` for an open permission.
        """
        expires_at = self.permissions.get(email)
        return expires_at is not None and expires_at > now

    async def use_shared_identity_permission(
        self, database_session: AsyncSession, email: str, now: datetime
    ) -> bool:
        """Use up the permission of this email.

        Args:
            database_session: Not used; the protocol needs it.
            email: The email to look for, compared exactly.
            now: The current time.

        Returns:
            `False` when no permission is open, or the fake is set to lose
            the race.
        """
        self.recorded_operations.append("use_shared_identity_permission")
        if self._lose_permission_race or not (
            await self.has_open_shared_identity_permission(database_session, email, now)
        ):
            return False
        del self.permissions[email]
        return True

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

    async def clear_identity_hash_of_purged_user(
        self, database_session: AsyncSession, user_id: UUID
    ) -> None:
        """Remove the hash of the stored purged account with this id.

        Like the real query, it changes only a purged account.

        Args:
            database_session: Not used; the protocol needs it.
            user_id: The id of the purged account.
        """
        self.recorded_operations.append("clear_identity_hash_of_purged_user")
        for stored_user in self._stored_users:
            if (
                stored_user.id == user_id
                and stored_user.account_status == AccountStatus.PURGED
            ):
                stored_user.identity_hash = None

    async def update_account_status(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        current_status: AccountStatus,
        new_status: AccountStatus,
    ) -> bool:
        """Change the status of the stored account, only from the expected one.

        Like the real query, it changes only the account with this id and
        this status. The fake has no transaction, so nothing is rolled back.

        Args:
            database_session: Not used; the protocol needs it.
            user_id: The id of the account.
            current_status: The status that the account must have now.
            new_status: The status that the account gets.

        Returns:
            `True` when an account changed; `False` otherwise.
        """
        self.recorded_operations.append("update_account_status")
        for stored_user in self._stored_users:
            if (
                stored_user.id == user_id
                and stored_user.account_status == current_status
            ):
                stored_user.account_status = new_status
                return True
        return False

    async def create_user(
        self,
        database_session: AsyncSession,
        new_user: NewUser,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser:
        """Record the new account and return it with plain values.

        Args:
            database_session: Not used; the protocol needs it.
            new_user: The plain values of the account.
            encryption_keys: Not used; the fake stores no encrypted bytes.

        Returns:
            The account built from `new_user` and invented defaults.
        """
        self.recorded_operations.append("create_user")
        self.created_users.append(new_user)
        identity = new_user.identity
        return DecryptedUser(
            id=new_user.id,
            customer_number=FAKE_CUSTOMER_NUMBER,
            email=new_user.email,
            first_name=identity.first_name,
            last_name=identity.last_name,
            date_of_birth=identity.date_of_birth,
            identity_hash=new_user.identity_hash,
            previous_user_id=new_user.previous_user_id,
            address_line=None,
            postal_code=None,
            city=None,
            account_status=new_user.account_status,
            role="user",
            stripe_customer_id=None,
            reminder_email_enabled=True,
            reminder_push_enabled=False,
            reminder_days_before_deadline=(),
            disclaimer_accepted_at=new_user.disclaimer_accepted_at,
            privacy_terms_accepted_at=new_user.privacy_terms_accepted_at,
            profile_completed_at=None,
            last_login_at=None,
            inactivity_warning_sent_at=None,
            inactivity_final_warning_sent_at=None,
            deleted_at=None,
            identity_data_retained_until=None,
            created_at=FAKE_CREATED_AT,
            updated_at=FAKE_CREATED_AT,
        )

    async def get_decrypted_user_by_id(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Return the stored plain account with this id.

        Args:
            database_session: Not used; the protocol needs it.
            user_id: The id to look for.
            encryption_keys: Not used; the fake stores no encrypted bytes.

        Returns:
            The account with this id, or `None`.
        """
        for stored_decrypted_user in self._stored_decrypted_users:
            if stored_decrypted_user.id == user_id:
                return stored_decrypted_user
        return None

    async def lock_account(
        self, database_session: AsyncSession, user_id: UUID, *, is_shared: bool
    ) -> LockedAccount | None:
        """Return the status and the role of the stored plain account.

        Args:
            database_session: Not used; the protocol needs it.
            user_id: The id to look for.
            is_shared: Not used; the fake has no locks.

        Returns:
            The values, or `None` when no account has this id.
        """
        for stored_decrypted_user in self._stored_decrypted_users:
            if stored_decrypted_user.id == user_id:
                return LockedAccount(
                    account_status=stored_decrypted_user.account_status,
                    role=stored_decrypted_user.role,
                )
        return None

    async def update_user_identity(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        identity: UserIdentity,
        identity_hash: str,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Replace the identity and the hash of the stored plain account.

        Like the real function, the result is built from the given values. It
        does not check the unique hash; the integration tests do that.

        Args:
            database_session: Not used; the protocol needs it.
            user_id: The id of the account.
            identity: The new first name, last name and date of birth.
            identity_hash: The hash of the new identity.
            encryption_keys: Not used; the fake stores no encrypted bytes.

        Returns:
            The changed account, or `None` when no stored account has this id.
        """
        self.recorded_operations.append("update_user_identity")
        for position, stored_decrypted_user in enumerate(self._stored_decrypted_users):
            if stored_decrypted_user.id == user_id:
                changed_user = replace(
                    stored_decrypted_user,
                    first_name=identity.first_name,
                    last_name=identity.last_name,
                    date_of_birth=identity.date_of_birth,
                    identity_hash=identity_hash,
                )
                self._stored_decrypted_users[position] = changed_user
                return changed_user
        return None

    async def update_user_address(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        address: UserAddress,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Replace the address of the stored plain account.

        Args:
            database_session: Not used; the protocol needs it.
            user_id: The id of the account.
            address: The new address.
            encryption_keys: Not used; the fake stores no encrypted bytes.

        Returns:
            The changed account, or `None` when no stored account has this id.
        """
        self.recorded_operations.append("update_user_address")
        for position, stored_decrypted_user in enumerate(self._stored_decrypted_users):
            if stored_decrypted_user.id == user_id:
                changed_user = replace(
                    stored_decrypted_user,
                    address_line=address.address_line,
                    postal_code=address.postal_code,
                    city=address.city,
                )
                self._stored_decrypted_users[position] = changed_user
                return changed_user
        return None

    async def complete_user_profile(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        address: UserAddress,
        completed_at: datetime,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Save the address of the stored plain account and make it `active`.

        Like the real function, an older `profile_completed_at` is kept. The
        status check is the real function's job; its integration tests
        prove it.

        Args:
            database_session: Not used; the protocol needs it.
            user_id: The id of the account.
            address: The new address.
            completed_at: The time of the completion.
            encryption_keys: Not used; the fake stores no encrypted bytes.

        Returns:
            The changed account, or `None` when no stored account has this id
            or the fake is set to lose the race.
        """
        self.recorded_operations.append("complete_user_profile")
        if self._lose_profile_completion_race:
            return None
        for position, stored_decrypted_user in enumerate(self._stored_decrypted_users):
            if stored_decrypted_user.id == user_id:
                changed_user = replace(
                    stored_decrypted_user,
                    address_line=address.address_line,
                    postal_code=address.postal_code,
                    city=address.city,
                    account_status=AccountStatus.ACTIVE.value,
                    profile_completed_at=(
                        stored_decrypted_user.profile_completed_at
                        if stored_decrypted_user.profile_completed_at is not None
                        else completed_at
                    ),
                )
                self._stored_decrypted_users[position] = changed_user
                return changed_user
        return None
