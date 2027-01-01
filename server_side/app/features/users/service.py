"""Business rules of the `users` feature (ARCHITECTURE §4.2, §5).

The registration: first the service checks if the person already has an
account (PRD A-07, A-10; ARCHITECTURE §7.8). If not, it creates the login in
Supabase Auth and then the `users` row with the same id.

The service gets its repository as a parameter (RULES §4.1). The real caller
passes the module `app.features.users.repository`, which matches the
`UsersRepository` protocol; tests pass a fake. Only `lock_notification_settings`
uses the module directly: a fake has no locks, so its tests need the database.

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
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Protocol
from uuid import UUID, uuid4

from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import Clock
from app.core.email_rate_limit_identifier import build_email_identifier
from app.core.encryption import EncryptionKeys, build_identity_hash
from app.core.exceptions import AppException
from app.core.hidden_values_model import HiddenValuesModel
from app.core.rate_limit import RateLimit, RateLimiter
from app.core.security import (
    EMAIL_OTP_AUTHENTICATION_METHOD,
    RECENT_LOGIN_LIFETIME,
    AccountDeletedError,
    InvalidTokenError,
    RecentLoginRequiredError,
    VerifiedAccessToken,
)
from app.features.users import repository
from app.features.users.constants import (
    DELETED_ACCOUNT_STATUSES,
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
    AccountTakenError,
    InvalidVerificationCodeError,
    PasswordChangeServiceUnavailableError,
    PasswordRejectedError,
    PossibleExistingAccountError,
    ReactivationAvailableError,
    RegistrationServiceUnavailableError,
)
from app.features.users.identity_normalisation import (
    normalise_date_of_birth,
    normalise_name,
)
from app.features.users.models import User
from app.features.users.repository import (
    DecryptedUser,
    LockedAccount,
    LockedNotificationSettings,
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

    async def list_users_by_identity_hash(
        self, database_session: AsyncSession, identity_hash: str
    ) -> list[User]:
        """Load all accounts that hold an identity hash."""
        ...

    async def has_open_shared_identity_permission(
        self, database_session: AsyncSession, email: str, now: datetime
    ) -> bool:
        """Tell whether an email may share the identity of another account."""
        ...

    async def use_shared_identity_permission(
        self, database_session: AsyncSession, email: str, now: datetime
    ) -> bool:
        """Use up the permission of an email, or tell that it is gone."""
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
        needs_shared_identity_permission: The identity matches another account,
            and this email had an open permission. The account may only be saved
            together with the use of this permission (MEMORY D-375).
    """

    email: str
    identity_hash: str
    previous_user_id: UUID | None
    needs_shared_identity_permission: bool


