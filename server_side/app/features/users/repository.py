"""Database queries of the `users` feature (ARCHITECTURE §5, RULES §4.1).

A repository only reads and writes rows. It never commits: the request's
`DatabaseSession` commits once at the end (RULES §4.2).

Names, the date of birth and the address are encrypted here on write and
decrypted here on read, with `core/encryption.py` (RULES §4.1). Services see
only plain values. Each value is bound to its table, column and row id
(MEMORY D-122).
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Text,
    Uuid,
    cast,
    column,
    delete,
    exists,
    func,
    or_,
    select,
    table,
    update,
)
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_broken_constraint_name
from app.core.encryption import (
    EncryptionKeys,
    decrypt_text_column_value,
    encrypt_text_column_value,
)
from app.features.users.constants import AccountStatus, UserRole
from app.features.users.exceptions import AccountTakenError
from app.features.users.models import (
    ReactivationCode,
    SharedIdentityPermission,
    User,
)

logger = logging.getLogger(__name__)

# The rules that a new account can break when another request was faster. The
# primary key is one of them: for the same new email, Supabase Auth gives both
# requests the same user id (MEMORY K-55, D-378).
_NEW_ACCOUNT_RACE_CONSTRAINT_NAMES: Final = frozenset(
    {"pk_users", "uq_users_email", "uq_users_identity_hash"}
)
# A change of the identity writes neither the id nor the email.
_IDENTITY_CHANGE_RACE_CONSTRAINT_NAMES: Final = frozenset({"uq_users_identity_hash"})

# The 2FA factors of Supabase Auth. Supabase owns this table; we only read it.
# `table()` is not part of our metadata, so Alembic never sees it (MEMORY D-211).
_MFA_FACTORS: Final = table(
    "mfa_factors", column("user_id", Uuid), column("status"), schema="auth"
)
_MFA_FACTORS_FULL_NAME: Final = "auth.mfa_factors"
_VERIFIED_FACTOR_STATUS: Final = "verified"


@dataclass(frozen=True, kw_only=True)
class UserIdentity:
    """The plain identity data of an account.

    Attributes:
        first_name: The first name as the user typed it.
        last_name: The last name as the user typed it.
        date_of_birth: The date of birth, without a time.
    """

    first_name: str
    last_name: str
    date_of_birth: date


@dataclass(frozen=True, kw_only=True)
class UserAddress:
    """The plain postal address of an account.

    Attributes:
        address_line: Street and house number.
        postal_code: The postal code.
        city: The city.
    """

    address_line: str
    postal_code: str
    city: str


@dataclass(frozen=True, kw_only=True)
class NewUser:
    """The plain values of a new account (ARCHITECTURE §7.8).

    Attributes:
        id: The Supabase Auth user id that the authentication adapter
            returned. It becomes `users.id` and is the row id in the
            associated data (DATA_MODEL §1, MEMORY D-174, D-182).
        email: The login email, already in lowercase.
        identity: First name, last name and date of birth.
        identity_hash: The result of `build_identity_hash` (SECURITY §5.4).
        previous_user_id: The purged account of the same person, or `None`.
        account_status: The first status of the account.
        disclaimer_accepted_at: When the disclaimer was accepted.
        privacy_terms_accepted_at: When the privacy terms were accepted.
        identity_distinguisher: A random value when the person has a permission
            to share the hash of another account (MEMORY D-375). Without it, the
            database refuses a hash that exists.
    """

    id: UUID
    email: str
    identity: UserIdentity
    identity_hash: str
    previous_user_id: UUID | None
    account_status: AccountStatus
    disclaimer_accepted_at: datetime
    privacy_terms_accepted_at: datetime
    identity_distinguisher: UUID | None = None


@dataclass(frozen=True, kw_only=True)
class DecryptedUser:
    """One account with plain values; services never see encrypted bytes.

    Each attribute is the column of the same name (DATA_MODEL §3.1). The
    identity fields are `None` on a purged account; the address fields are
    `None` before profile completion and after deletion.
    """

    id: UUID
    customer_number: str
    email: str | None
    first_name: str | None
    last_name: str | None
    date_of_birth: date | None
    identity_hash: str | None
    previous_user_id: UUID | None
    address_line: str | None
    postal_code: str | None
    city: str | None
    account_status: str
    role: str
    stripe_customer_id: str | None
    reminder_email_enabled: bool
    reminder_push_enabled: bool
    reminder_days_before_deadline: tuple[int, ...]
    disclaimer_accepted_at: datetime
    privacy_terms_accepted_at: datetime
    profile_completed_at: datetime | None
    last_login_at: datetime | None
    inactivity_warning_sent_at: datetime | None
    inactivity_final_warning_sent_at: datetime | None
    deleted_at: datetime | None
    identity_data_retained_until: date | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class LockedAccount:
    """The status and the role of an account whose row is locked."""

    account_status: str
    role: str


@dataclass(frozen=True, kw_only=True)
class LockedNotificationSettings:
    """The reminder settings of an account whose row is locked."""

    account_status: str
    reminder_email_enabled: bool
    reminder_push_enabled: bool
    reminder_days_before_deadline: tuple[int, ...]


async def get_user_by_id(database_session: AsyncSession, user_id: UUID) -> User | None:
    """Load one account by its id.

    Args:
        database_session: The session of the current request.
        user_id: The account id, which is also the Supabase Auth user id.

    Returns:
        The account, or `None` when no row has this id.
    """
    return await database_session.scalar(select(User).where(User.id == user_id))


async def list_users_by_identity_hash(
    database_session: AsyncSession, identity_hash: str
) -> list[User]:
    """Load all accounts that hold an identity hash (DATA_MODEL §5).

    The registration uses it for the duplicate check (PRD A-07). Normally at
    most one row matches. More than one is possible only for people with a
    permission of the developer (MEMORY D-375). A purged account keeps its hash
    until a new account of the same person takes it over.

    Args:
        database_session: The session of the current request.
        identity_hash: The result of `build_identity_hash` (SECURITY §5.4).

    Returns:
        The accounts, first the one without a distinguisher.
    """
    users = await database_session.scalars(
        select(User)
        .where(User.identity_hash == identity_hash)
        .order_by(User.identity_distinguisher.is_not(None), User.created_at, User.id)
    )
    return list(users)


async def get_user_by_email(database_session: AsyncSession, email: str) -> User | None:
    """Load the account that uses an email.

    The column is unique and always lowercase (MEMORY D-174), so at most one
    row matches. A deleted account keeps its email (DATA_MODEL §5).

    Args:
        database_session: The session of the current request.
        email: The email, already in lowercase.

    Returns:
        The account, or `None` when no row has this email.
    """
    return await database_session.scalar(select(User).where(User.email == email))


async def save_shared_identity_permission(
    database_session: AsyncSession, email: str, expires_at: datetime
) -> None:
    """Save the permission of an email, or renew the one it has.

    One row for each email (MEMORY D-375). A registration that uses the row at
    this moment holds its lock, so this function waits for its end.

    Args:
        database_session: The session of the developer command.
        email: The email, already in lowercase.
        expires_at: When the permission ends.
    """
    await database_session.execute(
        postgresql_insert(SharedIdentityPermission)
        .values(email=email, expires_at=expires_at)
        .on_conflict_do_update(
            index_elements=[SharedIdentityPermission.email],
            set_={"expires_at": expires_at, "used_at": None},
        )
    )


async def has_open_shared_identity_permission(
    database_session: AsyncSession, email: str, now: datetime
) -> bool:
    """Tell whether an email may register with the identity of another account.

    Args:
        database_session: The session of the current request.
        email: The email, already in lowercase.
        now: The current time.

    Returns:
        `True` for a permission that is not used and not over. It is not locked:
        only `use_shared_identity_permission` decides.
    """
    permission_id = await database_session.scalar(
        select(SharedIdentityPermission.id).where(*_is_open_permission(email, now))
    )
    return permission_id is not None


async def use_shared_identity_permission(
    database_session: AsyncSession, email: str, now: datetime
) -> bool:
    """Use up the permission of an email, in the transaction of the new account.

    When the transaction rolls back, the permission is open again. A second
    registration at the same moment waits here and then finds nothing.

    Args:
        database_session: The session that also saves the account.
        email: The email, already in lowercase.
        now: The current time.

    Returns:
        `False` when the permission is used, over or gone.
    """
    # The database checks the rule in the same statement, so only one wins.
    used_permission_id = await database_session.scalar(
        update(SharedIdentityPermission)
        .where(*_is_open_permission(email, now))
        .values(used_at=now)
        .returning(SharedIdentityPermission.id)
        .execution_options(synchronize_session=False)
    )
    return used_permission_id is not None


def _is_open_permission(email: str, now: datetime) -> tuple[ColumnElement[bool], ...]:
    return (
        SharedIdentityPermission.email == email,
        SharedIdentityPermission.used_at.is_(None),
        SharedIdentityPermission.expires_at > now,
    )


async def delete_ended_shared_identity_permissions(
    database_session: AsyncSession, now: datetime
) -> int:
    """Delete the permissions that are used or over.

    Args:
        database_session: The session of the hourly job.
        now: The current time.

    Returns:
        How many were deleted.
    """
    deleted_ids = await database_session.scalars(
        delete(SharedIdentityPermission)
        .where(
            or_(
                SharedIdentityPermission.used_at.is_not(None),
                SharedIdentityPermission.expires_at <= now,
            )
        )
        .returning(SharedIdentityPermission.id)
        .execution_options(synchronize_session=False)
    )
    return len(deleted_ids.all())


async def list_first_time_active_user_ids(database_session: AsyncSession) -> list[UUID]:
    """List the active accounts that may have a trial (DATA_MODEL §5).

    Billing decides about the rest: an account with a subscription row gets no
    trial. The rows stay locked until the transaction ends, so no account can
    be deleted before its trial is saved.

    Args:
        database_session: The session that also saves the trials.

    Returns:
        The ids of all active accounts with a completed profile and without an
        earlier account of the same person, in a fixed order.
    """
    user_ids = await database_session.scalars(
        select(User.id)
        .where(
            User.account_status == AccountStatus.ACTIVE,
            User.profile_completed_at.is_not(None),
            User.previous_user_id.is_(None),
        )
        .order_by(User.id)
        .with_for_update(read=True)
    )
    return list(user_ids)


async def lock_email_of_active_account(
    database_session: AsyncSession, user_id: UUID
) -> str | None:
    """Lock the row of an active account and read its email address.

    It never waits: an account that somebody changes or deletes right now gives
    `None`. It is the first lock of a transaction (MEMORY D-228).

    Args:
        database_session: The session of the caller. The lock lasts until its
            transaction ends.
        user_id: The account.

    Returns:
        The address, or `None` when the account is not active or is in use.
    """
    email: str | None = await database_session.scalar(
        select(User.email)
        .where(User.id == user_id, User.account_status == AccountStatus.ACTIVE)
        .with_for_update(read=True, skip_locked=True)
    )
    return email


async def lock_account(
    database_session: AsyncSession, user_id: UUID, *, is_shared: bool
) -> LockedAccount | None:
    """Lock the row of one account and read what decides about its rights.

    The lock lasts until the transaction ends. It is the first lock of a
    transaction (MEMORY D-228). It never waits for the foreign key of another
    row, because that takes a weaker lock.

    Args:
        database_session: The session of the caller.
        user_id: The account id.
        is_shared: `True` when the account must only stay as it is. Many
            transactions can hold this lock. `False` when it can change.

    Returns:
        The values that count once the lock is there, or `None` without a row.
    """
    # Only columns: the session can already have an older `User` object, and it
    # would keep its old values.
    result = await database_session.execute(
        select(User.account_status, User.role)
        .where(User.id == user_id)
        # `FOR SHARE` or `FOR NO KEY UPDATE`
        .with_for_update(read=is_shared, key_share=not is_shared)
    )
    row = result.one_or_none()
    if row is None:
        return None
    return LockedAccount(account_status=row.account_status, role=row.role)


async def save_stripe_customer_id(
    database_session: AsyncSession, user_id: UUID, stripe_customer_id: str
) -> str:
    """Save the customer number of an account, unless it has one already.

    Args:
        database_session: The session that holds the lock of `lock_account`.
        user_id: The account id.
        stripe_customer_id: The new number.

    Returns:
        The number that the account has now. It can be an older one.
    """
    # An existing number wins, so this never replaces one.
    number_to_keep = func.coalesce(User.stripe_customer_id, stripe_customer_id)
    result = await database_session.execute(
        update(User)
        .where(User.id == user_id)
        .values(stripe_customer_id=number_to_keep)
        .returning(number_to_keep.label("saved_customer_id"))
        .execution_options(synchronize_session=False)
    )
    return str(result.scalar_one())


async def set_account_deleted(
    database_session: AsyncSession,
    user_id: UUID,
    deleted_at: datetime,
    *,
    identity_data_retained_until: date,
) -> None:
    """Mark an account as deleted and remove its address (PRD H-05).

    The email, the identity and the customer number stay (DATA_MODEL §5).

    Args:
        database_session: The session that holds the lock of `lock_account`.
        user_id: The account id.
        deleted_at: The moment of the deletion.
        identity_data_retained_until: The last day on which the email and the
            identity stay.
    """
    await database_session.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            account_status=AccountStatus.DELETED,
            deleted_at=deleted_at,
            identity_data_retained_until=identity_data_retained_until,
            address_line_encrypted=None,
            postal_code_encrypted=None,
            city_encrypted=None,
        )
        .execution_options(synchronize_session=False)
    )


async def lock_deleted_users_without_last_day(
    database_session: AsyncSession,
) -> list[tuple[UUID, datetime | None]]:
    """Lock the deleted accounts without a last day of their identity data.

    While the locks are held, no account can be reactivated. An account that
    is reactivated just now is not in the list.

    Args:
        database_session: The session that also saves the days.

    Returns:
        The id and the moment of the deletion of each account. The moment is
        `None` when nobody saved it.
    """
    rows = await database_session.execute(
        select(User.id, User.deleted_at)
        .where(
            User.account_status == AccountStatus.DELETED,
            User.identity_data_retained_until.is_(None),
        )
        # Always the same order, so two runs never wait for each other.
        .order_by(User.id)
        .with_for_update(key_share=True)
    )
    return [(row.id, row.deleted_at) for row in rows]


async def set_identity_data_last_day(
    database_session: AsyncSession, user_id: UUID, last_day: date
) -> None:
    """Save how long the identity data of a deleted account stays.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account id.
        last_day: The last day on which the email and the identity stay.
    """
    await database_session.execute(
        update(User)
        .where(User.id == user_id)
        .values(identity_data_retained_until=last_day)
        .execution_options(synchronize_session=False)
    )


async def list_deleted_users_with_login(
    database_session: AsyncSession, *, limit: int
) -> list[UUID]:
    """List deleted accounts whose login was not disabled yet.

    Args:
        database_session: The session of the job.
        limit: The largest number of accounts.

    Returns:
        The account ids, the oldest deletion first.
    """
    user_ids = await database_session.scalars(
        select(User.id)
        .where(
            User.account_status == AccountStatus.DELETED,
            User.login_disabled_at.is_(None),
        )
        .order_by(User.deleted_at, User.id)
        .limit(limit)
    )
    return list(user_ids)


async def lock_deleted_user_with_login(
    database_session: AsyncSession, user_id: UUID
) -> bool:
    """Lock a deleted account whose login was not disabled yet.

    While the lock is held, the account cannot be reactivated. A row that
    somebody else has locked is skipped, so two runs never do the same work.

    Args:
        database_session: The session that also saves the result.
        user_id: The account id.

    Returns:
        `False` when there is nothing to do, or when the row is locked.
    """
    locked_user_id = await database_session.scalar(
        select(User.id)
        .where(
            User.id == user_id,
            User.account_status == AccountStatus.DELETED,
            User.login_disabled_at.is_(None),
        )
        .with_for_update(key_share=True, skip_locked=True)
    )
    return locked_user_id is not None


async def set_login_disabled(
    database_session: AsyncSession, user_id: UUID, login_disabled_at: datetime
) -> None:
    """Save that Supabase Auth has disabled the user of a deleted account.

    Args:
        database_session: The session that holds the lock of
            `lock_deleted_user_with_login`.
        user_id: The account id.
        login_disabled_at: The moment.
    """
    await database_session.execute(
        update(User)
        .where(User.id == user_id)
        .values(login_disabled_at=login_disabled_at)
        .execution_options(synchronize_session=False)
    )


async def user_has_verified_mfa_factor(
    database_session: AsyncSession, user_id: UUID
) -> bool:
    """Read from Supabase Auth's own table whether a user has 2FA.

    A user has 2FA when at least one factor is verified, of any type
    (SECURITY §4.1). A setup that was not finished does not count.

    Args:
        database_session: The session of the current request.
        user_id: The account id, which is also the Supabase Auth user id.

    Returns:
        `True` when the user has a verified factor.

    Raises:
        RuntimeError: Row level security of the table is active for the
            database role of the app, so the answer cannot be trusted.
    """
    # The column is a Postgres enum, which does not compare with a text
    # parameter. So the query compares its text. `one` raises when there is
    # no answer: that must never count as "no 2FA" (MEMORY D-211).
    result = await database_session.execute(
        select(
            exists().where(
                _MFA_FACTORS.c.user_id == user_id,
                cast(_MFA_FACTORS.c.status, Text) == _VERIFIED_FACTOR_STATUS,
            ),
            func.row_security_active(_MFA_FACTORS_FULL_NAME),
        )
    )
    has_verified_factor, is_row_security_active = result.one()

    # Active row level security hides rows without an error, so a user with
    # 2FA would look like a user without it. Then nobody gets an answer.
    if is_row_security_active:
        logger.error("Row level security hides the 2FA factors from the app")
        raise RuntimeError("the app cannot read the 2FA factors of all users")
    return bool(has_verified_factor)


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


async def get_locked_notification_settings(
    database_session: AsyncSession, user_id: UUID, *, is_shared: bool
) -> LockedNotificationSettings | None:
    """Lock the row of one account and read its reminder settings.

    The lock lasts until the transaction ends. It never waits for a new letter
    of the user, because its foreign key takes a weaker lock.

    Args:
        database_session: The session of the current request.
        user_id: The account id.
        is_shared: `True` when the settings must only stay the same. Many
            transactions can hold this lock. `False` when they can change.

    Returns:
        The values that count once the lock is there, or `None` without a row.
    """
    # Only columns: the session can already have an older `User` object, and it
    # would keep its old values.
    result = await database_session.execute(
        select(
            User.account_status,
            User.reminder_email_enabled,
            User.reminder_push_enabled,
            User.reminder_days_before_deadline,
        )
        .where(User.id == user_id)
        # `FOR SHARE` or `FOR NO KEY UPDATE`
        .with_for_update(read=is_shared, key_share=not is_shared)
    )
    row = result.one_or_none()
    if row is None:
        return None
    return LockedNotificationSettings(
        account_status=row.account_status,
        reminder_email_enabled=row.reminder_email_enabled,
        reminder_push_enabled=row.reminder_push_enabled,
        reminder_days_before_deadline=tuple(row.reminder_days_before_deadline),
    )


async def update_notification_settings(
    database_session: AsyncSession,
    user_id: UUID,
    *,
    reminder_email_enabled: bool,
    reminder_push_enabled: bool,
    reminder_days_before_deadline: Sequence[int],
) -> None:
    """Replace the reminder settings of one account.

    Args:
        database_session: The session of the current request. It holds the lock
            of `get_locked_notification_settings`.
        user_id: The account id.
        reminder_email_enabled: Reminders by email are on.
        reminder_push_enabled: Reminders by push message are on.
        reminder_days_before_deadline: The days before a deadline.
    """
    await database_session.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            reminder_email_enabled=reminder_email_enabled,
            reminder_push_enabled=reminder_push_enabled,
            reminder_days_before_deadline=list(reminder_days_before_deadline),
        )
    )


async def clear_identity_hash_of_purged_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Remove the identity hash from a purged account (DATA_MODEL §5).

    A new account of the same person takes over the hash, and the column is
    unique. So the hash is removed first, in the same transaction, before
    `create_user` inserts the new row.

    Args:
        database_session: The session of the current request.
        user_id: The id of the purged account.
    """
    # The UPDATE is sent at once, so the old row no longer holds the hash
    # when the INSERT runs. Only a purged row may lose its hash: the CHECK
    # `identity_hash_present_when_not_purged` needs it on every other row.
    await database_session.execute(
        update(User)
        .where(User.id == user_id, User.account_status == AccountStatus.PURGED)
        # The distinguisher belongs to the hash and goes with it.
        .values(identity_hash=None, identity_distinguisher=None)
    )


