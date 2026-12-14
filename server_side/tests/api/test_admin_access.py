"""API tests: the access level Admin (T-110).

The fixtures in `tests/api/conftest.py` give the real app with all its error
handlers, a fake key server and the TestDB. The route `/test-only/admin-user`
exists only in the fixture `access_level_client` (API_DESIGN §2.2, §3.3).
"""

import logging
from datetime import datetime, timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import AccountStatus, UserRole
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    ADMIN_USER_ROUTE_PATH,
    NOW,
    TEST_SESSION_ID,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)

pytestmark = [allure.feature("server")]

# The rules these tests check.
ACCESS_LEVEL_STORY = "API_DESIGN §2.2"
ERROR_CODE_STORY = "API_DESIGN §3.3"
LOGGING_STORY = "SECURITY §15"

DEPENDENCIES_LOGGER_NAME = "app.core.dependencies"

# Session starts, counted back from the test "now" (SECURITY §4.2).
FRESH_SESSION_START = NOW - timedelta(minutes=10)
EXPIRED_SESSION_START = NOW - timedelta(hours=8)
LAST_VALID_SESSION_START = NOW - timedelta(hours=8) + timedelta(seconds=1)


def _sign_admin_token(
    user_id: UUID,
    signing_key: ec.EllipticCurvePrivateKey,
    mfa_level: str,
    session_started_at: datetime,
) -> str:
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


async def _save_user_and_sign_token(
    engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    role: UserRole,
    mfa_level: str,
    session_started_at: datetime,
    account_status: AccountStatus = AccountStatus.ACTIVE,
) -> tuple[UUID, str]:
    # Save the account, then sign a token with this MFA level and start.
    user_id = await save_user(engine, account_status, role=role)
    access_token = _sign_admin_token(
        user_id, signing_key, mfa_level, session_started_at
    )
    return user_id, access_token


async def _get_admin_route(
    client: httpx.AsyncClient, access_token: str
) -> httpx.Response:
    # Call the test-only route that needs the Admin level.
    return await client.get(
        ADMIN_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )


# --- An admin passes ---------------------------------------------------------


async def test_admin_access_returns_account_when_admin_has_2fa_and_fresh_login(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.ADMIN, "aal2", FRESH_SESSION_START
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(user_id),
        "account_status": "active",
        "session_id": TEST_SESSION_ID,
    }


async def test_admin_access_returns_account_when_session_is_under_8_hours(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the session started 8 hours minus 1 second ago.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine,
        signing_key,
        UserRole.ADMIN,
        "aal2",
        LAST_VALID_SESSION_START,
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert response.status_code == 200


async def test_admin_access_returns_account_when_admin_profile_is_verified(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: Admin builds on User, not on Active user (API_DESIGN §2.2).
    user_id, access_token = await _save_user_and_sign_token(
        test_database_engine,
        signing_key,
        UserRole.ADMIN,
        "aal2",
        FRESH_SESSION_START,
        account_status=AccountStatus.VERIFIED,
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert response.status_code == 200
    assert response.json().get("account_status") == "verified"


# --- An admin is refused -----------------------------------------------------


async def test_admin_access_returns_403_admin_session_expired_at_8_hours(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ERROR_CODE_STORY)

    # Arrange: exactly 8 hours; the TOTP step at 7:59 must not count.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.ADMIN, "aal2", EXPIRED_SESSION_START
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert: a 403 has no login challenge (MEMORY D-177).
    assert_problem(response, 403, "admin_session_expired", "Admin session expired")
    assert "www-authenticate" not in response.headers


async def test_admin_access_returns_403_forbidden_when_role_is_user(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ERROR_CODE_STORY)

    # Arrange: a normal user with 2FA and a fresh login.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.USER, "aal2", FRESH_SESSION_START
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert_problem(response, 403, "forbidden", "Forbidden")
    assert "www-authenticate" not in response.headers


async def test_admin_access_returns_403_mfa_required_when_session_is_aal1(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ERROR_CODE_STORY)

    # Arrange: an admin without the 2FA step.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.ADMIN, "aal1", FRESH_SESSION_START
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert_problem(response, 403, "mfa_required", "Two-factor authentication required")
    assert "www-authenticate" not in response.headers


async def test_admin_access_checks_role_before_mfa_and_session_age(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: a user who would also fail the MFA and the age check.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.USER, "aal1", EXPIRED_SESSION_START
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert_problem(response, 403, "forbidden", "Forbidden")
    assert "www-authenticate" not in response.headers


async def test_admin_access_checks_mfa_before_session_age(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: an admin who would also fail the age check.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.ADMIN, "aal1", EXPIRED_SESSION_START
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert_problem(response, 403, "mfa_required", "Two-factor authentication required")
    assert "www-authenticate" not in response.headers


async def test_admin_access_returns_403_account_deleted_when_admin_is_deleted(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: User runs first, so a deleted admin gets its own error.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine,
        signing_key,
        UserRole.ADMIN,
        "aal2",
        FRESH_SESSION_START,
        account_status=AccountStatus.DELETED,
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert_problem(response, 403, "account_deleted", "Account deleted")


# --- The admin session is not ended ------------------------------------------


async def test_admin_access_does_not_revoke_session_when_8_hours_old(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: exactly 8 hours, so the admin limit is reached.
    _, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.ADMIN, "aal2", EXPIRED_SESSION_START
    )

    # Act
    response = await _get_admin_route(access_level_client, access_token)

    # Assert: it is still a valid user session, so nothing is ended
    # (SECURITY §4.2).
    assert_problem(response, 403, "admin_session_expired", "Admin session expired")
    assert "www-authenticate" not in response.headers
    assert fake_authentication_adapter.revoked_sessions == []


# --- Logging -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "mfa_level", "session_started_at", "reason"),
    [
        (UserRole.USER, "aal2", FRESH_SESSION_START, "The account is not an admin."),
        (UserRole.ADMIN, "aal1", FRESH_SESSION_START, "The session has no 2FA step."),
        (
            UserRole.ADMIN,
            "aal2",
            EXPIRED_SESSION_START,
            "The admin session is 8 hours old or older.",
        ),
    ],
    ids=["forbidden", "mfa_required", "admin_session_expired"],
)
async def test_admin_access_logs_reason_without_ids_when_refused(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
    role: UserRole,
    mfa_level: str,
    session_started_at: datetime,
    reason: str,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    user_id, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, role, mfa_level, session_started_at
    )

    # Act: only the app's own loggers, so no SQLAlchemy lines are captured.
    with caplog.at_level(logging.INFO, logger="app"):
        await _get_admin_route(access_level_client, access_token)

    # Assert: exactly one INFO line with the fixed reason.
    refused_records = [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ]
    assert [(record.levelno, record.getMessage()) for record in refused_records] == [
        (logging.INFO, f"The request was refused ({reason})")
    ]
    # No user id, session id or token in any field of any record, also in
    # extra fields that `getMessage()` leaves out (RULES §8).
    for record in caplog.records:
        for value in vars(record).values():
            assert str(user_id) not in str(value)
            assert TEST_SESSION_ID not in str(value)
            assert access_token not in str(value)


async def test_admin_access_logs_nothing_when_admin_passes(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    _, access_token = await _save_user_and_sign_token(
        test_database_engine, signing_key, UserRole.ADMIN, "aal2", FRESH_SESSION_START
    )

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        response = await _get_admin_route(access_level_client, access_token)

    # Assert
    assert response.status_code == 200
    assert [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ] == []
