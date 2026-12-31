"""Shared FastAPI dependencies: database session, clock, current user, access levels.

Routes declare what they need with these types, and FastAPI provides it
(RULES §4.1, §4.2).
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Final

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_task_sender import BackgroundTaskSender
from app.core.client_ip_address import identify_client
from app.core.database import (
    commit_and_run_after_commit_callbacks,
    discard_after_commit_callbacks,
)
from app.core.date_and_time import Clock
from app.core.download_tokens import DownloadTokenStore
from app.core.encryption import EncryptionKeys
from app.core.error_reports import remember_current_user
from app.core.identity_data_retention import IdentityDataRetention
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.rate_limit import RateLimiter
from app.core.rate_limit_groups import RateLimitGroups
from app.core.security import (
    ADMIN_SESSION_LIFETIME,
    USER_SESSION_LIFETIME,
    AccountDeletedError,
    AccountReadOnlyError,
    AdminSessionExpiredError,
    AuthenticationRequiredError,
    ForbiddenError,
    InvalidTokenError,
    MfaLevel,
    MfaRequiredError,
    ProfileIncompleteError,
    SessionExpiredError,
    SupabaseAccessTokenVerifier,
    VerifiedAccessToken,
)
from app.core.upload_places import UploadPlaces
from app.features.billing.service import is_account_read_only
from app.features.users.constants import (
    DELETED_ACCOUNT_STATUSES,
    LAST_ACTIVITY_UPDATE_INTERVAL,
    AccountStatus,
    UserRole,
)
from app.features.users.models import User
from app.features.users.repository import (
    get_user_by_id,
    update_last_login_at,
    user_has_verified_mfa_factor,
)
from app.integrations.authentication.base import (
    AuthenticationAdapter,
    AuthenticationAdapterError,
    SessionRevocationScope,
)
from app.integrations.leaked_passwords.base import LeakedPasswordChecker
from app.integrations.storage.base import StorageAdapter

logger = logging.getLogger(__name__)

# Only these accounts may use the API as a user (API_DESIGN §2.2).
USABLE_ACCOUNT_STATUSES: Final = (AccountStatus.VERIFIED, AccountStatus.ACTIVE)

# Reads `Authorization: Bearer <token>`; the scheme name may have any letter
# case. With `auto_error=False` it only reads the header and gives `None` when
# there is no Bearer token, so our own code raises our own error (MEMORY
# D-177). It also shows the Bearer login in `/docs`.
bearer_token_reader = HTTPBearer(
    auto_error=False,
    description="The Supabase access token of the logged-in user.",
)


def get_database_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    """Return the session factory that `create_app` stored in the app state.

    Args:
        request: The current request; it knows its app.

    Returns:
        The session factory.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    # `app.state` has no types, and the value may be missing, so we check it
    # before we use it.
    session_factory = getattr(request.app.state, "database_session_factory", None)
    if not isinstance(session_factory, async_sessionmaker):
        raise RuntimeError("the app has no database session factory")
    return session_factory


async def get_database_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Give the route one session and one transaction (RULES §4.2).

    The work is committed when the route ends without an error. Any error
    rolls everything back and is raised again, so the error handlers still
    answer with the right Problem Details.

    Args:
        request: The current request.

    Yields:
        The session for this request.
    """
    session_factory = get_database_session_factory(request)
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            # Undo every change of this request, drop the waiting callbacks,
            # then let the error continue.
            discard_after_commit_callbacks(session)
            await session.rollback()
            raise
        # Commit here, before the answer is sent (`scope="function"` below),
        # then run the after-commit callbacks. If the commit fails, the user
        # gets a 500 and never a false success.
        await commit_and_run_after_commit_callbacks(session)


# Routes use only this type, so the scope is never forgotten. With the default
# scope, the commit would run after the answer is sent (MEMORY D-056).
DatabaseSession = Annotated[
    AsyncSession, Depends(get_database_session, scope="function")
]


def get_clock(request: Request) -> Clock:
    """Return the clock that `create_app` stored in the app state.

    Code that needs "now" gets it from here, so a test can put a fake clock
    into the app state (RULES §10.2, MEMORY D-125).

    Args:
        request: The current request; it knows its app.

    Returns:
        The clock.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    clock = getattr(request.app.state, "clock", None)
    if not isinstance(clock, Clock):
        raise RuntimeError("the app has no clock")
    return clock


