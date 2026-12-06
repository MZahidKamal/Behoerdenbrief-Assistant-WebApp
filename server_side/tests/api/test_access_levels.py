"""API tests: the access levels Active user and Plan user (T-077).

The fixtures in `tests/api/conftest.py` give the real app with all its error
handlers, a fake key server and the TestDB. The routes under `/test-only`
exist only in the fixture `access_level_client` (API_DESIGN §2.2, §3.3).

The Plan user level is a placeholder until the subscription check exists
(TASKS T-206): every active user passes.
"""

import logging

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import AccountStatus
from tests.support.access_tokens import FakeJsonWebKeySetServer, sign_access_token
from tests.support.authenticated_requests import (
    ACCOUNT_READ_ONLY_ROUTE_PATH,
    ACTIVE_USER_ROUTE_PATH,
    PLAN_USER_ROUTE_PATH,
    TEST_SESSION_ID,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3, MEMORY D-119).
ACCESS_LEVEL_STORY = "API_DESIGN §2.2"
ERROR_CODE_STORY = "API_DESIGN §3.3"
LOGGING_STORY = "SECURITY §15"

DEPENDENCIES_LOGGER_NAME = "app.core.dependencies"

# Plan user builds on Active user, so both routes must give the same answer
# for the lower levels (API_DESIGN §2.2).
parametrize_access_level_routes = pytest.mark.parametrize(
    "route_path",
    [ACTIVE_USER_ROUTE_PATH, PLAN_USER_ROUTE_PATH],
    ids=["active_user", "plan_user"],
)


# --- A complete profile ------------------------------------------------------


@parametrize_access_level_routes
async def test_access_level_returns_account_when_account_is_active(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    route_path: str,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: for Plan user, every active user passes until T-206.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        route_path, headers=build_bearer_header(access_token)
    )

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(user_id),
        "account_status": "active",
        "session_id": TEST_SESSION_ID,
    }


# --- An incomplete profile ---------------------------------------------------


@parametrize_access_level_routes
async def test_access_level_returns_403_profile_incomplete_when_account_is_verified(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    route_path: str,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the email is confirmed, but the profile is not complete.
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        route_path, headers=build_bearer_header(access_token)
    )

    # Assert: a 403 has no login challenge (MEMORY D-177).
    assert_problem(response, 403, "profile_incomplete", "Profile incomplete")
    assert "www-authenticate" not in response.headers


# --- The lower level runs first ----------------------------------------------


@parametrize_access_level_routes
async def test_access_level_returns_401_authentication_required_when_token_missing(
    access_level_client: httpx.AsyncClient,
    key_server: FakeJsonWebKeySetServer,
    route_path: str,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the request has no `Authorization` header.

    # Act
    response = await access_level_client.get(route_path)

    # Assert: the User level answers before the profile is checked.
    assert_problem(response, 401, "authentication_required", "Authentication required")
    assert response.headers.get("www-authenticate") == "Bearer"
    assert key_server.requests == []


@parametrize_access_level_routes
@pytest.mark.parametrize(
    "account_status", [AccountStatus.DELETED, AccountStatus.PURGED]
)
async def test_access_level_returns_403_account_deleted_when_account_is_deleted(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_status: AccountStatus,
    route_path: str,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, account_status)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        route_path, headers=build_bearer_header(access_token)
    )

    # Assert: `account_deleted`, not `profile_incomplete`.
    assert_problem(response, 403, "account_deleted", "Account deleted")


# --- Logging -----------------------------------------------------------------


@parametrize_access_level_routes
async def test_access_level_logs_reason_without_ids_when_profile_is_incomplete(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
    route_path: str,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = sign_access_token(build_claims(user_id), signing_key)
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await access_level_client.get(route_path, headers=build_bearer_header(access_token))

    # Assert: exactly one INFO line with the fixed reason, also for Plan user.
    refused_records = [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ]
    assert [(record.levelno, record.getMessage()) for record in refused_records] == [
        (logging.INFO, "The request was refused (The profile is not complete yet.)")
    ]
    # No user id, no session id and no token in any log line (RULES §8).
    assert str(user_id) not in caplog.text
    assert TEST_SESSION_ID not in caplog.text
    assert access_token not in caplog.text


@parametrize_access_level_routes
async def test_access_level_logs_nothing_when_account_is_active(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
    route_path: str,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_access_token(build_claims(user_id), signing_key)
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await access_level_client.get(route_path, headers=build_bearer_header(access_token))

    # Assert
    assert [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ] == []


# --- The error of the Plan user level ----------------------------------------


async def test_account_read_only_error_returns_403_problem_details_when_raised(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ERROR_CODE_STORY)

    # Arrange: nothing raises this error yet (TASKS T-206), so a test-only
    # route raises it.

    # Act
    response = await access_level_client.get(ACCOUNT_READ_ONLY_ROUTE_PATH)

    # Assert: a 403 has no login challenge (MEMORY D-177).
    assert_problem(response, 403, "account_read_only", "Account is read-only")
    assert response.json()["type"].endswith("/problems/account_read_only")
    assert "www-authenticate" not in response.headers