async def update_account_status(
    database_session: AsyncSession,
    user_id: UUID,
    current_status: AccountStatus,
    new_status: AccountStatus,
) -> bool:
    """Change the status of one account, but only from the expected status.

    The code check of the registration uses it for `registered` to
    `verified` (API_DESIGN §4.2).

    Args:
        database_session: The session of the current request.
        user_id: The account id.
        current_status: The status that the row must have now.
        new_status: The status that the row gets.

    Returns:
        `True` when the row changed; `False` when no row has this id and
        this status.
    """
    # The database checks the status in the same statement. So when two
    # requests come at the same moment, only the first one changes the row.
    changed_user_id = await database_session.scalar(
        update(User)
        .where(User.id == user_id, User.account_status == current_status)
        .values(account_status=new_status)
        .returning(User.id)
    )
    return changed_user_id is not None


async def update_role_of_active_user(
    database_session: AsyncSession,
    user_id: UUID,
    current_role: UserRole,
    new_role: UserRole,
) -> bool:
    """Change the role of one active account, but only from the expected role.

    It only changes an account with the status `active`, so a deleted account
    can never become an admin. The developer command `promote_user_to_admin`
    uses it for `user` to `admin` (ARCHITECTURE §7.7).

    Args:
        database_session: The session of the caller.
        user_id: The account id.
        current_role: The role that the row must have now.
        new_role: The role that the row gets.

    Returns:
        `True` when the row changed; `False` when no active row has this id
        and this role.
    """
    # The database checks the role and the status in the same statement. So
    # when the account changes at the same moment, the row stays as it is.
    changed_user_id = await database_session.scalar(
        update(User)
        .where(
            User.id == user_id,
            User.role == current_role,
            User.account_status == AccountStatus.ACTIVE,
        )
        .values(role=new_role)
        .returning(User.id)
    )
    return changed_user_id is not None


