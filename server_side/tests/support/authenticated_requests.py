"""Shared values and helpers for API tests with a logged-in user.

`tests/api/conftest.py`, `tests/api/test_current_user.py` and
`tests/api/test_access_levels.py` use them. All values are invented.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus
from tests.factories.users import build_user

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


async def save_user(engine: AsyncEngine, account_status: AccountStatus) -> UUID:
    """Save one invented user with this status in the TestDB.

    Args:
        engine: The engine for the TestDB.
        account_status: The status of the new account.

    Returns:
        The id of the new user.
    """
    user = build_user(account_status=account_status.value)
    user_id = user.id
    async with create_session_factory(engine)() as session:
        session.add(user)
        await session.commit()
    return user_id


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