async def decide_registration(
    database_session: AsyncSession,
    email: str,
    identity: UserIdentity,
    *,
    users_repository: UsersRepository,
    identity_hash_key: SecretBytes,
    now: datetime,
) -> RegistrationDecision:
    """Decide if a registration may create an account (ARCHITECTURE §7.8).

    The identity is checked first, then the email. So a deleted account with
    the same email still gets the reactivation offer (MEMORY D-186).

    A person with the identity of another account may go on only with an open
    permission for this email. The refusals are the same with and without one,
    so the answer never shows that permissions exist (MEMORY D-375).

    Args:
        database_session: The session of the current request.
        email: The email as the user typed it.
        identity: First name, last name and date of birth as typed.
        users_repository: The queries: the module `repository` or a fake.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).
        now: The current time, for the end of a permission.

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

    matching_users = await users_repository.list_users_by_identity_hash(
        database_session, identity_hash
    )
    # Every status except `purged` blocks, also a status added later, so an
    # unknown status fails closed (MEMORY D-186).
    blocking_users = [
        user for user in matching_users if user.account_status != AccountStatus.PURGED
    ]
    if (
        blocking_users
        and not await users_repository.has_open_shared_identity_permission(
            database_session, lowercase_email, now
        )
    ):
        raise _refuse_matching_identity(blocking_users, lowercase_email)

    # The old account's identity data was purged: the person may register
    # again, without a trial (PRD A-10, DATA_MODEL §5). With a permission, the
    # person is somebody else, so no old account is theirs.
    previous_user_id: UUID | None = None
    if matching_users and not blocking_users:
        previous_user_id = matching_users[0].id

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
        needs_shared_identity_permission=bool(blocking_users),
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
            used, or Supabase Auth already has a user with this email. Also
            when another request takes one of them at the same moment.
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
        now=clock.now(),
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

    # In the transaction of the insert, so a registration that fails leaves the
    # permission open. After the outside calls, because the row stays locked
    # until the commit. Of two registrations at once, only one gets it.
    identity_distinguisher: UUID | None = None
    if registration_decision.needs_shared_identity_permission:
        if not await users_repository.use_shared_identity_permission(
            database_session, registration_decision.email, clock.now()
        ):
            _log_refused_registration(
                RegistrationRefusalReason.SHARED_IDENTITY_PERMISSION_IS_GONE
            )
            raise PossibleExistingAccountError
        identity_distinguisher = uuid4()

    # After a purge, the old row gives up the hash first, in the same
    # transaction, so the unique index never holds it twice (DATA_MODEL §5).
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
        identity_distinguisher=identity_distinguisher,
    )
    # The error rolls the request back, so a permission stays open.
    try:
        return await users_repository.create_user(
            database_session, new_user, encryption_keys
        )
    except AccountTakenError as error:
        _log_refused_registration(RegistrationRefusalReason.ANOTHER_REQUEST_WAS_FASTER)
        raise PossibleExistingAccountError from error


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
    if not has_recent_login(access_token, clock.now(), is_reset_link_accepted=True):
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


def require_open_account[AccountType: (LockedAccount, LockedNotificationSettings)](
    account: AccountType | None,
) -> AccountType:
    """Refuse an account that was deleted since the check of the token.

    Args:
        account: What a lock of the row has read, or `None` without a row.

    Returns:
        The same values.

    Raises:
        InvalidTokenError: The account is gone.
        AccountDeletedError: The account was deleted.
    """
    if account is None:
        reason = "No account exists for the token user."
        raise InvalidTokenError(reason)
    if account.account_status in DELETED_ACCOUNT_STATUSES:
        raise AccountDeletedError
    return account


async def keep_account_open(
    database_session: AsyncSession, user_id: UUID, *, is_shared: bool = True
) -> None:
    """Make sure that nobody deletes the account until the commit.

    Everything that saves new personal data of a user calls it first. So a
    deletion of the account finds all rows, or the new rows are never saved. It
    is the first lock of the transaction (MEMORY D-228).

    Args:
        database_session: The session that also saves the new rows.
        user_id: The id of the account.
        is_shared: `False` when a limit for each user counts rows: then only one
            such transaction of the user runs at a time.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
    """
    require_open_account(
        await repository.lock_account(database_session, user_id, is_shared=is_shared)
    )


async def save_stripe_customer_id(
    database_session: AsyncSession, user_id: UUID, stripe_customer_id: str
) -> str:
    """Save the customer number that Stripe gave to an account, only once.

    Args:
        database_session: The session of the caller. The lock of the account is
            the first one of its transaction (MEMORY D-228).
        user_id: The id of the account.
        stripe_customer_id: The new number.

    Returns:
        The number that counts. When another request was faster, it is that one.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
    """
    await keep_account_open(database_session, user_id, is_shared=False)
    return await repository.save_stripe_customer_id(
        database_session, user_id, stripe_customer_id
    )


async def lock_notification_settings(
    database_session: AsyncSession, user_id: UUID, *, is_shared: bool
) -> NotificationSettings:
    """Read the reminder settings of an account and keep them until the commit.

    Lock order (MEMORY D-228): first the row of the user, then the letters by
    their id, then the reminders. So a change of the reminder days and a change
    of a deadline wait for each other, and both see the final values. Never call
    this function after a change of a letter in the same transaction.

    Args:
        database_session: The session of the current request.
        user_id: The id of the account.
        is_shared: `True` for a change of a deadline: two letters of one user
            can change together. `False` for a change of the settings.

    Returns:
        The current settings.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
    """
    settings = require_open_account(
        await repository.get_locked_notification_settings(
            database_session, user_id, is_shared=is_shared
        )
    )
    return NotificationSettings(
        reminder_email_enabled=settings.reminder_email_enabled,
        reminder_push_enabled=settings.reminder_push_enabled,
        reminder_days_before_deadline=settings.reminder_days_before_deadline,
    )


@dataclass(frozen=True, kw_only=True)
class OwnAccount:
    """The own account with plain values (API_DESIGN §4.3).

    The router builds `OwnAccountResponse` from it. Each attribute is the
    response field of the same name.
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
    is_read_only: bool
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


class ReadOnlyCheck(Protocol):
    """The read-only rule of `billing.service` (API_DESIGN §2.2)."""

    async def __call__(
        self, database_session: AsyncSession, user_id: UUID, now: datetime
    ) -> bool:
        """Tell whether the user can only read."""
        ...