async def create_user(
    database_session: AsyncSession,
    new_user: NewUser,
    encryption_keys: EncryptionKeys,
) -> DecryptedUser:
    """Insert a new account and encrypt its identity data.

    Args:
        database_session: The session of the current request.
        new_user: The plain values of the account.
        encryption_keys: The keys; the current version is used.

    Returns:
        The new account with plain values and the database defaults.

    Raises:
        AccountTakenError: Another request has just saved this login, email or
            identity. The transaction can only be rolled back.
        IntegrityError: Another rule of the table fails.
    """
    # The associated data needs the row id before the INSERT. `users.id`
    # has no default: it is the Supabase Auth user id that the caller got
    # from the adapter (DATA_MODEL §1, MEMORY D-174). One variable for the
    # row and the encryption keeps the two the same.
    user_id = new_user.id
    identity = new_user.identity
    user = User(
        id=user_id,
        email=new_user.email,
        first_name_encrypted=_encrypt_user_text(
            identity.first_name, User.first_name_encrypted.key, user_id, encryption_keys
        ),
        last_name_encrypted=_encrypt_user_text(
            identity.last_name, User.last_name_encrypted.key, user_id, encryption_keys
        ),
        # A date is stored as ISO text, like "1990-05-17" (MEMORY D-122).
        date_of_birth_encrypted=_encrypt_user_text(
            identity.date_of_birth.isoformat(),
            User.date_of_birth_encrypted.key,
            user_id,
            encryption_keys,
        ),
        identity_hash=new_user.identity_hash,
        identity_distinguisher=new_user.identity_distinguisher,
        previous_user_id=new_user.previous_user_id,
        account_status=new_user.account_status,
        disclaimer_accepted_at=new_user.disclaimer_accepted_at,
        privacy_terms_accepted_at=new_user.privacy_terms_accepted_at,
    )

    # The flush sends the INSERT; `eager_defaults` reads back the customer
    # number and the other defaults. A repository never commits (RULES §4.2).
    database_session.add(user)
    await _flush_account(database_session, _NEW_ACCOUNT_RACE_CONSTRAINT_NAMES)

    # The plain values come from the caller, so nothing is decrypted again.
    # A new account has no address yet.
    return _build_decrypted_user(user, identity, None)


