"""API tests: a user with 2FA needs a session at level `aal2` (T-432).

The real app runs with all its error handlers, a fake key server and the
TestDB. The table `auth.mfa_factors` is rebuilt there by the test setup
(MEMORY D-211), so the real query runs. Supabase Auth, the leaked-password
check and Redis are fakes. Every name, email and password is invented.
"""

import logging
from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from pydantic import SecretStr
from sqlalchemy import Connection, event, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus, UserRole
from app.features.users.models import User
from app.integrations.authentication.fake import (
    FakeAuthenticationAdapter,
    FakeAuthenticationUser,
)
from tests.support.account_rows import LOGIN_PASSWORD
from tests.support.authenticated_requests import (
    CURRENT_USER_ROUTE_PATH,
    NOW,
    TEST_ONLY_PATH_PREFIX,
    TEST_SESSION_ID,
    assert_problem,
    build_bearer_header,
    save_user,
    sign_token_with_authentications,
)
from tests.support.mfa_factors import save_mfa_factor
from tests.support.own_account_requests import save_encrypted_user_for_application
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
SECOND_FACTOR_STORY = "SECURITY §4.1"
LOG_STORY = "SECURITY §15"

MFA_REQUIRED_TITLE = "Two-factor authentication required"
MFA_FACTORS_TABLE_NAME = "mfa_factors"

ONE_MINUTE = timedelta(minutes=1)
NEW_PASSWORD = SecretStr("an-invented-new-password-432")

# Every user endpoint of today, with a valid body: method, path, body and
# the status of a good answer.
USER_ENDPOINTS: list[tuple[str, str, dict[str, str] | None, int]] = [
    ("GET", "/api/v1/me", None, 200),
    ("PATCH", "/api/v1/me", {"first_name": "Karima"}, 200),
    (
        "POST",
        "/api/v1/me/password",
        {"password": NEW_PASSWORD.get_secret_value()},
        204,
    ),
    ("GET", "/api/v1/authorities", None, 200),
]
parametrize_user_endpoints = pytest.mark.parametrize(
    ("method", "path", "body", "good_status"),
    USER_ENDPOINTS,
    ids=["read_me", "change_me", "set_password", "read_authorities"],
)

ADMIN_ROUTE_PATH = "/api/v1/admin/authorities"

# The routes that need no login (SECURITY §4.4). A new route is a user or an
# admin endpoint until it is added here on purpose.
PUBLIC_ROUTES = {
    ("GET", "/openapi.json"),
    ("GET", "/docs"),
    ("GET", "/docs/oauth2-redirect"),
    ("GET", "/health"),
    ("POST", "/api/v1/registrations"),
    ("POST", "/api/v1/registrations/verify"),
    ("POST", "/api/v1/registrations/verification-code"),
    ("POST", "/api/v1/password-resets"),
    # It needs a one-time download token instead of a login (SECURITY §7).
    ("GET", "/api/v1/downloads/{download_token}"),
    # It needs an MCP access token instead of a login (SECURITY §10a.2).
    ("POST", "/mcp"),
    # It needs the signature of Stripe instead of a login (SECURITY §14).
    ("POST", "/api/v1/billing/webhook"),
}


async def _save_user_with_login(
    application: FastAPI,
    engine: AsyncEngine,
    authentication_adapter: FakeAuthenticationAdapter,
) -> UUID:
    # An active account that every user endpoint can answer for: encrypted
    # values for `/me`, and a login in the fake for the new password.
    user_id = await save_encrypted_user_for_application(
        application, engine, AccountStatus.ACTIVE, "second-factor"
    )
    authentication_adapter.users[user_id] = FakeAuthenticationUser(
        email=f"{user_id}@example.test",
        password=LOGIN_PASSWORD,
        is_email_confirmed=True,
        is_enabled=True,
    )
    return user_id


async def _make_admin(engine: AsyncEngine, user_id: UUID) -> None:
    async with create_session_factory(engine)() as session:
        await session.execute(
            update(User).where(User.id == user_id).values(role=UserRole.ADMIN.value)
        )
        await session.commit()


def _build_password_login_header(
    user_id: UUID, signing_key: ec.EllipticCurvePrivateKey
) -> dict[str, str]:
    # The session after the password step, one minute ago: level `aal1`.
    return build_bearer_header(
        sign_token_with_authentications(
            user_id, signing_key, [("password", NOW - ONE_MINUTE)]
        )
    )


