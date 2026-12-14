"""Database queries of the `users` feature (ARCHITECTURE §5, RULES §4.1).

A repository only reads and writes rows. It never commits: the request's
`DatabaseSession` commits once at the end (RULES §4.2).

Names, the date of birth and the address are encrypted here on write and
decrypted here on read, with `core/encryption.py` (RULES §4.1). Services see
only plain values. Each value is bound to its table, column and row id
(MEMORY D-122).
"""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import (
    EncryptionKeys,
    decrypt_text_column_value,
    encrypt_text_column_value,
)
from app.features.users.constants import AccountStatus, UserRole
from app.features.users.models import (
    ReactivationCode,
    User,
    UserAuthorityReferenceNumber,
)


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
    """

    id: UUID
    email: str
    identity: UserIdentity
    identity_hash: str
    previous_user_id: UUID | None
    account_status: AccountStatus
    disclaimer_accepted_at: datetime
    privacy_terms_accepted_at: datetime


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


async def get_user_by_id(database_session: AsyncSession, user_id: UUID) -> User | None:
    """Load one account by its id.

    Args:
        database_session: The session of the current request.
        user_id: The account id, which is also the Supabase Auth user id.

    Returns:
        The account, or `None` when no row has this id.
    """
    return await database_session.scalar(select(User).where(User.id == user_id))


async def get_user_by_identity_hash(
    database_session: AsyncSession, identity_hash: str
) -> User | None:
    """Load the account that holds an identity hash (DATA_MODEL §5).

    The registration uses it for the duplicate check (PRD A-07). The
    column is unique, so at most one row matches. A purged account keeps
    its hash until a new account of the same person takes it over.

    Args:
        database_session: The session of the current request.
        identity_hash: The result of `build_identity_hash` (SECURITY §5.4).

    Returns:
        The account, or `None` when no row has this hash.
    """
    return await database_session.scalar(
        select(User).where(User.identity_hash == identity_hash)
    )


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
        .values(identity_hash=None)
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
        previous_user_id=new_user.previous_user_id,
        account_status=new_user.account_status,
        disclaimer_accepted_at=new_user.disclaimer_accepted_at,
        privacy_terms_accepted_at=new_user.privacy_terms_accepted_at,
    )

    # The flush sends the INSERT; `eager_defaults` reads back the customer
    # number and the other defaults. A repository never commits (RULES §4.2).
    database_session.add(user)
    await database_session.flush()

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
    user.identity_hash = identity_hash
    await database_session.flush()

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


# The unique pair of `UserAuthorityReferenceNumber`. Only this error means that
# the number exists already (MEMORY D-201).
_REFERENCE_NUMBER_UNIQUE_PAIR_NAME = (
    "uq_user_authority_reference_numbers_user_id_authority_id"
)


@dataclass(frozen=True, kw_only=True)
class DecryptedReferenceNumber:
    """One reference number with its plain value.

    Each attribute is the column of the same name; `reference_number` is the
    plain text of `reference_number_encrypted`.
    """

    id: UUID
    authority_id: UUID
    reference_label: str
    reference_number: str
    updated_at: datetime


async def list_decrypted_reference_numbers_by_user_id(
    database_session: AsyncSession, user_id: UUID, encryption_keys: EncryptionKeys
) -> list[DecryptedReferenceNumber]:
    """Read all reference numbers of one user, with plain values.

    Args:
        database_session: The session of the current request.
        user_id: The account whose numbers are read.
        encryption_keys: Decrypt the numbers.

    Returns:
        The numbers, in no fixed order; the service sorts them (MEMORY D-201).
    """
    reference_number_rows = await database_session.scalars(
        select(UserAuthorityReferenceNumber).where(
            UserAuthorityReferenceNumber.user_id == user_id
        )
    )
    return [
        _build_decrypted_reference_number(reference_number_row, encryption_keys)
        for reference_number_row in reference_number_rows
    ]


async def create_reference_number(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    authority_id: UUID,
    reference_label: str,
    reference_number: str,
    encryption_keys: EncryptionKeys,
) -> DecryptedReferenceNumber | None:
    """Save a new reference number, encrypted with its own row id.

    The id is made here, because the encryption binds the value to the row
    (MEMORY D-201). A savepoint holds the INSERT, so a duplicate undoes only
    the INSERT, and the session stays usable.

    Args:
        database_session: The session of the current request.
        user_id: The account that owns the number.
        authority_id: The authority of the number.
        reference_label: The name of the number, already trimmed.
        reference_number: The plain number, already trimmed.
        encryption_keys: Encrypt the number.

    Returns:
        The new number with plain values, or `None` when the user has a
        number for this authority already.

    Raises:
        IntegrityError: Another constraint fails, for example an unknown
            authority.
    """
    reference_number_id = uuid4()
    reference_number_row = UserAuthorityReferenceNumber(
        id=reference_number_id,
        user_id=user_id,
        authority_id=authority_id,
        reference_label=reference_label,
        reference_number_encrypted=_encrypt_reference_number(
            reference_number, reference_number_id, encryption_keys
        ),
    )
    try:
        async with database_session.begin_nested():
            database_session.add(reference_number_row)
            await database_session.flush()
    except IntegrityError as error:
        # `error.orig` holds only the database message; `str(error)` would
        # also hold the SQL parameters. Neither text is logged.
        if _REFERENCE_NUMBER_UNIQUE_PAIR_NAME not in str(error.orig):
            raise
        return None
    return DecryptedReferenceNumber(
        id=reference_number_id,
        authority_id=authority_id,
        reference_label=reference_label,
        reference_number=reference_number,
        updated_at=reference_number_row.updated_at,
    )


async def get_decrypted_reference_number_by_id(
    database_session: AsyncSession,
    *,
    reference_number_id: UUID,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
) -> DecryptedReferenceNumber | None:
    """Read one reference number of one user, with its plain value.

    Args:
        database_session: The session of the current request.
        reference_number_id: The id of the number.
        user_id: The account that must own the number.
        encryption_keys: Decrypt the number.

    Returns:
        The number, or `None` when it does not exist or another user owns it.
    """
    reference_number_row = await database_session.scalar(
        select(UserAuthorityReferenceNumber).where(
            UserAuthorityReferenceNumber.id == reference_number_id,
            UserAuthorityReferenceNumber.user_id == user_id,
        )
    )
    if reference_number_row is None:
        return None
    return _build_decrypted_reference_number(reference_number_row, encryption_keys)


async def update_reference_number(
    database_session: AsyncSession,
    *,
    reference_number_id: UUID,
    user_id: UUID,
    reference_label: str | None,
    reference_number: str | None,
    encryption_keys: EncryptionKeys,
) -> DecryptedReferenceNumber | None:
    """Change the label or the number of one reference number of one user.

    A sent number is encrypted again with the same row id (MEMORY D-122); a
    missing one keeps the stored value. RETURNING gives the `updated_at` of the
    trigger and also refreshes a row the session holds; `populate_existing`
    stays to keep that explicit (MEMORY D-202).
    The caller sends at least one value.

    Args:
        database_session: The session of the current request.
        reference_number_id: The id of the number.
        user_id: The account that must own the number.
        reference_label: The new name, already trimmed, or `None` to keep it.
        reference_number: The new plain number, already trimmed, or `None` to
            keep it.
        encryption_keys: Encrypt the new number and decrypt the stored one.

    Returns:
        The changed number with plain values, or `None` when it does not exist
        or another user owns it.
    """
    changed_values: dict[str, object] = {}
    if reference_label is not None:
        changed_values["reference_label"] = reference_label
    if reference_number is not None:
        changed_values["reference_number_encrypted"] = _encrypt_reference_number(
            reference_number, reference_number_id, encryption_keys
        )
    reference_number_row = await database_session.scalar(
        update(UserAuthorityReferenceNumber)
        .where(
            UserAuthorityReferenceNumber.id == reference_number_id,
            UserAuthorityReferenceNumber.user_id == user_id,
        )
        .values(changed_values)
        .returning(UserAuthorityReferenceNumber),
        # RETURNING already refreshes a held row; kept to state the intent.
        execution_options={"populate_existing": True},
    )
    if reference_number_row is None:
        return None
    return _build_decrypted_reference_number(reference_number_row, encryption_keys)


async def delete_reference_number(
    database_session: AsyncSession, *, reference_number_id: UUID, user_id: UUID
) -> bool:
    """Delete one reference number of one user.

    Args:
        database_session: The session of the current request.
        reference_number_id: The id of the number.
        user_id: The account that must own the number.

    Returns:
        `True` when the number was deleted, `False` when it does not exist or
        another user owns it.
    """
    deleted_reference_number_id = await database_session.scalar(
        delete(UserAuthorityReferenceNumber)
        .where(
            UserAuthorityReferenceNumber.id == reference_number_id,
            UserAuthorityReferenceNumber.user_id == user_id,
        )
        .returning(UserAuthorityReferenceNumber.id)
    )
    return deleted_reference_number_id is not None


def _build_decrypted_reference_number(
    reference_number_row: UserAuthorityReferenceNumber, encryption_keys: EncryptionKeys
) -> DecryptedReferenceNumber:
    return DecryptedReferenceNumber(
        id=reference_number_row.id,
        authority_id=reference_number_row.authority_id,
        reference_label=reference_number_row.reference_label,
        reference_number=_decrypt_reference_number(
            reference_number_row.reference_number_encrypted,
            reference_number_row.id,
            encryption_keys,
        ),
        updated_at=reference_number_row.updated_at,
    )


def _encrypt_reference_number(
    plaintext: str, reference_number_id: UUID, encryption_keys: EncryptionKeys
) -> bytes:
    # The value is bound to the table, the column and the row (MEMORY D-122).
    return encrypt_text_column_value(
        plaintext,
        UserAuthorityReferenceNumber.__tablename__,
        UserAuthorityReferenceNumber.reference_number_encrypted.key,
        reference_number_id,
        encryption_keys,
    )


def _decrypt_reference_number(
    encrypted_value: bytes, reference_number_id: UUID, encryption_keys: EncryptionKeys
) -> str:
    # The same table, column and row as on write, or decryption fails.
    return decrypt_text_column_value(
        encrypted_value,
        UserAuthorityReferenceNumber.__tablename__,
        UserAuthorityReferenceNumber.reference_number_encrypted.key,
        reference_number_id,
        encryption_keys,
    )