async def get_decrypted_user_by_id(
    database_session: AsyncSession,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
) -> DecryptedUser | None:
    """Load one account and decrypt its identity data and address.

    Args:
        database_session: The session of the current request.
        user_id: The account id.
        encryption_keys: The keys; the version in each value picks the key.

    Returns:
        The account with plain values, or `None` when no row has this id.

    Raises:
        DecryptionFailedError: A stored value was changed or moved to
            another table, column or row.
    """
    user = await get_user_by_id(database_session, user_id)
    if user is None:
        return None

    return _build_decrypted_user(
        user,
        _decrypt_identity(user, encryption_keys),
        _decrypt_address(user, encryption_keys),
    )


async def update_user_identity(
    database_session: AsyncSession,
    user_id: UUID,
    identity: UserIdentity,
    identity_hash: str,
    encryption_keys: EncryptionKeys,
) -> DecryptedUser | None:
    """Replace the names, the date of birth and the identity hash.

    The caller computes the new hash and runs the duplicate check first
    (DATA_MODEL §5).

    Args:
        database_session: The session of the current request.
        user_id: The account id.
        identity: The new first name, last name and date of birth.
        identity_hash: The hash of the new identity.
        encryption_keys: The keys; the current version is used.

    Returns:
        The changed account, or `None` when no row has this id.

    Raises:
        AccountTakenError: Another request has just saved the same identity.
            The transaction can only be rolled back.
        IntegrityError: Another rule of the table fails.
    """
    user = await get_user_by_id(database_session, user_id)
    if user is None:
        return None

    # Encrypt the new values with the id of the stored row (MEMORY D-122).
    user.first_name_encrypted = _encrypt_user_text(
        identity.first_name, User.first_name_encrypted.key, user.id, encryption_keys
    )
    user.last_name_encrypted = _encrypt_user_text(
        identity.last_name, User.last_name_encrypted.key, user.id, encryption_keys
    )
    user.date_of_birth_encrypted = _encrypt_user_text(
        identity.date_of_birth.isoformat(),
        User.date_of_birth_encrypted.key,
        user.id,
        encryption_keys,
    )
    # A distinguisher is only for the hash it was given for. Another spelling of
    # the same identity has the same hash and keeps it (MEMORY D-375).
    if user.identity_hash != identity_hash:
        user.identity_distinguisher = None
    user.identity_hash = identity_hash
    await _flush_account(database_session, _IDENTITY_CHANGE_RACE_CONSTRAINT_NAMES)

    # The new identity comes from the arguments; only the address, which
    # did not change, is decrypted from the row.
    return _build_decrypted_user(
        user, identity, _decrypt_address(user, encryption_keys)
    )


