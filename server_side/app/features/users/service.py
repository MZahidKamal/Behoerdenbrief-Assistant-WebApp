"""Business rules of the `users` feature (ARCHITECTURE §4.2, §5).

The registration: first the service checks if the person already has an
account (PRD A-07, A-10; ARCHITECTURE §7.8). If not, it creates the login in
Supabase Auth and then the `users` row with the same id.

The service gets its repository as a parameter (RULES §4.1). The real caller
passes the module `app.features.users.repository`, which matches the
`UsersRepository` protocol; tests pass a fake.

The code check of the registration changes the status first and then asks
Supabase Auth, in the request's one transaction (API_DESIGN §4.2).

A new signup code is sent only for a `registered` account. The answer is the
same for every email, so it never shows whether an account exists
(API_DESIGN §4.2, MEMORY D-192).

A password reset email is sent only for a `verified` or `active` account, with
the same answer for every email (API_DESIGN §4.2, MEMORY D-193). The new
password is set later through `POST /api/v1/me/password` (MEMORY D-170).
"""

import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Protocol
from uuid import UUID

from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import Clock
from app.core.email_rate_limit_identifier import build_email_identifier
from app.core.encryption import EncryptionKeys, build_identity_hash
from app.core.rate_limit import RateLimit, RateLimiter
from app.core.security import (
    EMAIL_OTP_AUTHENTICATION_METHOD,
    RECENT_LOGIN_LIFETIME,
    InvalidTokenError,
    RecentLoginRequiredError,
    VerifiedAccessToken,
)
from app.features.authorities.service import AuthoritySummary
from app.features.users.constants import (
    AccountStatus,
    PasswordChangeRefusalReason,
    PasswordResetSkipReason,
    ProfileChangeRefusalReason,
    RegistrationRefusalReason,
    RegistrationVerificationRefusalReason,
    UserRole,
    VerificationCodeResendSkipReason,
)
from app.features.users.exceptions import (
    InvalidVerificationCodeError,
    PasswordChangeServiceUnavailableError,
    PasswordRejectedError,
    PossibleExistingAccountError,
    ReactivationAvailableError,
    ReferenceNumberExistsError,
    ReferenceNumberNotFoundError,
    RegistrationServiceUnavailableError,
)
from app.features.users.identity_normalisation import (
    normalise_date_of_birth,
    normalise_name,
)
from app.features.users.models import User
from app.features.users.repository import (
    DecryptedReferenceNumber,
    DecryptedUser,
    NewUser,
    UserAddress,
    UserIdentity,
)
from app.integrations.authentication import base as authentication_base
from app.integrations.leaked_passwords.base import LeakedPasswordChecker

logger = logging.getLogger(__name__)

# Only an account that can log in with a password gets a reset email; every
# other status, also one added later, gets none (MEMORY D-193).
PASSWORD_RESET_ALLOWED_ACCOUNT_STATUSES: Final = (
    AccountStatus.VERIFIED,
    AccountStatus.ACTIVE,
)