async def get_own_account(
    database_session: AsyncSession,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
    now: datetime,
    *,
    users_repository: OwnAccountRepository,
    is_account_read_only: ReadOnlyCheck,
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
        now: The current time, from the app clock.
        users_repository: The read: the module `repository`.
        is_account_read_only: The read-only rule of `billing.service`.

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

    return _build_own_account(
        decrypted_user,
        is_read_only=await is_account_read_only(database_session, user_id, now),
    )


class LetterSender(HiddenValuesModel):
    """The plain sender data of a German letter (SECURITY §9.1).

    Only the values that the letter prints. The customer number is never one of
    them (PRD A-05). A missing value is `None`; the filling of the letter refuses
    it.
    """

    first_name: str | None
    last_name: str | None
    address_line: str | None
    postal_code: str | None
    city: str | None


async def get_letter_sender(
    database_session: AsyncSession,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
    *,
    users_repository: OwnAccountRepository,
) -> LetterSender:
    """Read and decrypt the sender data of a German letter.

    Args:
        database_session: The session of the current job or request.
        user_id: The id of the account that owns the letter.
        encryption_keys: The keys; the version in each value picks the key.
        users_repository: The read: the module `repository`.

    Returns:
        The five values, and nothing else of the account.

    Raises:
        RuntimeError: The row of the account is missing.
        DecryptionFailedError: A stored value was changed or moved.
    """
    decrypted_user = require_account_value(
        await users_repository.get_decrypted_user_by_id(
            database_session, user_id, encryption_keys
        ),
        "database row",
    )
    return LetterSender(
        first_name=decrypted_user.first_name,
        last_name=decrypted_user.last_name,
        address_line=decrypted_user.address_line,
        postal_code=decrypted_user.postal_code,
        city=decrypted_user.city,
    )


async def lock_email_of_active_account(
    database_session: AsyncSession, user_id: UUID
) -> str | None:
    """Get the address for an email of the app, and keep the account as it is.

    An active account always has a confirmed address: nobody gets this status
    without the code from the email (DATA_MODEL §3.1).

    Args:
        database_session: The session of the current job. Until its transaction
            ends, nobody can delete the account.
        user_id: The account.

    Returns:
        The address, or `None` when the account is not active or when somebody
        changes it right now.
    """
    return await repository.lock_email_of_active_account(database_session, user_id)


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

    async def list_users_by_identity_hash(
        self, database_session: AsyncSession, identity_hash: str
    ) -> list[User]:
        """Load all accounts that hold an identity hash."""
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
) -> DecryptedUser:
    """Change the own name or date of birth (API_DESIGN §4.3, DATA_MODEL §5).

    The new identity is the sent values plus the stored ones. Its hash runs
    the duplicate check again: the own account may match, any other account
    blocks, whatever its status. Of two requests at once with the same new
    identity, the later one gets the same refusal (MEMORY D-378).

    Args:
        database_session: The session of the current request.
        user_id: The id of the account that `CurrentUser` checked.
        identity_change: The sent fields.
        encryption_keys: Decrypt the stored values and encrypt the new ones.
        users_repository: The reads and the write: the module `repository`.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).

    Returns:
        The decrypted account after the change.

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
        return current_user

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
    # still written, also when another person shares the identity (MEMORY
    # D-375). Without the own row, any other account blocks (DATA_MODEL §5).
    matching_users = await users_repository.list_users_by_identity_hash(
        database_session, identity_hash
    )
    if matching_users and all(user.id != user_id for user in matching_users):
        _log_refused_profile_change(ProfileChangeRefusalReason.IDENTITY_MATCHES_ACCOUNT)
        raise PossibleExistingAccountError

    try:
        changed_user = await users_repository.update_user_identity(
            database_session, user_id, new_identity, identity_hash, encryption_keys
        )
    except AccountTakenError as error:
        _log_refused_profile_change(
            ProfileChangeRefusalReason.ANOTHER_REQUEST_WAS_FASTER
        )
        raise PossibleExistingAccountError from error
    return require_account_value(changed_user, "database row")


class OwnAccountChangeRepository(OwnIdentityChangeRepository, Protocol):
    """The reads and writes that `PATCH /me` needs (RULES §4.1, MEMORY D-186)."""

    async def lock_account(
        self, database_session: AsyncSession, user_id: UUID, *, is_shared: bool
    ) -> LockedAccount | None:
        """Lock the row of one account and read its status."""
        ...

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

    async def __call__(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        *,
        previous_user_id: UUID | None,
        completed_at: datetime,
    ) -> None:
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
    now: datetime,
    *,
    users_repository: OwnAccountChangeRepository,
    identity_hash_key: SecretBytes,
    start_trial_if_eligible: TrialStarter,
    is_account_read_only: ReadOnlyCheck,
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
        now: The current time, from the app clock: the time of a profile
            completion, and the time for the read-only check.
        users_repository: The reads and writes: the module `repository`.
        identity_hash_key: The key from the settings (`IDENTITY_HASH_KEY`).
        start_trial_if_eligible: The trial hook of `billing.service`.
        is_account_read_only: The read-only rule of `billing.service`.

    Returns:
        The account after the change; the router builds the answer.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
        PossibleExistingAccountError: The new identity matches another account.
        RuntimeError: The row or an identity value of the account is missing.
        DecryptionFailedError: A stored value was changed or moved.
    """
    # A deletion at the same moment has removed the address. Without the lock,
    # this request would write a new one into the deleted account.
    require_open_account(
        await users_repository.lock_account(database_session, user_id, is_shared=False)
    )
    account = await change_own_identity(
        database_session,
        user_id,
        account_change.identity_change,
        encryption_keys,
        users_repository=users_repository,
        identity_hash_key=identity_hash_key,
    )
    if account_change.address is not None:
        account = await _change_own_address(
            database_session,
            account,
            account_change.address,
            encryption_keys,
            now,
            users_repository=users_repository,
            start_trial_if_eligible=start_trial_if_eligible,
        )
    # After the trial has started, so the answer is right at once.
    return _build_own_account(
        account,
        is_read_only=await is_account_read_only(database_session, user_id, now),
    )