async def update_user_address(
    database_session: AsyncSession,
    user_id: UUID,
    address: UserAddress,
    encryption_keys: EncryptionKeys,
) -> DecryptedUser | None:
    """Replace the postal address.

    Args:
        database_session: The session of the current request.
        user_id: The account id.
        address: The new address.
        encryption_keys: The keys; the current version is used.

    Returns:
        The changed account, or `None` when no row has this id.
    """
    user = await get_user_by_id(database_session, user_id)
    if user is None:
        return None

    # Encrypt the new values with the id of the stored row (MEMORY D-122).
    user.address_line_encrypted = _encrypt_user_text(
        address.address_line, User.address_line_encrypted.key, user.id, encryption_keys
    )
    user.postal_code_encrypted = _encrypt_user_text(
        address.postal_code, User.postal_code_encrypted.key, user.id, encryption_keys
    )
    user.city_encrypted = _encrypt_user_text(
        address.city, User.city_encrypted.key, user.id, encryption_keys
    )
    await database_session.flush()

    # The new address comes from the arguments; only the identity, which
    # did not change, is decrypted from the row.
    return _build_decrypted_user(
        user, _decrypt_identity(user, encryption_keys), address
    )


async def complete_user_profile(
    database_session: AsyncSession,
    user_id: UUID,
    address: UserAddress,
    completed_at: datetime,
    encryption_keys: EncryptionKeys,
) -> DecryptedUser | None:
    """Save the address of a `verified` account and make it `active`.

    The database checks the status in the same statement. So when two
    requests come at the same moment, only the first one changes the row
    (DATA_MODEL §11). An older `profile_completed_at` is kept: a reactivated
    account enters its address again, but its first completion stays.

    Args:
        database_session: The session of the current request.
        user_id: The account id.
        address: The new address.
        completed_at: The time of the completion, from the app clock.
        encryption_keys: The keys; the current version is used.

    Returns:
        The changed account, or `None` when no row has this id and the
        status `verified`.
    """
    # Encrypt the new values with the id of the row (MEMORY D-122).
    changed_user_id = await database_session.scalar(
        update(User)
        .where(User.id == user_id, User.account_status == AccountStatus.VERIFIED)
        .values(
            address_line_encrypted=_encrypt_user_text(
                address.address_line,
                User.address_line_encrypted.key,
                user_id,
                encryption_keys,
            ),
            postal_code_encrypted=_encrypt_user_text(
                address.postal_code,
                User.postal_code_encrypted.key,
                user_id,
                encryption_keys,
            ),
            city_encrypted=_encrypt_user_text(
                address.city, User.city_encrypted.key, user_id, encryption_keys
            ),
            account_status=AccountStatus.ACTIVE,
            profile_completed_at=func.coalesce(User.profile_completed_at, completed_at),
        )
        .returning(User.id)
    )
    if changed_user_id is None:
        return None

    # The UPDATE runs through the session, which by default refreshes a row it
    # already holds (synchronize_session); load the row to build the answer.
    users = await database_session.scalars(select(User).where(User.id == user_id))
    user = users.one()
    return _build_decrypted_user(
        user, _decrypt_identity(user, encryption_keys), address
    )