def get_access_token_verifier(request: Request) -> SupabaseAccessTokenVerifier:
    """Return the token verifier that `create_app` stored in the app state.

    There is one verifier per app, so its key cache lives as long as the app
    (SECURITY §4.3).

    Args:
        request: The current request; it knows its app.

    Returns:
        The token verifier.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    access_token_verifier = getattr(request.app.state, "access_token_verifier", None)
    if not isinstance(access_token_verifier, SupabaseAccessTokenVerifier):
        raise RuntimeError("the app has no access token verifier")
    return access_token_verifier


def get_authentication_adapter(request: Request) -> AuthenticationAdapter:
    """Return the authentication adapter that `create_app` stored in the app state.

    There is one adapter per app. A test can put the fake adapter there
    (ARCHITECTURE §8).

    Args:
        request: The current request; it knows its app.

    Returns:
        The authentication adapter.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    authentication_adapter = getattr(request.app.state, "authentication_adapter", None)
    if not isinstance(authentication_adapter, AuthenticationAdapter):
        raise RuntimeError("the app has no authentication adapter")
    return authentication_adapter


def get_leaked_password_checker(request: Request) -> LeakedPasswordChecker:
    """Return the leaked-password checker that `create_app` stored in the app state.

    There is one checker per app. A test can put the fake checker there
    (ARCHITECTURE §8).

    Args:
        request: The current request; it knows its app.

    Returns:
        The leaked-password checker.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    leaked_password_checker = getattr(
        request.app.state, "leaked_password_checker", None
    )
    if not isinstance(leaked_password_checker, LeakedPasswordChecker):
        raise RuntimeError("the app has no leaked-password checker")
    return leaked_password_checker


def get_storage_adapter(request: Request) -> StorageAdapter:
    """Return the storage adapter that `create_app` stored in the app state.

    There is one adapter per app. A test can put the fake adapter there
    (ARCHITECTURE §8).

    Args:
        request: The current request; it knows its app.

    Returns:
        The storage adapter. Personal files are read and written only through
        `app/core/file_storage.py`, which encrypts them.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    storage_adapter = getattr(request.app.state, "storage_adapter", None)
    if not isinstance(storage_adapter, StorageAdapter):
        raise RuntimeError("the app has no storage adapter")
    return storage_adapter


def get_background_task_sender(request: Request) -> BackgroundTaskSender:
    """Return the task sender that `create_app` stored in the app state.

    A test can put a fake there, so it needs no Redis.

    Args:
        request: The current request; it knows its app.

    Returns:
        The sender of tasks for the worker.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    task_sender = getattr(request.app.state, "background_task_sender", None)
    if not isinstance(task_sender, BackgroundTaskSender):
        raise RuntimeError("the app has no background task sender")
    return task_sender


def get_download_token_store(request: Request) -> DownloadTokenStore:
    """Return the download token store that `create_app` stored in the app state.

    Args:
        request: The current request; it knows its app.

    Returns:
        The store of the one-time download tokens (SECURITY §7).

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    download_token_store = getattr(request.app.state, "download_token_store", None)
    if not isinstance(download_token_store, DownloadTokenStore):
        raise RuntimeError("the app has no download token store")
    return download_token_store


def get_upload_places(request: Request) -> UploadPlaces:
    """Return the upload places that `create_app` stored in the app state.

    There is one object per app, so all requests of this process share it.

    Args:
        request: The current request; it knows its app.

    Returns:
        The places for uploads that run at the same time.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    upload_places = getattr(request.app.state, "upload_places", None)
    if not isinstance(upload_places, UploadPlaces):
        raise RuntimeError("the app has no upload places")
    return upload_places


def get_identity_hash_key(request: Request) -> SecretBytes:
    """Return the identity hash key that `create_app` stored in the app state.

    Args:
        request: The current request; it knows its app.

    Returns:
        The key for the identity hash (SECURITY §5.4). Never shown when
        printed.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    identity_hash_key = getattr(request.app.state, "identity_hash_key", None)
    if not isinstance(identity_hash_key, SecretBytes):
        raise RuntimeError("the app has no identity hash key")
    return identity_hash_key


