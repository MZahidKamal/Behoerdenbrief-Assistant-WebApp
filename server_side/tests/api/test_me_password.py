"""API tests: `POST /api/v1/me/password` (T-391).

The real app runs with all its error handlers, a fake key server and the
TestDB. Supabase Auth, the leaked-password check and Redis are fakes, so no
network is used. The tests write the 5-minute limit out (API_DESIGN §2.4).
Every email and password is invented.
"""

from datetime import timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import AccountStatus
from app.integrations.authentication.base import SessionRevocationScope
from app.integrations.authentication.fake import (
    FakeAuthenticationAdapter,
    FakeAuthenticationUser,
)
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from tests.support.account_rows import LOGIN_PASSWORD
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    save_user,
    sign_token_with_authentications,
)
from tests.support.client_addresses import build_expected_retry_after
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.problem_details import read_field_errors, read_problem_code
from tests.support.revoke_failing_authentication_adapter import (
    RevokeFailingAuthenticationAdapter,
)

pytestmark = [allure.feature("users")]

RECENT_LOGIN_STORY = "API_DESIGN §2.4"
RATE_LIMIT_STORY = "SECURITY §11"

ROUTE_PATH = "/api/v1/me/password"
LOGIN_EMAIL = "rahim@example.com"
NEW_PASSWORD = SecretStr("an-invented-new-password-391")
PASSWORD_BODY = {"password": NEW_PASSWORD.get_secret_value()}

# The limit per IP address of the authentication endpoints (SECURITY §11).
ADDRESS_LIMIT = 10
ADDRESS_WINDOW_SECONDS = 900

ONE_MINUTE = timedelta(minutes=1)
FIVE_MINUTES = timedelta(minutes=5)


async def _save_user_with_login(
    test_database_engine: AsyncEngine,
    authentication_adapter: FakeAuthenticationAdapter,
) -> UUID:
    # The account row in the TestDB and the same user id in the fake, so
    # `get_current_user` and `set_user_password` both find it.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    authentication_adapter.users[user_id] = FakeAuthenticationUser(
        email=LOGIN_EMAIL,
        password=LOGIN_PASSWORD,
        is_email_confirmed=True,
        is_enabled=True,
    )
    return user_id


def _stored_password(
    authentication_adapter: FakeAuthenticationAdapter, user_id: UUID
) -> str:
    return authentication_adapter.users[user_id].password.get_secret_value()


async def test_post_me_password_returns_204_and_revokes_other_sessions_when_recent(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: the password was typed one minute ago.
    user_id = await _save_user_with_login(
        test_database_engine, fake_authentication_adapter
    )
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)]
    )

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=PASSWORD_BODY, headers=build_bearer_header(access_token)
    )

    # Assert: an empty 204, the new password, and only the other sessions end.
    assert response.status_code == 204
    assert response.content == b""
    assert _stored_password(fake_authentication_adapter, user_id) == (
        NEW_PASSWORD.get_secret_value()
    )
    assert fake_authentication_adapter.revoked_sessions == [
        (access_token, SessionRevocationScope.OTHER_SESSIONS)
    ]


async def test_post_me_password_returns_403_when_password_login_is_not_recent(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: the password was typed exactly 5 minutes ago.
    user_id = await _save_user_with_login(
        test_database_engine, fake_authentication_adapter
    )
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - FIVE_MINUTES)]
    )

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=PASSWORD_BODY, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 403, "recent_login_required", "Recent login required")
    assert _stored_password(fake_authentication_adapter, user_id) == (
        LOGIN_PASSWORD.get_secret_value()
    )
    assert fake_authentication_adapter.revoked_sessions == []


async def test_post_me_password_returns_204_when_otp_login_is_recent(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: the reset link was opened one minute ago (T-391 hand test).
    user_id = await _save_user_with_login(
        test_database_engine, fake_authentication_adapter
    )
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("otp", NOW - ONE_MINUTE)]
    )

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=PASSWORD_BODY, headers=build_bearer_header(access_token)
    )

    # Assert
    assert response.status_code == 204
    assert _stored_password(fake_authentication_adapter, user_id) == (
        NEW_PASSWORD.get_secret_value()
    )