async def _flush_account(
    database_session: AsyncSession, race_constraint_names: frozenset[str]
) -> None:
    try:
        await database_session.flush()
    except IntegrityError as error:
        if get_broken_constraint_name(error) not in race_constraint_names:
            raise
    else:
        return
    # Outside the `except`, so the new error does not carry the old one: the
    # text of the database holds the email or the hash (SECURITY §15).
    raise AccountTakenError


def _build_decrypted_user(
    user: User, identity: UserIdentity | None, address: UserAddress | None
) -> DecryptedUser:
    # Copy the plain columns and add the plain identity and address.
    return DecryptedUser(
        id=user.id,
        customer_number=user.customer_number,
        email=user.email,
        first_name=None if identity is None else identity.first_name,
        last_name=None if identity is None else identity.last_name,
        date_of_birth=None if identity is None else identity.date_of_birth,
        identity_hash=user.identity_hash,
        previous_user_id=user.previous_user_id,
        address_line=None if address is None else address.address_line,
        postal_code=None if address is None else address.postal_code,
        city=None if address is None else address.city,
        account_status=user.account_status,
        role=user.role,
        stripe_customer_id=user.stripe_customer_id,
        reminder_email_enabled=user.reminder_email_enabled,
        reminder_push_enabled=user.reminder_push_enabled,
        reminder_days_before_deadline=tuple(user.reminder_days_before_deadline),
        disclaimer_accepted_at=user.disclaimer_accepted_at,
        privacy_terms_accepted_at=user.privacy_terms_accepted_at,
        profile_completed_at=user.profile_completed_at,
        last_login_at=user.last_login_at,
        inactivity_warning_sent_at=user.inactivity_warning_sent_at,
        inactivity_final_warning_sent_at=user.inactivity_final_warning_sent_at,
        deleted_at=user.deleted_at,
        identity_data_retained_until=user.identity_data_retained_until,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def _decrypt_identity(
    user: User, encryption_keys: EncryptionKeys
) -> UserIdentity | None:
    # A purged account has no identity data left (DATA_MODEL §5).
    if (
        user.first_name_encrypted is None
        or user.last_name_encrypted is None
        or user.date_of_birth_encrypted is None
    ):
        return None

    # The date was stored as ISO text (MEMORY D-122).
    date_of_birth_text = _decrypt_user_text(
        user.date_of_birth_encrypted,
        User.date_of_birth_encrypted.key,
        user.id,
        encryption_keys,
    )
    return UserIdentity(
        first_name=_decrypt_user_text(
            user.first_name_encrypted,
            User.first_name_encrypted.key,
            user.id,
            encryption_keys,
        ),
        last_name=_decrypt_user_text(
            user.last_name_encrypted,
            User.last_name_encrypted.key,
            user.id,
            encryption_keys,
        ),
        date_of_birth=date.fromisoformat(date_of_birth_text),
    )


def _decrypt_address(user: User, encryption_keys: EncryptionKeys) -> UserAddress | None:
    # The address is empty before profile completion and after deletion.
    if (
        user.address_line_encrypted is None
        or user.postal_code_encrypted is None
        or user.city_encrypted is None
    ):
        return None

    return UserAddress(
        address_line=_decrypt_user_text(
            user.address_line_encrypted,
            User.address_line_encrypted.key,
            user.id,
            encryption_keys,
        ),
        postal_code=_decrypt_user_text(
            user.postal_code_encrypted,
            User.postal_code_encrypted.key,
            user.id,
            encryption_keys,
        ),
        city=_decrypt_user_text(
            user.city_encrypted, User.city_encrypted.key, user.id, encryption_keys
        ),
    )


def _encrypt_user_text(
    plaintext: str, column_name: str, user_id: UUID, encryption_keys: EncryptionKeys
) -> bytes:
    # The value is bound to the table, the column and the row (MEMORY D-122).
    return encrypt_text_column_value(
        plaintext, User.__tablename__, column_name, user_id, encryption_keys
    )


def _decrypt_user_text(
    encrypted_value: bytes,
    column_name: str,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
) -> str:
    # The same table, column and row as on write, or decryption fails.
    return decrypt_text_column_value(
        encrypted_value, User.__tablename__, column_name, user_id, encryption_keys
    )


async def replace_reactivation_code(
    database_session: AsyncSession,
    user_id: UUID,
    code_hash: str,
    expires_at: datetime,
) -> ReactivationCode:
    """Store a new reactivation code for a user (DATA_MODEL §3.1).

    One row per user (MEMORY D-196). When the user already has a row, the
    new hash and expiry time overwrite it, and `used_at` and
    `failed_attempt_count` start again, so the old code's state never
    carries over. The caller commits.

    Args:
        database_session: The session of the current request.
        user_id: The account that gets the code.
        code_hash: The HMAC of the code from `build_reactivation_code_hash`.
        expires_at: When the code stops working.

    Returns:
        The stored row, as the database holds it after the write.
    """
    statement = (
        postgresql_insert(ReactivationCode)
        .values(user_id=user_id, code_hash=code_hash, expires_at=expires_at)
        .on_conflict_do_update(
            index_elements=[ReactivationCode.user_id],
            set_={
                "code_hash": code_hash,
                "expires_at": expires_at,
                "used_at": None,
                "failed_attempt_count": 0,
            },
        )
        .returning(ReactivationCode)
    )
    result = await database_session.scalars(
        statement, execution_options={"populate_existing": True}
    )
    return result.one()


async def get_reactivation_code_by_user_id(
    database_session: AsyncSession, user_id: UUID
) -> ReactivationCode | None:
    """Read the reactivation code of one user (DATA_MODEL §3.1).

    Args:
        database_session: The session of the current request.
        user_id: The account whose code is read.

    Returns:
        The row, or `None` when the user has no code.
    """
    return await database_session.scalar(
        select(ReactivationCode).where(ReactivationCode.user_id == user_id)
    )