def get_case_reference_hash_key(request: Request) -> SecretBytes:
    """Return the case reference hash key that `create_app` stored in the app state.

    Args:
        request: The current request; it knows its app.

    Returns:
        The key for the lookup hash of a case (SECURITY §5.6). Never shown when
        printed.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    case_reference_hash_key = getattr(
        request.app.state, "case_reference_hash_key", None
    )
    if not isinstance(case_reference_hash_key, SecretBytes):
        raise RuntimeError("the app has no case reference hash key")
    return case_reference_hash_key


def get_encryption_keys(request: Request) -> EncryptionKeys:
    """Return the encryption keys that `create_app` stored in the app state.

    Args:
        request: The current request; it knows its app.

    Returns:
        The keys for the encrypted columns (MEMORY D-121).

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    encryption_keys = getattr(request.app.state, "encryption_keys", None)
    if not isinstance(encryption_keys, EncryptionKeys):
        raise RuntimeError("the app has no encryption keys")
    return encryption_keys


def get_letter_usage_limit(request: Request) -> LetterUsageLimit:
    """Return the usage limit of a letter that `create_app` stored in the app state.

    Args:
        request: The current request; it knows its app.

    Returns:
        The limit (MEMORY D-346).

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    letter_usage_limit = getattr(request.app.state, "letter_usage_limit", None)
    if not isinstance(letter_usage_limit, LetterUsageLimit):
        raise RuntimeError("the app has no usage limit for letters")
    return letter_usage_limit


def get_identity_data_retention(request: Request) -> IdentityDataRetention:
    """Return how long identity data stays, as `create_app` stored it.

    Args:
        request: The current request; it knows its app.

    Returns:
        The two periods (SECURITY §16.4).

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    retention = getattr(request.app.state, "identity_data_retention", None)
    if not isinstance(retention, IdentityDataRetention):
        raise RuntimeError("the app has no retention for identity data")
    return retention


def get_rate_limiter(request: Request) -> RateLimiter:
    """Return the rate limiter that `create_app` stored in the app state.

    There is one limiter per app. It counts the requests in Redis
    (SECURITY §11).

    Args:
        request: The current request; it knows its app.

    Returns:
        The rate limiter.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    rate_limiter = getattr(request.app.state, "rate_limiter", None)
    if not isinstance(rate_limiter, RateLimiter):
        raise RuntimeError("the app has no rate limiter")
    return rate_limiter


def get_rate_limit_groups(request: Request) -> RateLimitGroups:
    """Return the rate limit groups that `create_app` stored in the app state.

    Args:
        request: The current request; it knows its app.

    Returns:
        The groups (SECURITY §11).

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    rate_limit_groups = getattr(request.app.state, "rate_limit_groups", None)
    if not isinstance(rate_limit_groups, RateLimitGroups):
        raise RuntimeError("the app has no rate limit groups")
    return rate_limit_groups