async def _change_own_address(
    database_session: AsyncSession,
    current_user: DecryptedUser,
    address: UserAddress,
    encryption_keys: EncryptionKeys,
    now: datetime,
    *,
    users_repository: OwnAccountChangeRepository,
    start_trial_if_eligible: TrialStarter,
) -> DecryptedUser:
    if current_user.account_status == AccountStatus.VERIFIED:
        completed_user = await users_repository.complete_user_profile(
            database_session, current_user.id, address, now, encryption_keys
        )
        if completed_user is not None:
            if current_user.profile_completed_at is None:
                await start_trial_if_eligible(
                    database_session,
                    current_user.id,
                    previous_user_id=current_user.previous_user_id,
                    completed_at=now,
                )
            return completed_user

    # An `active` account, or a request that lost the race, only replaces
    # the address.
    return require_account_value(
        await users_repository.update_user_address(
            database_session, current_user.id, address, encryption_keys
        ),
        "database row",
    )


def has_recent_login(
    access_token: VerifiedAccessToken, now: datetime, *, is_reset_link_accepted: bool
) -> bool:
    """Tell whether the token shows a login under 5 minutes old.

    Args:
        access_token: The checked token of the request.
        now: The current time.
        is_reset_link_accepted: Whether the `otp` login of the reset link counts
            too. Only a new password may accept it (API_DESIGN §2.4).

    Returns:
        `True` when one accepted login is new enough.
    """
    login_times = [
        authentication_method.authenticated_at
        for authentication_method in access_token.authentication_methods
        if is_reset_link_accepted
        and authentication_method.method == EMAIL_OTP_AUTHENTICATION_METHOD
    ]
    if access_token.password_authenticated_at is not None:
        login_times.append(access_token.password_authenticated_at)
    return any(now - login_time < RECENT_LOGIN_LIFETIME for login_time in login_times)


def _refuse_matching_identity(
    blocking_users: Sequence[User], lowercase_email: str
) -> AppException:
    # Normally one account matches. When two people share an identity, the
    # account with the typed email is the one of this person. Without such an
    # account, a deleted one must not hide that another one is still open.
    own_users = [user for user in blocking_users if user.email == lowercase_email]
    if all(
        user.account_status == AccountStatus.DELETED
        for user in own_users or blocking_users
    ):
        _log_refused_registration(
            RegistrationRefusalReason.IDENTITY_MATCHES_DELETED_ACCOUNT
        )
        return ReactivationAvailableError()
    _log_refused_registration(RegistrationRefusalReason.IDENTITY_MATCHES_ACCOUNT)
    return PossibleExistingAccountError()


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


def _build_own_account(
    decrypted_user: DecryptedUser, *, is_read_only: bool
) -> OwnAccount:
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
        is_read_only=is_read_only,
        notification_settings=NotificationSettings(
            reminder_email_enabled=decrypted_user.reminder_email_enabled,
            reminder_push_enabled=decrypted_user.reminder_push_enabled,
            reminder_days_before_deadline=decrypted_user.reminder_days_before_deadline,
        ),
        created_at=decrypted_user.created_at,
    )