def _build_second_factor_header(
    user_id: UUID, signing_key: ec.EllipticCurvePrivateKey
) -> dict[str, str]:
    # The same session after the code from the app: level `aal2`.
    return build_bearer_header(
        sign_token_with_authentications(
            user_id,
            signing_key,
            [("password", NOW - ONE_MINUTE), ("totp", NOW)],
            mfa_level="aal2",
        )
    )


# --- The user has 2FA -------------------------------------------------------


@parametrize_user_endpoints
async def test_user_endpoint_returns_403_when_code_step_is_missing(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    method: str,
    path: str,
    body: dict[str, str] | None,
    good_status: int,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    await save_mfa_factor(test_database_engine, user_id, "verified")

    # Act
    response = await access_level_client.request(
        method,
        path,
        json=body,
        headers=_build_password_login_header(user_id, signing_key),
    )

    # Assert
    assert_problem(response, 403, "mfa_required", MFA_REQUIRED_TITLE)


@parametrize_user_endpoints
async def test_user_endpoint_answers_when_code_step_is_done(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    method: str,
    path: str,
    body: dict[str, str] | None,
    good_status: int,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    await save_mfa_factor(test_database_engine, user_id, "verified")

    # Act
    response = await access_level_client.request(
        method,
        path,
        json=body,
        headers=_build_second_factor_header(user_id, signing_key),
    )

    # Assert
    assert response.status_code == good_status


@pytest.mark.parametrize("login_method", ["password", "otp"])
async def test_new_password_is_refused_when_fresh_login_has_no_code_step(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    login_method: str,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange: the password was typed, or the reset link was opened, one
    # minute ago. That is a recent login (API_DESIGN §2.4), but no 2FA code.
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    await save_mfa_factor(test_database_engine, user_id, "verified")
    access_token = sign_token_with_authentications(
        user_id, signing_key, [(login_method, NOW - ONE_MINUTE)]
    )

    # Act
    response = await access_level_client.post(
        "/api/v1/me/password",
        json={"password": NEW_PASSWORD.get_secret_value()},
        headers=build_bearer_header(access_token),
    )

    # Assert: nothing is set, and no session ends.
    assert_problem(response, 403, "mfa_required", MFA_REQUIRED_TITLE)
    stored_user = fake_authentication_adapter.users[user_id]
    assert stored_user.password == LOGIN_PASSWORD
    assert fake_authentication_adapter.revoked_sessions == []


async def test_new_password_is_set_when_reset_link_and_code_are_done(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange: the session of a reset link after the code step. It keeps its
    # `otp` entry, so the 5-minute rule still works (MEMORY D-211).
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    await save_mfa_factor(test_database_engine, user_id, "verified")
    access_token = sign_token_with_authentications(
        user_id,
        signing_key,
        [("otp", NOW - ONE_MINUTE), ("totp", NOW)],
        mfa_level="aal2",
    )

    # Act
    response = await access_level_client.post(
        "/api/v1/me/password",
        json={"password": NEW_PASSWORD.get_secret_value()},
        headers=build_bearer_header(access_token),
    )

    # Assert
    assert response.status_code == 204
    assert fake_authentication_adapter.users[user_id].password == NEW_PASSWORD


# --- The user has no 2FA ----------------------------------------------------


@pytest.mark.parametrize(
    "factor_state", ["no_factor", "unverified_factor", "factor_of_another_user"]
)
async def test_user_endpoint_answers_password_login_when_user_has_no_2fa(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    factor_state: str,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange: a setup that was not finished, or the 2FA of somebody else,
    # must not lock this user out.
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    if factor_state == "unverified_factor":
        await save_mfa_factor(test_database_engine, user_id, "unverified")
    if factor_state == "factor_of_another_user":
        await save_mfa_factor(test_database_engine, uuid4(), "verified")

    # Act
    response = await access_level_client.get(
        "/api/v1/me", headers=_build_password_login_header(user_id, signing_key)
    )

    # Assert
    assert response.status_code == 200


# --- Admins -----------------------------------------------------------------


@pytest.mark.parametrize("path", ["/api/v1/me", ADMIN_ROUTE_PATH])
async def test_admin_gets_403_when_factor_exists_and_code_step_is_missing(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    path: str,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    await _make_admin(test_database_engine, user_id)
    await save_mfa_factor(test_database_engine, user_id, "verified")

    # Act
    response = await access_level_client.get(
        path, headers=_build_password_login_header(user_id, signing_key)
    )

    # Assert
    assert_problem(response, 403, "mfa_required", MFA_REQUIRED_TITLE)


async def test_admin_without_factor_reads_me_but_no_admin_endpoint(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange: a new admin, who still has to set up 2FA.
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    await _make_admin(test_database_engine, user_id)
    header = _build_password_login_header(user_id, signing_key)

    # Act
    own_account_response = await access_level_client.get("/api/v1/me", headers=header)
    admin_response = await access_level_client.get(ADMIN_ROUTE_PATH, headers=header)

    # Assert: the admin gate needs `GET /me` to offer the setup (SCREENS S-16).
    assert own_account_response.status_code == 200
    assert own_account_response.json()["role"] == "admin"
    assert_problem(admin_response, 403, "mfa_required", MFA_REQUIRED_TITLE)


# --- The order of the checks and the failure --------------------------------


async def test_deleted_account_gets_account_deleted_when_it_has_2fa(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.DELETED)
    await save_mfa_factor(test_database_engine, user_id, "verified")

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH,
        headers=_build_password_login_header(user_id, signing_key),
    )

    # Assert
    assert_problem(response, 403, "account_deleted", "Account deleted")


@pytest.fixture
async def unreadable_mfa_factors(
    test_database_engine: AsyncEngine,
) -> AsyncIterator[None]:
    """Make the real 2FA query fail: its table has another name for a while.

    Args:
        test_database_engine: The engine for the TestDB.

    Yields:
        Nothing. The table has its name again after the test.
    """
    async with test_database_engine.begin() as connection:
        await connection.execute(
            text("ALTER TABLE auth.mfa_factors RENAME TO mfa_factors_unreadable")
        )
    try:
        yield
    finally:
        async with test_database_engine.begin() as connection:
            await connection.execute(
                text("ALTER TABLE auth.mfa_factors_unreadable RENAME TO mfa_factors")
            )


async def test_request_fails_when_2fa_query_fails(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    unreadable_mfa_factors: None,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange: the last activity is fresh, so no later query can fail in
    # place of the 2FA query.
    user_id = await save_user(
        test_database_engine, AccountStatus.ACTIVE, last_login_at=NOW
    )

    # Act
    response = await server_error_client.get(
        CURRENT_USER_ROUTE_PATH,
        headers=_build_password_login_header(user_id, signing_key),
    )

    # Assert: an unknown 2FA state never counts as "no 2FA".
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"


def _switch_role_before_2fa_query(
    connection: Connection,
    cursor: object,
    statement: str,
    parameters: object,
    context: object,
    executemany: bool,
) -> None:
    # Only the 2FA query of the app runs as `authenticated`: a role of every
    # Supabase database that cannot bypass row level security. The role ends
    # with the transaction of the request (`LOCAL`).
    if statement.startswith("SELECT") and MFA_FACTORS_TABLE_NAME in statement:
        connection.exec_driver_sql("SET LOCAL ROLE authenticated")


@pytest.fixture
async def hidden_mfa_factors(test_database_engine: AsyncEngine) -> AsyncIterator[None]:
    """Let row level security hide the 2FA factors, as in a wrong database setup.

    The role may read the table, but no policy gives it a row. So Postgres
    returns no rows and no error.

    Args:
        test_database_engine: The engine for the TestDB.

    Yields:
        Nothing. The table and the rights are as before after the test.
    """
    async with test_database_engine.begin() as connection:
        for statement in (
            "GRANT USAGE ON SCHEMA auth TO authenticated",
            "GRANT SELECT ON auth.mfa_factors TO authenticated",
            "ALTER TABLE auth.mfa_factors ENABLE ROW LEVEL SECURITY",
        ):
            await connection.execute(text(statement))
    event.listen(
        test_database_engine.sync_engine,
        "before_cursor_execute",
        _switch_role_before_2fa_query,
    )
    try:
        yield
    finally:
        event.remove(
            test_database_engine.sync_engine,
            "before_cursor_execute",
            _switch_role_before_2fa_query,
        )
        async with test_database_engine.begin() as connection:
            for statement in (
                "ALTER TABLE auth.mfa_factors DISABLE ROW LEVEL SECURITY",
                "REVOKE SELECT ON auth.mfa_factors FROM authenticated",
                "REVOKE USAGE ON SCHEMA auth FROM authenticated",
            ):
                await connection.execute(text(statement))


@pytest.mark.parametrize("has_factor", [True, False])
async def test_request_fails_when_row_security_hides_factors(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
    hidden_mfa_factors: None,
    has_factor: bool,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange: the last activity is fresh, so no later query can fail in
    # place of the 2FA check.
    user_id = await save_user(
        test_database_engine, AccountStatus.ACTIVE, last_login_at=NOW
    )
    if has_factor:
        await save_mfa_factor(test_database_engine, user_id, "verified")

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        response = await server_error_client.get(
            CURRENT_USER_ROUTE_PATH,
            headers=_build_password_login_header(user_id, signing_key),
        )

    # Assert: nobody gets an answer, because the server cannot know who has
    # 2FA. One ERROR line says why, without a value of the user (RULES §8).
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    error_records = [
        record for record in caplog.records if record.levelno >= logging.ERROR
    ]
    assert [record.getMessage() for record in error_records] == [
        "Row level security hides the 2FA factors from the app"
    ]
    logged_values = " ".join(str(value) for value in vars(error_records[0]).values())
    assert str(user_id) not in logged_values
    assert TEST_SESSION_ID not in logged_values


@pytest.mark.parametrize(
    ("mfa_level", "expected_query_count"), [("aal1", 1), ("aal2", 0)]
)
async def test_2fa_query_runs_only_when_code_step_is_missing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    mfa_level: str,
    expected_query_count: int,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)], mfa_level=mfa_level
    )

    # Act
    with record_sql_statements(
        test_database_engine, MFA_FACTORS_TABLE_NAME
    ) as factor_statements:
        response = await access_level_client.get(
            CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
        )

    # Assert
    assert response.status_code == 200
    assert len(factor_statements) == expected_query_count


async def test_refusal_logs_only_fixed_reason_when_code_step_is_missing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOG_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    await save_mfa_factor(test_database_engine, user_id, "verified")
    header = _build_password_login_header(user_id, signing_key)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        await access_level_client.get(CURRENT_USER_ROUTE_PATH, headers=header)

    # Assert: one line with the reason; no value of it names the user, the
    # session or the token (RULES §8).
    refusal_records = [
        record for record in caplog.records if record.name == "app.core.dependencies"
    ]
    assert [record.getMessage() for record in refusal_records] == [
        "The request was refused (The user has 2FA, but the session has no 2FA step.)"
    ]
    logged_values = " ".join(str(value) for value in vars(refusal_records[0]).values())
    assert str(user_id) not in logged_values
    assert TEST_SESSION_ID not in logged_values
    assert header["Authorization"].removeprefix("Bearer ") not in logged_values


# --- Every route of the app -------------------------------------------------


async def test_every_route_with_login_returns_403_when_code_step_is_missing(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(SECOND_FACTOR_STORY)

    # Arrange: every route of the app, also a hidden one, without the public
    # ones and without the routes of the fixture.
    user_id = await _save_user_with_login(
        access_level_application, test_database_engine, fake_authentication_adapter
    )
    await save_mfa_factor(test_database_engine, user_id, "verified")
    header = _build_password_login_header(user_id, signing_key)
    routes = {
        (method, route.path or "")
        for route in iter_route_contexts(access_level_application.routes)
        for method in (route.methods or set()) - {"HEAD"}
        if not (route.path or "").startswith(TEST_ONLY_PATH_PREFIX)
    }
    routes_with_login = sorted(routes - PUBLIC_ROUTES)

    # Act: any UUID fits every path part. The check runs before the body.
    answers: dict[tuple[str, str], object] = {}
    for method, path in routes_with_login:
        filled_path = path.replace("{authority_id}", str(uuid4()))
        response = await access_level_client.request(
            method, filled_path, headers=header
        )
        answers[(method, path)] = (response.status_code, response.json().get("code"))

    # Assert: the list is real (it holds the endpoints of today), every public
    # route still exists, and nobody forgot the check.
    assert {(method, path) for method, path, _, _ in USER_ENDPOINTS} <= routes
    assert routes >= PUBLIC_ROUTES
    assert answers == dict.fromkeys(routes_with_login, (403, "mfa_required"))