async def test_post_me_password_returns_422_when_password_is_leaked(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    fake_leaked_password_checker: FakeLeakedPasswordChecker,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    fake_leaked_password_checker.leaked_passwords.add(NEW_PASSWORD.get_secret_value())
    user_id = await _save_user_with_login(
        test_database_engine, fake_authentication_adapter
    )
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)]
    )

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=PASSWORD_BODY, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 422, "password_rejected", "Password rejected")
    assert fake_authentication_adapter.revoked_sessions == []


async def test_post_me_password_returns_401_when_authentication_user_is_missing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: an account row, but no user in the fake Supabase Auth.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)]
    )

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=PASSWORD_BODY, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")
    assert response.headers.get("WWW-Authenticate") == "Bearer"


async def test_post_me_password_returns_503_when_revoking_sessions_fails(
    access_level_client: httpx.AsyncClient,
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: setting works, ending the other sessions fails.
    revoke_failing_adapter = RevokeFailingAuthenticationAdapter()
    access_level_application.state.authentication_adapter = revoke_failing_adapter
    user_id = await _save_user_with_login(test_database_engine, revoke_failing_adapter)
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)]
    )

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=PASSWORD_BODY, headers=build_bearer_header(access_token)
    )

    # Assert: the password is set; the client can send it again.
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert _stored_password(revoke_failing_adapter, user_id) == (
        NEW_PASSWORD.get_secret_value()
    )


async def test_post_me_password_returns_503_when_setting_password_is_unavailable(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    user_id = await _save_user_with_login(
        test_database_engine, fake_authentication_adapter
    )
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)]
    )
    fake_authentication_adapter.is_unavailable = True

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=PASSWORD_BODY, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert fake_authentication_adapter.revoked_sessions == []


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        ({"password": "short-pass"}, [("/password", "password_too_short")]),
        ({"password": "a" * 73}, [("/password", "too_long")]),
        ({}, [("/password", "required")]),
        (
            {"password": NEW_PASSWORD.get_secret_value(), "unknown_field": "x"},
            [("/unknown_field", "invalid_format")],
        ),
    ],
    ids=["too_short", "too_long", "missing", "unknown_field"],
)
async def test_post_me_password_returns_422_when_body_is_invalid(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    body: dict[str, str],
    expected_field_errors: list[tuple[str, str]],
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: a valid recent login, so only the body can be wrong.
    user_id = await _save_user_with_login(
        test_database_engine, fake_authentication_adapter
    )
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)]
    )

    # Act
    response = await access_level_client.post(
        ROUTE_PATH, json=body, headers=build_bearer_header(access_token)
    )

    # Assert: nothing is set and no session ends.
    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == expected_field_errors
    assert _stored_password(fake_authentication_adapter, user_id) == (
        LOGIN_PASSWORD.get_secret_value()
    )
    assert fake_authentication_adapter.revoked_sessions == []


async def test_post_me_password_returns_401_when_token_is_missing(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Act
    response = await access_level_client.post(ROUTE_PATH, json=PASSWORD_BODY)

    # Assert
    assert response.status_code == 401
    assert read_problem_code(response) == "authentication_required"
    assert response.headers.get("WWW-Authenticate") == "Bearer"


async def test_post_me_password_returns_429_when_address_limit_is_exceeded(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 10 requests without a token; each one counts before the login
    # check, so each one is refused with 401.
    for _ in range(ADDRESS_LIMIT):
        refused_response = await access_level_client.post(
            ROUTE_PATH, json=PASSWORD_BODY
        )
        assert refused_response.status_code == 401

    # Act: an eleventh request from the same address.
    response = await access_level_client.post(ROUTE_PATH, json=PASSWORD_BODY)

    # Assert
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    expected_retry_after = build_expected_retry_after(ADDRESS_WINDOW_SECONDS, NOW)
    assert response.headers.get("Retry-After") == expected_retry_after


async def test_post_me_password_returns_503_when_limit_store_is_down(
    access_level_client: httpx.AsyncClient,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    rate_limit_counter_store.is_unavailable = True

    # Act
    response = await access_level_client.post(ROUTE_PATH, json=PASSWORD_BODY)

    # Assert: the authentication group fails closed (`check_authentication_rate_limit`).
    assert response.status_code == 503
    assert read_problem_code(response) == "service_unavailable"