def get_rate_limit_hash_key(request: Request) -> bytes:
    """Return the secret key for the identifiers of the rate limit counters.

    It is the key that `create_app` stored in the app state. The limits per
    IP address use it, and the limit per email of the signup code check uses
    it too, with the prefix `email:`. So Redis never holds an address or an
    email (SECURITY §11, MEMORY D-181, D-191).

    Args:
        request: The current request; it knows its app.

    Returns:
        The key as raw bytes. It is never logged.

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    rate_limit_ip_hash_key = getattr(request.app.state, "rate_limit_ip_hash_key", None)
    if not isinstance(rate_limit_ip_hash_key, bytes):
        raise RuntimeError("the app has no rate limit hash key")
    return rate_limit_ip_hash_key


def get_client_identifier(request: Request) -> str:
    """Return the counter identifier of the IP address of this request.

    Args:
        request: The current request; it knows its app.

    Returns:
        The HMAC identifier, or `unknown` when the address was not found
        (MEMORY D-181).

    Raises:
        RuntimeError: The app was not built with `create_app`.
    """
    trusted_proxy_count = getattr(request.app.state, "trusted_proxy_count", None)
    rate_limit_ip_hash_key = getattr(request.app.state, "rate_limit_ip_hash_key", None)
    if not isinstance(trusted_proxy_count, int) or not isinstance(
        rate_limit_ip_hash_key, bytes
    ):
        raise RuntimeError("the app has no client identification settings")
    return identify_client(request.scope, trusted_proxy_count, rate_limit_ip_hash_key)


@dataclass(frozen=True)
class AuthenticatedUser:
    """The account of the request and its checked access token.

    Attributes:
        user: The `users` row. Its status is `verified` or `active`.
        access_token: The checked token content, for example the session
            start and the MFA level for later checks (MEMORY D-172).
        raw_access_token: The token as the client sent it, for a call that
            acts on this session, for example ending the other sessions
            after a new password (SECURITY §4.2).
    """

    user: User
    access_token: VerifiedAccessToken
    raw_access_token: SecretStr


def _log_refused_request(reason: str) -> None:
    # Only the fixed reason text, never an id, an email or the token
    # (RULES §8, MEMORY D-177).
    logger.info("The request was refused (%s)", reason)


def _last_activity_is_outdated(
    last_login_at: datetime | None, outdated_before: datetime
) -> bool:
    # Empty means no activity was recorded yet. A value exactly one day old
    # is still fresh; only an older value is outdated (MEMORY D-179).
    return last_login_at is None or last_login_at < outdated_before


async def _revoke_expired_session(
    authentication_adapter: AuthenticationAdapter, access_token: str
) -> None:
    # Ask Supabase to end this one session. If it fails, the request is still
    # refused, and every later token of this session is refused too, because a
    # refresh keeps the `amr` time (MEMORY D-172, D-184). The log has only the
    # error type, never the token (RULES §8).
    try:
        await authentication_adapter.revoke_sessions(
            SecretStr(access_token), SessionRevocationScope.CURRENT_SESSION
        )
    except AuthenticationAdapterError as error:
        logger.warning(
            "The expired session could not be revoked (%s)", type(error).__name__
        )


async def get_current_user(
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    access_token_verifier: Annotated[
        SupabaseAccessTokenVerifier, Depends(get_access_token_verifier)
    ],
    authentication_adapter: Annotated[
        AuthenticationAdapter, Depends(get_authentication_adapter)
    ],
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
    authorization_credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_token_reader)
    ],
) -> AuthenticatedUser:
    """Check the access token and load its account (API_DESIGN §2.2).

    It also counts the request for the general limit of the user (SECURITY
    §11) and records the last activity of the account, at most once a day
    (API_DESIGN §2.5).

    Args:
        database_session: The session of the current request.
        clock: Tells "now" for the session limit and the last activity.
        access_token_verifier: Checks the Supabase access token.
        authentication_adapter: Ends the Supabase session of an expired login.
        rate_limiter: Counts the requests of the user.
        rate_limit_groups: The general limit per user is in it.
        authorization_credentials: The Bearer token, or `None` when the
            request has none.

    Returns:
        The account and its checked token.

    Raises:
        AuthenticationRequiredError: The request has no Bearer token.
        InvalidTokenError: The token is invalid or expired, no account has
            its user id, or the account is not verified yet.
        TokenVerificationUnavailableError: The Supabase keys could not be
            fetched.
        RateLimitExceededError: The user sent too many requests in one
            minute (`429 rate_limited`).
        SessionExpiredError: The session started 30 days ago or earlier
            (`401 session_expired`).
        AccountDeletedError: The account is deleted or purged.
        MfaRequiredError: The user has 2FA, but the session has no 2FA step
            (`aal1`).
    """
    if authorization_credentials is None:
        raise AuthenticationRequiredError()

    verified_access_token = await access_token_verifier.verify_access_token(
        authorization_credentials.credentials
    )

    # Count the request of this user before any database work, so a user over
    # the limit costs no query (SECURITY §11). Only a valid token has a user
    # id; requests with a bad token are counted by the IP limit.
    await rate_limiter.check_rate_limit(
        rate_limit_groups.general_user, str(verified_access_token.user_id)
    )

    # A session of 30 days or more is over. This runs before the database
    # read, so an expired session costs no query. The token is checked, so the
    # revoke call has a valid token (SECURITY §4.2, MEMORY D-170, D-184).
    now = clock.now()
    if verified_access_token.session_started_at <= now - USER_SESSION_LIFETIME:
        _log_refused_request("The session is older than 30 days.")
        await _revoke_expired_session(
            authentication_adapter, authorization_credentials.credentials
        )
        raise SessionExpiredError()

    user = await get_user_by_id(database_session, verified_access_token.user_id)
    if user is None:
        # A Supabase user without an account in our app (MEMORY D-177).
        reason = "No account exists for the token user."
        _log_refused_request(reason)
        raise InvalidTokenError(reason)

    if user.account_status in DELETED_ACCOUNT_STATUSES:
        _log_refused_request("The account is deleted or purged.")
        raise AccountDeletedError()

    if user.account_status not in USABLE_ACCOUNT_STATUSES:
        # Today only `registered`: the email is not confirmed yet. A new
        # status is refused here until a task allows it.
        reason = "The account is not verified yet."
        _log_refused_request(reason)
        raise InvalidTokenError(reason)

    # A user with 2FA needs the code step on every endpoint (SECURITY §4.1).
    # The database is asked each time, because a token can be older than the
    # 2FA setup. A failing query fails the request (MEMORY D-211).
    if (
        verified_access_token.mfa_level != MfaLevel.TWO_FACTOR
        and await user_has_verified_mfa_factor(database_session, user.id)
    ):
        _log_refused_request("The user has 2FA, but the session has no 2FA step.")
        raise MfaRequiredError()

    # An error report of this request may name the account id (MEMORY D-302).
    remember_current_user(user.id)

    # Only an account that passed every check above gets here. The write is
    # part of the request's transaction, so it is undone if the request
    # fails later. A fresh value costs no query (API_DESIGN §2.5,
    # MEMORY D-179).
    outdated_before = now - LAST_ACTIVITY_UPDATE_INTERVAL
    if _last_activity_is_outdated(user.last_login_at, outdated_before):
        await update_last_login_at(
            database_session,
            user.id,
            last_login_at=now,
            outdated_before=outdated_before,
        )

    return AuthenticatedUser(
        user=user,
        access_token=verified_access_token,
        raw_access_token=SecretStr(authorization_credentials.credentials),
    )


# Routes that need a logged-in user use only this type (API_DESIGN §2.2).
CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


async def get_active_user(current_user: CurrentUser) -> AuthenticatedUser:
    """Allow only a user whose profile is complete (API_DESIGN §2.2).

    `CurrentUser` runs first, so a missing token or a deleted account still
    gets its own error.

    Args:
        current_user: The account and its checked token.

    Returns:
        The same account and token. Its status is `active`.

    Raises:
        ProfileIncompleteError: The account is not `active`. Today this
            means `verified`: the email is confirmed, but the profile is not
            complete yet.
    """
    # Only `active` means a complete profile (API_DESIGN §2.2). The log line
    # has only the fixed reason, never an id (RULES §8, MEMORY D-177).
    if current_user.user.account_status != AccountStatus.ACTIVE:
        _log_refused_request("The profile is not complete yet.")
        raise ProfileIncompleteError()

    return current_user


# Routes that need a complete profile use only this type (API_DESIGN §2.2).
ActiveUser = Annotated[AuthenticatedUser, Depends(get_active_user)]


async def get_plan_user(
    active_user: ActiveUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
) -> AuthenticatedUser:
    """Allow only an active user who may use the AI (API_DESIGN §2.2).

    `ActiveUser` runs first, so an incomplete profile gets
    `403 profile_incomplete` before the plan is checked.

    Args:
        active_user: The account and its checked token. Its status is
            `active`.
        database_session: The session of the current request.
        clock: The app clock; a trial ends exactly on time.

    Returns:
        The same account and token.

    Raises:
        AccountReadOnlyError: The user has no running trial and no active
            paid subscription (PRD B-09).
    """
    if await is_account_read_only(database_session, active_user.user.id, clock.now()):
        _log_refused_request("The account is read-only.")
        raise AccountReadOnlyError()

    return active_user


# Routes that use the AI use only this type (API_DESIGN §2.2).
PlanUser = Annotated[AuthenticatedUser, Depends(get_plan_user)]


async def require_admin_role(
    current_user: CurrentUser, clock: Annotated[Clock, Depends(get_clock)]
) -> AuthenticatedUser:
    """Allow only an admin with 2FA and a fresh login (API_DESIGN §2.2).

    `CurrentUser` runs first, so a missing token, a session of 30 days or
    more and a deleted account still get their own errors. The checks run in
    the order of API_DESIGN §2.2: role, then MFA level, then session age.

    Args:
        current_user: The account and its checked token.
        clock: Tells "now" for the 8-hour admin limit.

    Returns:
        The same account and token: role `admin`, MFA level `aal2`, and a
        session that started less than 8 hours ago.

    Raises:
        ForbiddenError: The account is not an admin.
        MfaRequiredError: The session has no 2FA step (`aal1`).
        AdminSessionExpiredError: The session started 8 hours ago or
            earlier (SECURITY §4.2).
    """
    # The role comes from `users.role`, never from the token (SECURITY §4.3).
    # Each log line has only the fixed reason, never an id (RULES §8,
    # MEMORY D-177).
    if current_user.user.role != UserRole.ADMIN:
        _log_refused_request("The account is not an admin.")
        raise ForbiddenError()

    if current_user.access_token.mfa_level != MfaLevel.TWO_FACTOR:
        _log_refused_request("The session has no 2FA step.")
        raise MfaRequiredError()

    # The same form as the 30-day check in `get_current_user`: a session of
    # exactly 8 hours is over. It is not ended, because it is still a valid
    # user session (SECURITY §4.2).
    if (
        current_user.access_token.session_started_at
        <= clock.now() - ADMIN_SESSION_LIFETIME
    ):
        _log_refused_request("The admin session is 8 hours old or older.")
        raise AdminSessionExpiredError()

    return current_user


# Routes for admins use only this type (API_DESIGN §2.2).
AdminUser = Annotated[AuthenticatedUser, Depends(require_admin_role)]


async def check_authentication_rate_limit(
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
    client_identifier: Annotated[str, Depends(get_client_identifier)],
) -> None:
    """Count a request for the authentication limit, per IP address.

    Args:
        rate_limiter: Counts the requests.
        rate_limit_groups: The authentication limit is in it.
        client_identifier: The identifier of the IP address of the request.

    Raises:
        RateLimitExceededError: Too many requests from this address
            (`429 rate_limited`).
        RateLimitServiceUnavailableError: Redis is down. This group fails
            closed (`503 service_unavailable`).
    """
    await rate_limiter.check_rate_limit(
        rate_limit_groups.authentication, client_identifier
    )


async def check_upload_rate_limit(
    plan_user: PlanUser,
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
) -> None:
    """Count a letter upload for the upload limit, per user.

    Args:
        plan_user: The account that uploads. The check runs after the access
            level, so a refused request is not counted.
        rate_limiter: Counts the requests.
        rate_limit_groups: The upload limit is in it.

    Raises:
        RateLimitExceededError: Too many uploads (`429 rate_limited`).
        RateLimitServiceUnavailableError: Redis is down. This group fails
            closed (`503 service_unavailable`).
    """
    await rate_limiter.check_rate_limit(
        rate_limit_groups.upload, str(plan_user.user.id)
    )


async def check_chat_rate_limit(
    plan_user: PlanUser,
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
) -> None:
    """Count a chat message for the chat limit, per user.

    Args:
        plan_user: The account that writes. The check runs after the access
            level, so a refused request is not counted.
        rate_limiter: Counts the requests.
        rate_limit_groups: The chat limit is in it.

    Raises:
        RateLimitExceededError: Too many messages (`429 rate_limited`).
        RateLimitServiceUnavailableError: Redis is down. This group fails
            closed (`503 service_unavailable`).
    """
    await rate_limiter.check_rate_limit(rate_limit_groups.chat, str(plan_user.user.id))


async def check_export_rate_limit(
    current_user: CurrentUser,
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
) -> None:
    """Count a data export request for the export limit, per user.

    Args:
        current_user: The account that asks. The export needs only a login
            (API_DESIGN §4.3).
        rate_limiter: Counts the requests.
        rate_limit_groups: The export limit is in it.

    Raises:
        RateLimitExceededError: Too many exports (`429 rate_limited`).
        RateLimitServiceUnavailableError: Redis is down. This group fails
            closed (`503 service_unavailable`).
    """
    await rate_limiter.check_rate_limit(
        rate_limit_groups.export, str(current_user.user.id)
    )


# A route lists the group it needs, for example
# `@router.post("/letters", dependencies=[UploadRateLimit])` (API_DESIGN §1.9).
AuthenticationRateLimit = Depends(check_authentication_rate_limit)
UploadRateLimit = Depends(check_upload_rate_limit)
ChatRateLimit = Depends(check_chat_rate_limit)
ExportRateLimit = Depends(check_export_rate_limit)