class UsersRepository(Protocol):
    """The queries and writes that the registration needs (RULES §4.1).

    The module `app.features.users.repository` matches this protocol, so the
    real caller passes the module itself (PEP 544: a module can implement a
    protocol). Tests pass `FakeUsersRepository`.
    """

    async def get_user_by_identity_hash(
        self, database_session: AsyncSession, identity_hash: str
    ) -> User | None:
        """Load the account that holds an identity hash, or `None`."""
        ...

    async def get_user_by_email(
        self, database_session: AsyncSession, email: str
    ) -> User | None:
        """Load the account that uses a lowercase email, or `None`."""
        ...

    async def clear_identity_hash_of_purged_user(
        self, database_session: AsyncSession, user_id: UUID
    ) -> None:
        """Remove the identity hash from a purged account."""
        ...

    async def create_user(
        self,
        database_session: AsyncSession,
        new_user: NewUser,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser:
        """Insert a new account and encrypt its identity data."""
        ...

    async def update_account_status(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        current_status: AccountStatus,
        new_status: AccountStatus,
    ) -> bool:
        """Change the status of one account, only from the expected status."""
        ...


@dataclass(frozen=True, kw_only=True)
class RegistrationDecision:
    """The result of an allowed registration; T-396 creates the account from it.

    Attributes:
        email: The email in lowercase, as it will be stored (MEMORY D-174).
        identity_hash: The hash of the normalised identity (SECURITY §5.4).
            It is built once here, and T-396 stores it.
        previous_user_id: `None` for a new person. After a purge, the id of
            the purged account: the new account takes over its hash and gets
            no trial (DATA_MODEL §5, PRD A-10).
    """

    email: str
    identity_hash: str
    previous_user_id: UUID | None


async def decide_registration(
    database_session: AsyncSession,
    email: str,
    identity: UserIdentity,
    *,
    users_repository: UsersRepository,
    identity_hash_key: SecretBytes,
) -> RegistrationDecision:
    """Decide if a registration may create an account (ARCHITECTURE §7.8).

    The identity is checked first, then the email. So a deleted account with
    the same email still gets the reactivation offer (MEMORY D-186).

    Args:
        database_session: The session of the current request.
        email: The email as the user typed it.
        identity: First name, last name and date of birth as typed.
        users_repository: The queries: the module `repository` or a fake.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).

    Returns:
        The decision for an allowed registration.

    Raises:
        ReactivationAvailableError: The identity matches a deleted account.
        PossibleExistingAccountError: The identity matches an account that
            is not deleted or purged, or another account uses the email.
        ValueError: A name is empty after normalisation (MEMORY D-123).
    """
    # The stored email is always lowercase (MEMORY D-174), so the lookup and
    # the stored value use the same form.
    lowercase_email = email.lower()

    # The same person, typed in different ways, gives the same hash
    # (MEMORY D-123, D-124).
    identity_hash = _build_identity_hash_of_identity(identity, identity_hash_key)

    previous_user_id: UUID | None = None
    matching_user = await users_repository.get_user_by_identity_hash(
        database_session, identity_hash
    )
    if matching_user is not None:
        if matching_user.account_status == AccountStatus.DELETED:
            _log_refused_registration(
                RegistrationRefusalReason.IDENTITY_MATCHES_DELETED_ACCOUNT
            )
            raise ReactivationAvailableError

        # Every status except `purged` blocks, also a status added later, so
        # an unknown status fails closed (MEMORY D-186).
        if matching_user.account_status != AccountStatus.PURGED:
            _log_refused_registration(
                RegistrationRefusalReason.IDENTITY_MATCHES_ACCOUNT
            )
            raise PossibleExistingAccountError

        # The old account's identity data was purged: the person may
        # register again, without a trial (PRD A-10, DATA_MODEL §5).
        previous_user_id = matching_user.id

    # A deleted account keeps its email, so this finds it too (DATA_MODEL §5).
    user_with_same_email = await users_repository.get_user_by_email(
        database_session, lowercase_email
    )
    if user_with_same_email is not None:
        _log_refused_registration(RegistrationRefusalReason.EMAIL_IS_USED)
        raise PossibleExistingAccountError

    return RegistrationDecision(
        email=lowercase_email,
        identity_hash=identity_hash,
        previous_user_id=previous_user_id,
    )


async def register_user(
    database_session: AsyncSession,
    email: str,
    password: SecretStr,
    identity: UserIdentity,
    *,
    users_repository: UsersRepository,
    authentication_adapter: authentication_base.AuthenticationAdapter,
    leaked_password_checker: LeakedPasswordChecker,
    identity_hash_key: SecretBytes,
    encryption_keys: EncryptionKeys,
    clock: Clock,
) -> DecryptedUser:
    """Register a person: decide, check the password, create the login, store.

    The login in Supabase Auth comes first, because its id becomes `users.id`
    (ARCHITECTURE §7.8). If the insert fails later, the request rolls back and
    the unconfirmed login stays; a new sign-up with the same email gets the
    same id back from Supabase Auth (MEMORY K-55).

    Args:
        database_session: The session of the current request; it commits
            once at the end (RULES §4.2).
        email: The email as the user typed it.
        password: The password; it goes only to Supabase Auth.
        identity: First name, last name and date of birth as typed.
        users_repository: The queries and writes: the module `repository` or
            a fake.
        authentication_adapter: The authentication service or a fake.
        leaked_password_checker: The leaked-password service or a fake.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).
        encryption_keys: The keys for the identity columns.
        clock: Gives the time of both consents.

    Returns:
        The new account with plain values and the status `registered`.

    Raises:
        ReactivationAvailableError: The identity matches a deleted account.
        PossibleExistingAccountError: The identity or the email is already
            used, or Supabase Auth already has a user with this email.
        PasswordRejectedError: The password is in a leaked-password list, or
            Supabase Auth refuses it.
        RegistrationServiceUnavailableError: Supabase Auth cannot be reached.
        ValueError: A name is empty after normalisation (MEMORY D-123).
    """
    registration_decision = await decide_registration(
        database_session,
        email,
        identity,
        users_repository=users_repository,
        identity_hash_key=identity_hash_key,
    )

    # After the decision, so a refused registration costs no outside call;
    # before Supabase Auth, so a leaked password never creates a login
    # (MEMORY D-189). When the service is down, the checker allows the
    # password itself (MEMORY D-188).
    if await leaked_password_checker.is_password_leaked(password):
        _log_refused_registration(RegistrationRefusalReason.PASSWORD_IS_LEAKED)
        raise PasswordRejectedError

    # The adapter errors become the answers of API_DESIGN §4.2.
    try:
        user_id = await authentication_adapter.create_unconfirmed_user(
            registration_decision.email, password
        )
    except authentication_base.EmailAlreadyRegisteredError as error:
        _log_refused_registration(
            RegistrationRefusalReason.EMAIL_IS_REGISTERED_IN_AUTHENTICATION
        )
        raise PossibleExistingAccountError from error
    except authentication_base.PasswordRejectedError as error:
        raise PasswordRejectedError from error
    except authentication_base.AuthenticationServiceUnavailableError as error:
        raise RegistrationServiceUnavailableError from error

    # After a purge, the old row gives up the hash first, in the same
    # transaction, so the unique column never holds it twice (DATA_MODEL §5).
    if registration_decision.previous_user_id is not None:
        await users_repository.clear_identity_hash_of_purged_user(
            database_session, registration_decision.previous_user_id
        )

    # Both consents come from the same form, so they share one time.
    consent_time = clock.now()
    new_user = NewUser(
        id=user_id,
        email=registration_decision.email,
        identity=identity,
        identity_hash=registration_decision.identity_hash,
        previous_user_id=registration_decision.previous_user_id,
        account_status=AccountStatus.REGISTERED,
        disclaimer_accepted_at=consent_time,
        privacy_terms_accepted_at=consent_time,
    )
    return await users_repository.create_user(
        database_session, new_user, encryption_keys
    )


async def verify_registration(
    database_session: AsyncSession,
    email: str,
    code: str,
    *,
    users_repository: UsersRepository,
    authentication_adapter: authentication_base.AuthenticationAdapter,
    rate_limiter: RateLimiter,
    verification_code_rate_limit: RateLimit,
    rate_limit_hash_key: bytes,
) -> None:
    """Confirm the email of a new account with the signup code.

    The status changes first, in the request's transaction, and then
    Supabase Auth checks the code. Any error after the change rolls it back,
    so a refused code leaves the account `registered` (API_DESIGN §4.2).

    Args:
        database_session: The session of the current request; it commits
            once at the end, or rolls back on any error (RULES §4.2).
        email: The email as the user typed it.
        code: The 6-digit code from the email.
        users_repository: The queries and writes: the module `repository` or
            a fake.
        authentication_adapter: The authentication service or a fake.
        rate_limiter: Counts the code checks per email (SECURITY §11).
        verification_code_rate_limit: The group `verification_code_email`.
        rate_limit_hash_key: The key that turns the email into the counter
            identifier, so Redis never holds the email (MEMORY D-191).

    Raises:
        RateLimitExceededError: This email had too many code checks in the
            current window (`429 rate_limited`, MEMORY D-191).
        RateLimitServiceUnavailableError: The counter store is down; this
            limit fails closed (`503 service_unavailable`).
        InvalidVerificationCodeError: No account has this email, the account
            is not `registered`, or the code is wrong, expired or used.
        RegistrationServiceUnavailableError: Supabase Auth cannot be reached.
    """
    # The stored email is always lowercase (MEMORY D-174).
    lowercase_email = email.lower()

    # Count every check of this email before any lookup, also for an email
    # without an account, so a `429` never tells whether an account exists.
    # All IP addresses share this counter (MEMORY D-191, K-48).
    await rate_limiter.check_rate_limit(
        verification_code_rate_limit,
        build_email_identifier(lowercase_email, rate_limit_hash_key),
    )

    user = await users_repository.get_user_by_email(database_session, lowercase_email)
    if user is None:
        _log_refused_verification(RegistrationVerificationRefusalReason.NO_ACCOUNT)
        raise InvalidVerificationCodeError

    # Before the code check, so Supabase Auth never confirms an email whose
    # row cannot change. A refused code rolls this change back.
    status_was_changed = await users_repository.update_account_status(
        database_session, user.id, AccountStatus.REGISTERED, AccountStatus.VERIFIED
    )
    if not status_was_changed:
        _log_refused_verification(
            RegistrationVerificationRefusalReason.ACCOUNT_NOT_AWAITING_VERIFICATION
        )
        raise InvalidVerificationCodeError

    # The adapter errors become the answers of API_DESIGN §4.2.
    try:
        await authentication_adapter.verify_signup_code(lowercase_email, code)
    except authentication_base.VerificationCodeInvalidError as error:
        _log_refused_verification(
            RegistrationVerificationRefusalReason.VERIFICATION_CODE_INVALID
        )
        raise InvalidVerificationCodeError from error
    except authentication_base.AuthenticationServiceUnavailableError as error:
        raise RegistrationServiceUnavailableError from error


async def resend_registration_verification_code(
    database_session: AsyncSession,
    email: str,
    *,
    users_repository: UsersRepository,
    authentication_adapter: authentication_base.AuthenticationAdapter,
    rate_limiter: RateLimiter,
    verification_code_resend_rate_limit: RateLimit,
    rate_limit_hash_key: bytes,
) -> None:
    """Send a new signup code, but only for a `registered` account.

    The caller answers `202` whenever this returns, so the answer never shows
    whether an account exists (API_DESIGN §4.2, MEMORY D-192).

    Args:
        database_session: The session of the current request; nothing is
            written.
        email: The email as the user typed it.
        users_repository: The queries: the module `repository` or a fake.
        authentication_adapter: The authentication service or a fake.
        rate_limiter: Counts the resend requests per email (SECURITY §11).
        verification_code_resend_rate_limit: The group
            `verification_code_resend_email`.
        rate_limit_hash_key: The key that turns the email into the counter
            identifier, so Redis never holds the email (MEMORY D-191).

    Raises:
        RateLimitExceededError: This email had too many resend requests in
            the current window (`429 rate_limited`, MEMORY D-192).
        RateLimitServiceUnavailableError: The counter store is down; this
            limit fails closed (`503 service_unavailable`).
    """
    # The stored email is always lowercase (MEMORY D-174).
    lowercase_email = email.lower()

    # Count every request for this email before any lookup, also for an
    # email without an account, so a `429` never tells whether an account
    # exists. All IP addresses share this counter (MEMORY D-192).
    await rate_limiter.check_rate_limit(
        verification_code_resend_rate_limit,
        build_email_identifier(lowercase_email, rate_limit_hash_key),
    )

    user = await users_repository.get_user_by_email(database_session, lowercase_email)
    if user is None:
        _log_skipped_verification_code_resend(
            VerificationCodeResendSkipReason.NO_ACCOUNT
        )
        return

    # Only an account that waits for its code gets a new one. Every other
    # status, also one added later, sends nothing (fails closed).
    if user.account_status != AccountStatus.REGISTERED:
        _log_skipped_verification_code_resend(
            VerificationCodeResendSkipReason.ACCOUNT_NOT_AWAITING_VERIFICATION
        )
        return

    # Supabase Auth down: the answer stays `202`, so it shows nothing about
    # the account; the user can ask again later (MEMORY D-192).
    try:
        await authentication_adapter.resend_signup_code(lowercase_email)
    except authentication_base.AuthenticationServiceUnavailableError as error:
        # Only the error type: never the email (RULES §8).
        logger.warning("A new signup code could not be sent (%s)", type(error).__name__)


async def request_password_reset(
    database_session: AsyncSession,
    email: str,
    *,
    users_repository: UsersRepository,
    authentication_adapter: authentication_base.AuthenticationAdapter,
    rate_limiter: RateLimiter,
    password_reset_rate_limit: RateLimit,
    rate_limit_hash_key: bytes,
) -> None:
    """Send a password reset email, but only for an account that can log in.

    The caller answers `202` whenever this returns, so the answer never shows
    whether an account exists (API_DESIGN §4.2, MEMORY D-193). No password is
    set here: the new password is sent later to `POST /api/v1/me/password`
    (MEMORY D-170).

    Args:
        database_session: The session of the current request; nothing is
            written.
        email: The email as the user typed it.
        users_repository: The queries: the module `repository` or a fake.
        authentication_adapter: The authentication service or a fake.
        rate_limiter: Counts the reset requests per email (SECURITY §11).
        password_reset_rate_limit: The group `password_reset_email`.
        rate_limit_hash_key: The key that turns the email into the counter
            identifier, so Redis never holds the email (MEMORY D-191).

    Raises:
        RateLimitExceededError: This email had too many reset requests in the
            current window (`429 rate_limited`, MEMORY D-193).
        RateLimitServiceUnavailableError: The counter store is down; this
            limit fails closed (`503 service_unavailable`).
    """
    # The stored email is always lowercase (MEMORY D-174).
    lowercase_email = email.lower()

    # Count every request for this email before any lookup, also for an
    # email without an account, so a `429` never tells whether an account
    # exists. All IP addresses share this counter (MEMORY D-193).
    await rate_limiter.check_rate_limit(
        password_reset_rate_limit,
        build_email_identifier(lowercase_email, rate_limit_hash_key),
    )

    user = await users_repository.get_user_by_email(database_session, lowercase_email)
    if user is None:
        _log_skipped_password_reset(PasswordResetSkipReason.NO_ACCOUNT)
        return

    # An allow list: every other status, also one added later, gets no email.
    if user.account_status not in PASSWORD_RESET_ALLOWED_ACCOUNT_STATUSES:
        _log_skipped_password_reset(PasswordResetSkipReason.ACCOUNT_CANNOT_LOG_IN)
        return

    # Supabase Auth down: the answer stays `202`, so it shows nothing about
    # the account; the user can ask again later (MEMORY D-193).
    try:
        await authentication_adapter.send_password_reset_email(lowercase_email)
    except authentication_base.AuthenticationServiceUnavailableError as error:
        # Only the error type: never the email (RULES §8).
        logger.warning(
            "A password reset email could not be sent (%s)", type(error).__name__
        )


async def change_password(
    access_token: VerifiedAccessToken,
    raw_access_token: SecretStr,
    password: SecretStr,
    *,
    authentication_adapter: authentication_base.AuthenticationAdapter,
    leaked_password_checker: LeakedPasswordChecker,
    clock: Clock,
) -> None:
    """Set a new password for the token user and end the other sessions.

    The token must show a login under 5 minutes old: a `password` entry, or an
    `otp` entry from the reset link (API_DESIGN §2.4). The current session
    stays; every other session ends (SECURITY §4.2).

    Args:
        access_token: The checked token of the request.
        raw_access_token: The same token as the client sent it.
        password: The new password; it goes only to Supabase Auth.
        authentication_adapter: The authentication service or a fake.
        leaked_password_checker: The leaked-password service or a fake.
        clock: Tells "now" for the recent login.

    Raises:
        RecentLoginRequiredError: No `password` or `otp` entry is under 5
            minutes old.
        PasswordRejectedError: The password is leaked, or Supabase Auth
            refuses it.
        InvalidTokenError: Supabase Auth has no user with the token's user id.
        PasswordChangeServiceUnavailableError: Supabase Auth cannot be reached.
    """
    if not _has_recent_login(access_token, clock.now()):
        _log_refused_password_change(PasswordChangeRefusalReason.RECENT_LOGIN_MISSING)
        raise RecentLoginRequiredError

    # Before Supabase Auth, so a leaked password is never set.
    if await leaked_password_checker.is_password_leaked(password):
        _log_refused_password_change(PasswordChangeRefusalReason.PASSWORD_IS_LEAKED)
        raise PasswordRejectedError

    try:
        await authentication_adapter.set_user_password(access_token.user_id, password)
    except authentication_base.PasswordRejectedError as error:
        raise PasswordRejectedError from error
    except authentication_base.AuthenticationUserNotFoundError as error:
        reason = "No Supabase Auth user has the token user id."
        _log_refused_password_change(
            PasswordChangeRefusalReason.AUTHENTICATION_USER_NOT_FOUND
        )
        raise InvalidTokenError(reason) from error
    except authentication_base.AuthenticationServiceUnavailableError as error:
        raise PasswordChangeServiceUnavailableError from error

    # After the new password, so a failed change ends no session. A retry is
    # safe: it sets the same password and ends the sessions again.
    try:
        await authentication_adapter.revoke_sessions(
            raw_access_token,
            authentication_base.SessionRevocationScope.OTHER_SESSIONS,
        )
    except authentication_base.AuthenticationServiceUnavailableError as error:
        # Only the error type: never the token or an id (RULES §8).
        logger.warning(
            "The other sessions could not be ended (%s)", type(error).__name__
        )
        raise PasswordChangeServiceUnavailableError from error


class OwnAccountRepository(Protocol):
    """The read that `GET /me` needs (RULES §4.1).

    The module `app.features.users.repository` matches this protocol, so the
    real caller passes the module itself (MEMORY D-186).
    """

    async def get_decrypted_user_by_id(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Load one account and decrypt its identity data and address."""
        ...


@dataclass(frozen=True, kw_only=True)
class NotificationSettings:
    """The reminder settings of an account (API_DESIGN §4.3)."""

    reminder_email_enabled: bool
    reminder_push_enabled: bool
    reminder_days_before_deadline: tuple[int, ...]


@dataclass(frozen=True, kw_only=True)
class OwnAccount:
    """The own account with plain values (API_DESIGN §4.3).

    The router builds `OwnAccountResponse` from it. `is_read_only` comes with
    T-206 (MEMORY D-197). Each attribute is the response field of the same
    name.
    """

    id: UUID
    customer_number: str
    email: str
    first_name: str
    last_name: str
    date_of_birth: date
    address: UserAddress | None
    account_status: AccountStatus
    role: UserRole
    is_profile_complete: bool
    notification_settings: NotificationSettings
    created_at: datetime


def require_account_value[ValueType](
    value: ValueType | None, field_name: str
) -> ValueType:
    """Return a value that every usable account has.

    Args:
        value: The value from the decrypted account.
        field_name: The name of the field, for the error text only.

    Returns:
        The same value.

    Raises:
        RuntimeError: The value is `None`, so the stored account is broken.
            The text names only the field, never a value (MEMORY D-197).
    """
    if value is None:
        message = f"The account has no {field_name}."
        raise RuntimeError(message)
    return value


async def get_own_account(
    database_session: AsyncSession,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
    *,
    users_repository: OwnAccountRepository,
) -> OwnAccount:
    """Build the own account with plain values (API_DESIGN §4.3).

    It reads the row again: the last-activity UPDATE of `CurrentUser` expires
    the `updated_at` of the loaded row, and a lazy load fails in async code.
    `CurrentUser` refuses deleted and purged accounts, so the identity values
    are set (MEMORY D-197).

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        encryption_keys: The keys; the version in each value picks the key.
        users_repository: The read: the module `repository`.

    Returns:
        The plain account; the router builds the answer.

    Raises:
        RuntimeError: The row or an identity value of the account is missing.
        DecryptionFailedError: A stored value was changed or moved.
    """
    decrypted_user = require_account_value(
        await users_repository.get_decrypted_user_by_id(
            database_session, user_id, encryption_keys
        ),
        "database row",
    )

    return _build_own_account(decrypted_user)


class OwnIdentityChangeRepository(Protocol):
    """The reads and the write that `PATCH /me` needs (RULES §4.1).

    The module `app.features.users.repository` matches this protocol, so the
    real caller passes the module itself (MEMORY D-186).
    """

    async def get_decrypted_user_by_id(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Load one account and decrypt its identity data and address."""
        ...

    async def get_user_by_identity_hash(
        self, database_session: AsyncSession, identity_hash: str
    ) -> User | None:
        """Load the account that holds an identity hash, or `None`."""
        ...

    async def update_user_identity(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        identity: UserIdentity,
        identity_hash: str,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Replace the names, the date of birth and the identity hash."""
        ...


@dataclass(frozen=True, kw_only=True)
class OwnIdentityChange:
    """The identity fields that `PATCH /me` sent; `None` means "not sent"."""

    first_name: str | None
    last_name: str | None
    date_of_birth: date | None


async def change_own_identity(
    database_session: AsyncSession,
    user_id: UUID,
    identity_change: OwnIdentityChange,
    encryption_keys: EncryptionKeys,
    *,
    users_repository: OwnIdentityChangeRepository,
    identity_hash_key: SecretBytes,
) -> OwnAccount:
    """Change the own name or date of birth (API_DESIGN §4.3, DATA_MODEL §5).

    The new identity is the sent values plus the stored ones. Its hash runs
    the duplicate check again: the own account may match, any other account
    blocks, whatever its status. Two requests at once can end in an
    `IntegrityError` on the unique hash; it is not caught (MEMORY D-187).

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        identity_change: The sent fields.
        encryption_keys: Decrypt the stored values and encrypt the new ones.
        users_repository: The reads and the write: the module `repository`.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).

    Returns:
        The account after the change; the router builds the answer.

    Raises:
        PossibleExistingAccountError: The new identity matches another account.
        RuntimeError: The row or an identity value of the account is missing.
        DecryptionFailedError: A stored value was changed or moved.
    """
    current_user = require_account_value(
        await users_repository.get_decrypted_user_by_id(
            database_session, user_id, encryption_keys
        ),
        "database row",
    )

    # An empty body changes nothing and needs no duplicate check.
    if (
        identity_change.first_name is None
        and identity_change.last_name is None
        and identity_change.date_of_birth is None
    ):
        return _build_own_account(current_user)

    # A field that was not sent keeps its stored value.
    new_identity = UserIdentity(
        first_name=(
            identity_change.first_name
            if identity_change.first_name is not None
            else require_account_value(current_user.first_name, "first_name")
        ),
        last_name=(
            identity_change.last_name
            if identity_change.last_name is not None
            else require_account_value(current_user.last_name, "last_name")
        ),
        date_of_birth=(
            identity_change.date_of_birth
            if identity_change.date_of_birth is not None
            else require_account_value(current_user.date_of_birth, "date_of_birth")
        ),
    )
    identity_hash = _build_identity_hash_of_identity(new_identity, identity_hash_key)

    # The own row matches when only the spelling changes; the new spelling is
    # still written. Any other account blocks (DATA_MODEL §5).
    matching_user = await users_repository.get_user_by_identity_hash(
        database_session, identity_hash
    )
    if matching_user is not None and matching_user.id != user_id:
        _log_refused_profile_change(ProfileChangeRefusalReason.IDENTITY_MATCHES_ACCOUNT)
        raise PossibleExistingAccountError

    changed_user = require_account_value(
        await users_repository.update_user_identity(
            database_session, user_id, new_identity, identity_hash, encryption_keys
        ),
        "database row",
    )
    return _build_own_account(changed_user)


class OwnAccountChangeRepository(OwnIdentityChangeRepository, Protocol):
    """The reads and writes that `PATCH /me` needs (RULES §4.1, MEMORY D-186)."""

    async def update_user_address(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        address: UserAddress,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Replace the postal address."""
        ...

    async def complete_user_profile(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        address: UserAddress,
        completed_at: datetime,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedUser | None:
        """Save the address of a `verified` account and make it `active`."""
        ...


class TrialStarter(Protocol):
    """The trial hook of `billing.service` (ARCHITECTURE §7.8)."""

    async def __call__(self, database_session: AsyncSession, user_id: UUID) -> None:
        """Start the trial when the account is eligible."""
        ...


@dataclass(frozen=True, kw_only=True)
class OwnAccountChange:
    """All fields that `PATCH /me` sent; `address` is `None` when not sent."""

    identity_change: OwnIdentityChange
    address: UserAddress | None


async def change_own_account(
    database_session: AsyncSession,
    user_id: UUID,
    account_change: OwnAccountChange,
    encryption_keys: EncryptionKeys,
    completed_at: datetime,
    *,
    users_repository: OwnAccountChangeRepository,
    identity_hash_key: SecretBytes,
    start_trial_if_eligible: TrialStarter,
) -> OwnAccount:
    """Change the own identity and address (API_DESIGN §4.3, DATA_MODEL §5).

    The identity goes first, so a refused duplicate check stops the request
    before the address is written. The first address of a `verified` account
    makes it `active`; the trial hook runs only on the first completion ever,
    so a reactivated account gets no new trial (DATA_MODEL §5, §11).

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        account_change: The sent fields.
        encryption_keys: Decrypt the stored values and encrypt the new ones.
        completed_at: The time of a profile completion, from the app clock.
        users_repository: The reads and writes: the module `repository`.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).
        start_trial_if_eligible: The trial hook of `billing.service`.

    Returns:
        The account after the change; the router builds the answer.

    Raises:
        PossibleExistingAccountError: The new identity matches another account.
        RuntimeError: The row or an identity value of the account is missing.
        DecryptionFailedError: A stored value was changed or moved.
    """
    own_account = await change_own_identity(
        database_session,
        user_id,
        account_change.identity_change,
        encryption_keys,
        users_repository=users_repository,
        identity_hash_key=identity_hash_key,
    )
    if account_change.address is None:
        return own_account

    current_user = require_account_value(
        await users_repository.get_decrypted_user_by_id(
            database_session, user_id, encryption_keys
        ),
        "database row",
    )
    changed_user: DecryptedUser | None = None
    if current_user.account_status == AccountStatus.VERIFIED:
        changed_user = await users_repository.complete_user_profile(
            database_session,
            user_id,
            account_change.address,
            completed_at,
            encryption_keys,
        )
        if changed_user is not None and current_user.profile_completed_at is None:
            await start_trial_if_eligible(database_session, user_id)
    # An `active` account, or a request that lost the race, only replaces
    # the address.
    if changed_user is None:
        changed_user = require_account_value(
            await users_repository.update_user_address(
                database_session, user_id, account_change.address, encryption_keys
            ),
            "database row",
        )
    return _build_own_account(changed_user)


class ReferenceNumberRepository(Protocol):
    """The reads and writes of the reference numbers (RULES §4.1).

    The module `app.features.users.repository` matches this protocol, so the
    real caller passes the module itself (MEMORY D-186).
    """

    async def list_decrypted_reference_numbers_by_user_id(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        encryption_keys: EncryptionKeys,
    ) -> list[DecryptedReferenceNumber]:
        """Load all numbers of one user and decrypt them."""
        ...

    async def create_reference_number(
        self,
        database_session: AsyncSession,
        *,
        user_id: UUID,
        authority_id: UUID,
        reference_label: str,
        reference_number: str,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedReferenceNumber | None:
        """Save a new number, or `None` when this authority has one already."""
        ...

    async def get_decrypted_reference_number_by_id(
        self,
        database_session: AsyncSession,
        *,
        reference_number_id: UUID,
        user_id: UUID,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedReferenceNumber | None:
        """Load one number of one user and decrypt it, or `None`."""
        ...

    async def update_reference_number(
        self,
        database_session: AsyncSession,
        *,
        reference_number_id: UUID,
        user_id: UUID,
        reference_label: str | None,
        reference_number: str | None,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedReferenceNumber | None:
        """Change one number of one user, or `None` when there is no such row."""
        ...

    async def delete_reference_number(
        self,
        database_session: AsyncSession,
        *,
        reference_number_id: UUID,
        user_id: UUID,
    ) -> bool:
        """Delete one number of one user; `False` when there is no such row."""
        ...


class AuthorityDirectory(Protocol):
    """The authority reads that the reference numbers need (RULES §4.1).

    The module `app.features.authorities.service` matches this protocol, so
    the real caller passes the module itself (MEMORY D-186).
    """

    async def require_active_authority_by_id(
        self, database_session: AsyncSession, authority_id: UUID
    ) -> AuthoritySummary:
        """Return the summary of one active authority, or raise the 422."""
        ...

    async def get_authority_summaries_by_ids(
        self, database_session: AsyncSession, authority_ids: Collection[UUID]
    ) -> dict[UUID, AuthoritySummary]:
        """Return the summaries of these authorities, active or not."""
        ...


@dataclass(frozen=True, kw_only=True)
class OwnReferenceNumber:
    """One reference number of the user, with its authority (API_DESIGN §4.3)."""

    id: UUID
    authority: AuthoritySummary
    reference_label: str
    reference_number: str
    updated_at: datetime


async def list_own_reference_numbers(
    database_session: AsyncSession,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
    *,
    reference_number_repository: ReferenceNumberRepository,
    authority_directory: AuthorityDirectory,
) -> list[OwnReferenceNumber]:
    """List the numbers of the user, sorted by authority name (MEMORY D-201).

    Numbers of inactive authorities are listed too. Equal names are sorted by
    the authority id, so the order is always the same.

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        encryption_keys: The keys; the version in each value picks the key.
        reference_number_repository: The read: the module `repository`.
        authority_directory: The names: the module `authorities.service`.

    Returns:
        The plain numbers; the router builds the answer.
    """
    decrypted_reference_numbers = (
        await reference_number_repository.list_decrypted_reference_numbers_by_user_id(
            database_session, user_id, encryption_keys
        )
    )
    authority_summaries = await authority_directory.get_authority_summaries_by_ids(
        database_session,
        {
            decrypted_reference_number.authority_id
            for decrypted_reference_number in decrypted_reference_numbers
        },
    )
    # The foreign key (ON DELETE RESTRICT) keeps each authority row.
    own_reference_numbers = [
        _build_own_reference_number(
            decrypted_reference_number,
            authority_summaries[decrypted_reference_number.authority_id],
        )
        for decrypted_reference_number in decrypted_reference_numbers
    ]
    return sorted(own_reference_numbers, key=_get_reference_number_sort_key)


async def create_own_reference_number(
    database_session: AsyncSession,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
    *,
    authority_id: UUID,
    reference_label: str,
    reference_number: str,
    reference_number_repository: ReferenceNumberRepository,
    authority_directory: AuthorityDirectory,
) -> OwnReferenceNumber:
    """Save a new number of the user (API_DESIGN §4.3).

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        encryption_keys: The keys; the current version encrypts.
        authority_id: The authority of the number.
        reference_label: The name of the number, already trimmed.
        reference_number: The plain number, already trimmed.
        reference_number_repository: The write: the module `repository`.
        authority_directory: The check: the module `authorities.service`.

    Returns:
        The new number with its authority.

    Raises:
        AuthorityNotFoundError: The authority is unknown or not active (raised by
            `authority_directory`).
        ReferenceNumberExistsError: The user has a number for this authority.
    """
    authority_summary = await authority_directory.require_active_authority_by_id(
        database_session, authority_id
    )
    created_reference_number = (
        await reference_number_repository.create_reference_number(
            database_session,
            user_id=user_id,
            authority_id=authority_id,
            reference_label=reference_label,
            reference_number=reference_number,
            encryption_keys=encryption_keys,
        )
    )
    if created_reference_number is None:
        raise ReferenceNumberExistsError
    return _build_own_reference_number(created_reference_number, authority_summary)


async def change_own_reference_number(
    database_session: AsyncSession,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
    *,
    reference_number_id: UUID,
    reference_label: str | None,
    reference_number: str | None,
    reference_number_repository: ReferenceNumberRepository,
    authority_directory: AuthorityDirectory,
) -> OwnReferenceNumber:
    """Change the label or the number of one own number (API_DESIGN §4.3).

    An empty change only reads the number, so `updated_at` stays the same. A
    number of an inactive authority can be changed too.

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        encryption_keys: The keys; the current version encrypts.
        reference_number_id: The id of the number.
        reference_label: The new name, already trimmed, or `None` to keep it.
        reference_number: The new plain number, already trimmed, or `None`.
        reference_number_repository: The reads and writes: the module
            `repository`.
        authority_directory: The names: the module `authorities.service`.

    Returns:
        The number after the change, with its authority.

    Raises:
        ReferenceNumberNotFoundError: The number does not exist, or another
            user owns it (API_DESIGN §2.3).
    """
    if reference_label is None and reference_number is None:
        decrypted_reference_number = (
            await reference_number_repository.get_decrypted_reference_number_by_id(
                database_session,
                reference_number_id=reference_number_id,
                user_id=user_id,
                encryption_keys=encryption_keys,
            )
        )
    else:
        decrypted_reference_number = (
            await reference_number_repository.update_reference_number(
                database_session,
                reference_number_id=reference_number_id,
                user_id=user_id,
                reference_label=reference_label,
                reference_number=reference_number,
                encryption_keys=encryption_keys,
            )
        )
    if decrypted_reference_number is None:
        raise ReferenceNumberNotFoundError
    authority_summaries = await authority_directory.get_authority_summaries_by_ids(
        database_session, {decrypted_reference_number.authority_id}
    )
    # The foreign key (ON DELETE RESTRICT) keeps the authority row.
    return _build_own_reference_number(
        decrypted_reference_number,
        authority_summaries[decrypted_reference_number.authority_id],
    )


async def delete_own_reference_number(
    database_session: AsyncSession,
    user_id: UUID,
    *,
    reference_number_id: UUID,
    reference_number_repository: ReferenceNumberRepository,
) -> None:
    """Delete one own number (API_DESIGN §4.3).

    A number of an inactive authority can be deleted too.

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        reference_number_id: The id of the number.
        reference_number_repository: The write: the module `repository`.

    Raises:
        ReferenceNumberNotFoundError: The number does not exist, or another
            user owns it (API_DESIGN §2.3).
    """
    number_was_deleted = await reference_number_repository.delete_reference_number(
        database_session, reference_number_id=reference_number_id, user_id=user_id
    )
    if not number_was_deleted:
        raise ReferenceNumberNotFoundError


def _has_recent_login(access_token: VerifiedAccessToken, now: datetime) -> bool:
    # A `password` login, or an `otp` login from the reset link (T-391 hand
    # test), under 5 minutes old (API_DESIGN §2.4).
    login_times = [
        authentication_method.authenticated_at
        for authentication_method in access_token.authentication_methods
        if authentication_method.method == EMAIL_OTP_AUTHENTICATION_METHOD
    ]
    if access_token.password_authenticated_at is not None:
        login_times.append(access_token.password_authenticated_at)
    return any(now - login_time < RECENT_LOGIN_LIFETIME for login_time in login_times)


def _log_refused_registration(refusal_reason: RegistrationRefusalReason) -> None:
    # Only the reason: never an email, a name, a hash or an id (RULES §8,
    # SECURITY §15).
    logger.info("A registration was refused.", extra={"refusal_reason": refusal_reason})


def _log_refused_verification(
    refusal_reason: RegistrationVerificationRefusalReason,
) -> None:
    # Only the reason: never an email, a code or an id (RULES §8).
    logger.info(
        "A registration verification was refused.",
        extra={"refusal_reason": refusal_reason},
    )


def _log_skipped_verification_code_resend(
    skip_reason: VerificationCodeResendSkipReason,
) -> None:
    # Only the reason: never an email or an id (RULES §8).
    logger.info("A new signup code was not sent.", extra={"skip_reason": skip_reason})


def _log_skipped_password_reset(skip_reason: PasswordResetSkipReason) -> None:
    # Only the reason: never an email or an id (RULES §8).
    logger.info(
        "A password reset email was not sent.", extra={"skip_reason": skip_reason}
    )


def _log_refused_password_change(refusal_reason: PasswordChangeRefusalReason) -> None:
    # Only the reason: never a password, a token or an id (RULES §8).
    logger.info("A new password was refused.", extra={"refusal_reason": refusal_reason})


def _log_refused_profile_change(refusal_reason: ProfileChangeRefusalReason) -> None:
    # Only the reason: never a name, a date of birth, a hash or an id
    # (RULES §8, SECURITY §15).
    logger.info(
        "A profile change was refused.", extra={"refusal_reason": refusal_reason}
    )


def _build_identity_hash_of_identity(
    identity: UserIdentity, identity_hash_key: SecretBytes
) -> str:
    # One formula for the registration and the identity change: the same
    # person, typed in different ways, gives the same hash (MEMORY D-123,
    # D-124).
    return build_identity_hash(
        normalise_name(identity.first_name),
        normalise_name(identity.last_name),
        normalise_date_of_birth(identity.date_of_birth),
        identity_hash_key.get_secret_value(),
    )


def _build_own_account(decrypted_user: DecryptedUser) -> OwnAccount:
    # One answer for `GET /me` and `PATCH /me` (API_DESIGN §4.3).
    # The address is empty until the profile is complete (API_DESIGN §4.3).
    address: UserAddress | None = None
    if (
        decrypted_user.address_line is not None
        and decrypted_user.postal_code is not None
        and decrypted_user.city is not None
    ):
        address = UserAddress(
            address_line=decrypted_user.address_line,
            postal_code=decrypted_user.postal_code,
            city=decrypted_user.city,
        )

    return OwnAccount(
        id=decrypted_user.id,
        customer_number=decrypted_user.customer_number,
        email=require_account_value(decrypted_user.email, "email"),
        first_name=require_account_value(decrypted_user.first_name, "first_name"),
        last_name=require_account_value(decrypted_user.last_name, "last_name"),
        date_of_birth=require_account_value(
            decrypted_user.date_of_birth, "date_of_birth"
        ),
        address=address,
        account_status=AccountStatus(decrypted_user.account_status),
        role=UserRole(decrypted_user.role),
        # A complete profile is the status `active` (API_DESIGN §2.2).
        is_profile_complete=decrypted_user.account_status == AccountStatus.ACTIVE,
        notification_settings=NotificationSettings(
            reminder_email_enabled=decrypted_user.reminder_email_enabled,
            reminder_push_enabled=decrypted_user.reminder_push_enabled,
            reminder_days_before_deadline=decrypted_user.reminder_days_before_deadline,
        ),
        created_at=decrypted_user.created_at,
    )


def _build_own_reference_number(
    decrypted_reference_number: DecryptedReferenceNumber,
    authority_summary: AuthoritySummary,
) -> OwnReferenceNumber:
    return OwnReferenceNumber(
        id=decrypted_reference_number.id,
        authority=authority_summary,
        reference_label=decrypted_reference_number.reference_label,
        reference_number=decrypted_reference_number.reference_number,
        updated_at=decrypted_reference_number.updated_at,
    )


def _get_reference_number_sort_key(
    own_reference_number: OwnReferenceNumber,
) -> tuple[str, UUID]:
    # The name without case first, then the id (MEMORY D-201).
    return (
        own_reference_number.authority.display_name.casefold(),
        own_reference_number.authority.id,
    )
