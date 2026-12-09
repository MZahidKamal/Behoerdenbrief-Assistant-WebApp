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
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import (
    commit_and_run_after_commit_callbacks,
    discard_after_commit_callbacks,
)
from app.core.date_and_time import Clock
from app.core.rate_limit import RateLimiter
from app.core.security import (
    AccountDeletedError,
    AuthenticationRequiredError,
    InvalidTokenError,
    ProfileIncompleteError,
    SupabaseAccessTokenVerifier,
    VerifiedAccessToken,
)
from app.features.users.constants import LAST_ACTIVITY_UPDATE_INTERVAL, AccountStatus
from app.features.users.models import User
from app.features.users.repository import get_user_by_id, update_last_login_at

logger = logging.getLogger(__name__)

# Only these accounts may use the API as a user (API_DESIGN §2.2).
USABLE_ACCOUNT_STATUSES: Final = (AccountStatus.VERIFIED, AccountStatus.ACTIVE)

# These accounts get `403 account_deleted` (API_DESIGN §2.2).
DELETED_ACCOUNT_STATUSES: Final = (AccountStatus.DELETED, AccountStatus.PURGED)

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


@dataclass(frozen=True)
class AuthenticatedUser:
    """The account of the request and its checked access token.

    Attributes:
        user: The `users` row. Its status is `verified` or `active`.
        access_token: The checked token content, for example the session
            start and the MFA level for later checks (MEMORY D-172).
    """

    user: User
    access_token: VerifiedAccessToken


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


async def get_current_user(
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    access_token_verifier: Annotated[
        SupabaseAccessTokenVerifier, Depends(get_access_token_verifier)
    ],
    authorization_credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_token_reader)
    ],
) -> AuthenticatedUser:
    """Check the access token and load its account (API_DESIGN §2.2).

    It also records the last activity of the account, at most once a day
    (API_DESIGN §2.5).

    Args:
        database_session: The session of the current request.
        clock: Tells "now" for the last activity.
        access_token_verifier: Checks the Supabase access token.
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
        AccountDeletedError: The account is deleted or purged.
    """
    if authorization_credentials is None:
        raise AuthenticationRequiredError()

    verified_access_token = await access_token_verifier.verify_access_token(
        authorization_credentials.credentials
    )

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

    # Only an account that passed every check above gets here. The write is
    # part of the request's transaction, so it is undone if the request
    # fails later. A fresh value costs no query (API_DESIGN §2.5,
    # MEMORY D-179).
    now = clock.now()
    outdated_before = now - LAST_ACTIVITY_UPDATE_INTERVAL
    if _last_activity_is_outdated(user.last_login_at, outdated_before):
        await update_last_login_at(
            database_session,
            user.id,
            last_login_at=now,
            outdated_before=outdated_before,
        )

    return AuthenticatedUser(user=user, access_token=verified_access_token)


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


async def get_plan_user(active_user: ActiveUser) -> AuthenticatedUser:
    """Allow only an active user who may use the AI (API_DESIGN §2.2).

    `ActiveUser` runs first, so an incomplete profile gets
    `403 profile_incomplete` before the plan is checked.

    For now every active user passes. The subscription check, which raises
    `AccountReadOnlyError` (`403 account_read_only`) for a read-only account,
    comes later (TASKS T-206, PRD B-09).

    Args:
        active_user: The account and its checked token. Its status is
            `active`.

    Returns:
        The same account and token.
    """
    # Placeholder: there are no subscriptions yet, so nobody is read-only
    # (TASKS T-077, T-206).
    return active_user


# Routes that use the AI use only this type (API_DESIGN §2.2).
PlanUser = Annotated[AuthenticatedUser, Depends(get_plan_user)]
