"""Shared values and helpers for API tests with a logged-in user.

`tests/api/conftest.py`, `tests/api/test_current_user.py`,
`tests/api/test_access_levels.py`, `tests/api/test_last_activity.py`,
`tests/api/test_session_limit.py` and `tests/api/test_admin_access.py` use
them. All values are invented.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus, UserRole
from app.features.users.models import User
from tests.factories.users import build_user
from tests.support.access_tokens import sign_access_token

# Invented addresses; the fake key server answers every key request.
TEST_ISSUER = "https://supabase.example.test/auth/v1"
TEST_JSON_WEB_KEY_SET_URL = (
    "https://supabase.example.test/auth/v1/.well-known/jwks.json"
)

# The test "now". Tokens expire one hour later.
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
NOW_TIMESTAMP = int(NOW.timestamp())
TEST_SESSION_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"

# Only the fixture `access_level_client` adds these routes. `create_app`
# never has a route that starts with this prefix.
TEST_ONLY_PATH_PREFIX = "/test-only"
CURRENT_USER_ROUTE_PATH = "/test-only/current-user"
ACTIVE_USER_ROUTE_PATH = "/test-only/active-user"
PLAN_USER_ROUTE_PATH = "/test-only/plan-user"
ACCOUNT_READ_ONLY_ROUTE_PATH = "/test-only/account-read-only"
ADMIN_USER_ROUTE_PATH = "/test-only/admin-user"


async def save_user(
    engine: AsyncEngine,
    account_status: AccountStatus,
    last_login_at: datetime | None = None,
    role: UserRole = UserRole.USER,
) -> UUID:
    """Save one invented user with this status in the TestDB.

    Args:
        engine: The engine for the TestDB.
        account_status: The status of the new account.
        last_login_at: The stored last activity; `None` means none yet.
        role: The role of the new account.

    Returns:
        The id of the new user.
    """
    user = build_user(
        account_status=account_status.value,
        last_login_at=last_login_at,
        role=role.value,
    )
    user_id = user.id
    async with create_session_factory(engine)() as session:
        session.add(user)
        await session.commit()
    return user_id


async def read_last_activity(
    engine: AsyncEngine, user_id: UUID
) -> tuple[datetime | None, datetime]:
    """Read the last activity and the last change time of one user.

    A new session reads the row, so the result is what the TestDB really
    stores, not an object that the app loaded earlier.

    Args:
        engine: The engine for the TestDB.
        user_id: The id of the user.

    Returns:
        `last_login_at` and `updated_at` of the row.
    """
    async with create_session_factory(engine)() as session:
        result = await session.execute(
            select(User.last_login_at, User.updated_at).where(User.id == user_id)
        )
        last_login_at, updated_at = result.one()
        return last_login_at, updated_at


def build_claims(user_id: UUID) -> dict[str, Any]:
    """Build the claims of a valid access token for this user.

    They are the claims of a real local user token (TASKS T-071).

    Args:
        user_id: The user id for the `sub` claim.

    Returns:
        The claims, ready to sign.
    """
    return {
        "aal": "aal1",
        "amr": [{"method": "password", "timestamp": NOW_TIMESTAMP - 600}],
        "aud": "authenticated",
        "exp": NOW_TIMESTAMP + 3600,
        "iat": NOW_TIMESTAMP - 60,
        "is_anonymous": False,
        "iss": TEST_ISSUER,
        "role": "authenticated",
        "session_id": TEST_SESSION_ID,
        "sub": str(user_id),
    }


def sign_token_with_authentications(
    user_id: UUID,
    signing_key: ec.EllipticCurvePrivateKey,
    authentications: list[tuple[str, datetime]],
    mfa_level: str = "aal1",
) -> str:
    """Sign a valid access token with exactly these `amr` entries.

    Args:
        user_id: The user id for the `sub` claim.
        signing_key: The test signing key.
        authentications: The `(method, time)` pairs of the `amr` claim.
        mfa_level: The `aal` claim; `aal2` after a 2FA code.

    Returns:
        The signed token.
    """
    # A valid token whose `amr` entries are exactly these (method, time) pairs.
    claims = build_claims(user_id)
    claims["aal"] = mfa_level
    claims["amr"] = [
        {"method": method, "timestamp": int(authenticated_at.timestamp())}
        for method, authenticated_at in authentications
    ]
    return sign_access_token(claims, signing_key)


def build_bearer_header(access_token: str) -> dict[str, str]:
    """Build the `Authorization` header for this token.

    Args:
        access_token: The signed test token.

    Returns:
        The header, ready for an HTTP request.
    """
    return {"Authorization": f"Bearer {access_token}"}


def assert_problem(
    response: httpx.Response, status: int, code: str, title: str
) -> None:
    """Check that the response is a Problem Details error with this code.

    The `detail` must be the general title, so the client never learns which
    check failed.

    Args:
        response: The response of the app.
        status: The expected HTTP status.
        code: The expected error code.
        title: The expected title, which is also the `detail`.
    """
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == code
    assert response.json()["detail"] == title


def sign_admin_token(
    user_id: UUID,
    signing_key: ec.EllipticCurvePrivateKey,
    mfa_level: str,
    session_started_at: datetime,
) -> str:
    """Sign a valid access token with this MFA level and session start.

    Args:
        user_id: The user id for the `sub` claim.
        signing_key: The test signing key.
        mfa_level: The `aal` claim, for example `aal2`.
        session_started_at: The time of the password step.

    Returns:
        The signed token.
    """
    # A password step at the session start and a TOTP step one minute later,
    # so a test sees that the TOTP step does not move the start (MEMORY D-172).
    claims = build_claims(user_id)
    claims["aal"] = mfa_level
    claims["amr"] = [
        {"method": "password", "timestamp": int(session_started_at.timestamp())},
        {
            "method": "totp",
            "timestamp": int((session_started_at + timedelta(minutes=1)).timestamp()),
        },
    ]
    return sign_access_token(claims, signing_key)


async def save_user_and_sign_admin_token(
    engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    role: UserRole,
    mfa_level: str,
    session_started_at: datetime,
    account_status: AccountStatus = AccountStatus.ACTIVE,
) -> tuple[UUID, str]:
    """Save an account, then sign a token with this MFA level and start.

    Args:
        engine: The engine of the test database.
        signing_key: The test signing key.
        role: The role of the account.
        mfa_level: The `aal` claim, for example `aal2`.
        session_started_at: The time of the password step.
        account_status: The status of the account.

    Returns:
        The user id and the signed token.
    """
    user_id = await save_user(engine, account_status, role=role)
    access_token = sign_admin_token(user_id, signing_key, mfa_level, session_started_at)
    return user_id, access_token
