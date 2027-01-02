"""API tests: the access levels Active user and Plan user (T-077, T-206).

The fixtures in `tests/api/conftest.py` give the real app with all its error
handlers, a fake key server and the TestDB. The routes under `/test-only`
exist only in the fixture `access_level_client` (API_DESIGN §2.2, §3.3).
"""

import logging
from datetime import datetime, timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.billing.constants import SubscriptionStatus
from app.features.users.constants import AccountStatus
from tests.support.access_tokens import FakeJsonWebKeySetServer, sign_access_token
from tests.support.authenticated_requests import (
    ACTIVE_USER_ROUTE_PATH,
    NOW,
    PLAN_USER_ROUTE_PATH,
    TEST_SESSION_ID,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.database_rows import save_subscription_of_user

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3, MEMORY D-119).
ACCESS_LEVEL_STORY = "API_DESIGN §2.2"
ERROR_CODE_STORY = "API_DESIGN §3.3"
LOGGING_STORY = "SECURITY §15"

DEPENDENCIES_LOGGER_NAME = "app.core.dependencies"

# The smallest step of time that the database stores.
ONE_MOMENT = timedelta(microseconds=1)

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

    # Arrange: only Plan user needs the paid subscription.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    await save_subscription_of_user(
        test_database_engine, user_id, SubscriptionStatus.ACTIVE
    )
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
    await save_subscription_of_user(
        test_database_engine, user_id, SubscriptionStatus.ACTIVE
    )
    access_token = sign_access_token(build_claims(user_id), signing_key)
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await access_level_client.get(route_path, headers=build_bearer_header(access_token))

    # Assert
    assert [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ] == []


# --- The Plan user level: the account is usable or read-only -----------------


async def _request_plan_user_route(
    client: httpx.AsyncClient, signing_key: ec.EllipticCurvePrivateKey, user_id: UUID
) -> httpx.Response:
    access_token = sign_access_token(build_claims(user_id), signing_key)
    return await client.get(
        PLAN_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )


async def _save_subscription(
    engine: AsyncEngine, user_id: UUID, subscription_status: str, ends_at: datetime
) -> None:
    await save_subscription_of_user(
        engine,
        user_id,
        subscription_status,
        None,
        current_period_start=NOW - timedelta(days=60),
        current_period_end=ends_at,
    )


@pytest.mark.parametrize(
    "subscriptions",
    [
        pytest.param([("trialing", ONE_MOMENT)], id="trial runs"),
        pytest.param([("active", timedelta(days=9))], id="paid"),
        pytest.param([("active", timedelta(days=-9))], id="paid, late webhook"),
        pytest.param(
            [("expired", timedelta(days=-9)), ("active", timedelta(days=9))],
            id="paid after the trial",
        ),
    ],
)
async def test_plan_user_level_allows_an_account_with_a_running_plan(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    subscriptions: list[tuple[str, timedelta]],
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    for subscription_status, time_to_end in subscriptions:
        await _save_subscription(
            test_database_engine, user_id, subscription_status, NOW + time_to_end
        )

    # Act
    response = await _request_plan_user_route(access_level_client, signing_key, user_id)

    # Assert
    assert response.status_code == 200
    assert response.json().get("user_id") == str(user_id)


@pytest.mark.parametrize(
    "subscriptions",
    [
        pytest.param([], id="no row"),
        # The hourly job has not run yet, but the trial is over.
        pytest.param([("trialing", timedelta(0))], id="trial at its end"),
        pytest.param([("trialing", -ONE_MOMENT)], id="trial after its end"),
        pytest.param([("expired", timedelta(days=-9))], id="expired"),
        pytest.param([("past_due", timedelta(days=9))], id="past due"),
        pytest.param([("canceled", timedelta(days=9))], id="canceled"),
        pytest.param(
            [("expired", timedelta(days=-9)), ("past_due", timedelta(days=9))],
            id="past due after the trial",
        ),
    ],
)
async def test_plan_user_level_refuses_a_read_only_account(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
    subscriptions: list[tuple[str, timedelta]],
) -> None:
    allure.dynamic.story(ERROR_CODE_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    for subscription_status, time_to_end in subscriptions:
        await _save_subscription(
            test_database_engine, user_id, subscription_status, NOW + time_to_end
        )
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    response = await _request_plan_user_route(access_level_client, signing_key, user_id)

    # Assert: a 403 has no login challenge (MEMORY D-177).
    assert_problem(response, 403, "account_read_only", "Account is read-only")
    assert response.json()["type"].endswith("/problems/account_read_only")
    assert "www-authenticate" not in response.headers
    # The log has only the fixed reason, no id.
    refused_records = [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ]
    assert [(record.levelno, record.getMessage()) for record in refused_records] == [
        (logging.INFO, "The request was refused (The account is read-only.)")
    ]
    assert str(user_id) not in caplog.text


async def test_read_only_account_still_uses_the_active_user_routes(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: no subscription at all.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        ACTIVE_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert
    assert response.status_code == 200
