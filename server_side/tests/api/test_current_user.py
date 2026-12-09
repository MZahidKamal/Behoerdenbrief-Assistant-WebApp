"""API tests: `get_current_user` checks the token and loads the account (T-076).

The fixtures in `tests/api/conftest.py` give the real app with all its error
handlers, a fake key server and the TestDB (API_DESIGN §2.2, §3.3).

The route `/test-only/current-user` exists only in the fixture
`access_level_client`. The last two tests prove that `create_app` never adds
it or any other `/test-only` route.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import AccountStatus
from app.main import create_app
from tests.support.access_tokens import (
    FakeJsonWebKeySetServer,
    create_test_signing_key,
    sign_access_token,
)
from tests.support.authenticated_requests import (
    CURRENT_USER_ROUTE_PATH,
    NOW,
    NOW_TIMESTAMP,
    TEST_ONLY_PATH_PREFIX,
    TEST_SESSION_ID,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3, MEMORY D-119).
ACCESS_LEVEL_STORY = "API_DESIGN §2.2"
LOGGING_STORY = "SECURITY §15"
RATE_LIMIT_STORY = "SECURITY §11"

DEPENDENCIES_LOGGER_NAME = "app.core.dependencies"

# The general limit per user, lowered so a test needs only a few requests.
USER_LIMIT = 2


# --- A valid request ---------------------------------------------------------


@pytest.mark.parametrize(
    "account_status", [AccountStatus.VERIFIED, AccountStatus.ACTIVE]
)
async def test_get_current_user_returns_account_when_token_and_status_are_valid(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, account_status)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(user_id),
        "account_status": account_status.value,
        "session_id": TEST_SESSION_ID,
    }


async def test_get_current_user_returns_account_when_scheme_has_other_letter_case(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: RFC 7235 says the scheme name has no letter case.
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers={"Authorization": f"bEaReR {access_token}"}
    )

    # Assert
    assert response.status_code == 200
    assert response.json()["user_id"] == str(user_id)


# --- No Bearer token ---------------------------------------------------------


@pytest.mark.parametrize(
    "request_headers",
    [
        {},
        {"Authorization": "Basic dXNlcjpwYXNzd29yZA=="},
        {"Authorization": "Token abc"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer    "},
    ],
    ids=[
        "header_missing",
        "basic_scheme",
        "other_scheme",
        "bearer_without_token",
        "bearer_with_spaces_only",
    ],
)
async def test_get_current_user_returns_401_authentication_required_when_token_missing(
    access_level_client: httpx.AsyncClient,
    key_server: FakeJsonWebKeySetServer,
    request_headers: dict[str, str],
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the fixture has built the app with the test-only route.

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=request_headers
    )

    # Assert: RFC 6750 asks for the Bearer challenge on a 401.
    assert_problem(response, 401, "authentication_required", "Authentication required")
    assert response.headers.get("www-authenticate") == "Bearer"
    # Without a token, no key is fetched.
    assert key_server.requests == []


# --- Invalid token -----------------------------------------------------------


def _build_text_that_is_not_a_token(
    signing_key: ec.EllipticCurvePrivateKey, user_id: UUID
) -> str:
    return "not-a-token"


def _build_token_signed_with_other_key(
    signing_key: ec.EllipticCurvePrivateKey, user_id: UUID
) -> str:
    return sign_access_token(build_claims(user_id), create_test_signing_key())


def _build_expired_token(signing_key: ec.EllipticCurvePrivateKey, user_id: UUID) -> str:
    # From the second of `exp` on, the token is expired (MEMORY D-176).
    claims = build_claims(user_id)
    claims["exp"] = NOW_TIMESTAMP
    return sign_access_token(claims, signing_key)


@pytest.mark.parametrize(
    "build_access_token",
    [
        _build_text_that_is_not_a_token,
        _build_token_signed_with_other_key,
        _build_expired_token,
    ],
    ids=["not_a_token", "signed_with_other_key", "expired"],
)
async def test_get_current_user_returns_401_invalid_token_when_token_is_invalid(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    build_access_token: Callable[[ec.EllipticCurvePrivateKey, UUID], str],
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the account itself is fine; only the token is wrong.
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = build_access_token(signing_key, user_id)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")
    assert response.headers.get("www-authenticate") == "Bearer"


async def test_get_current_user_returns_401_invalid_token_when_account_does_not_exist(
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: a valid token, but no `users` row has its id (MEMORY D-177).
    access_token = sign_access_token(build_claims(uuid4()), signing_key)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")
    assert response.headers.get("www-authenticate") == "Bearer"


async def test_get_current_user_returns_401_invalid_token_when_account_is_registered(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the email is not confirmed yet (API_DESIGN §2.2, MEMORY D-177).
    user_id = await save_user(test_database_engine, AccountStatus.REGISTERED)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")
    assert response.headers.get("www-authenticate") == "Bearer"


# --- Deleted or purged account -----------------------------------------------


@pytest.mark.parametrize(
    "account_status", [AccountStatus.DELETED, AccountStatus.PURGED]
)
async def test_get_current_user_returns_403_account_deleted_when_account_is_deleted(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, account_status)
    access_token = sign_access_token(build_claims(user_id), signing_key)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: a 403 has no login challenge.
    assert_problem(response, 403, "account_deleted", "Account deleted")
    assert "www-authenticate" not in response.headers


# --- Keys not available ------------------------------------------------------


async def test_get_current_user_returns_503_service_unavailable_when_key_fetch_fails(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    key_server: FakeJsonWebKeySetServer,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = sign_access_token(build_claims(user_id), signing_key)
    key_server.status_code = 500

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: the token may be fine, so there is no login challenge.
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert "www-authenticate" not in response.headers


# --- General limit per user --------------------------------------------------


def _lower_user_limit(application: FastAPI) -> None:
    # The real limit is 60 per minute. Two requests are enough for a test.
    groups = application.state.rate_limit_groups
    application.state.rate_limit_groups = replace(
        groups, general_user=replace(groups.general_user, limit=USER_LIMIT)
    )


async def test_get_current_user_returns_429_when_user_limit_is_passed(
    access_level_client: httpx.AsyncClient,
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: a valid token, and a limit of two requests.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    headers = build_bearer_header(sign_access_token(build_claims(user_id), signing_key))
    _lower_user_limit(access_level_application)

    # Act
    responses = [
        await access_level_client.get(CURRENT_USER_ROUTE_PATH, headers=headers)
        for _ in range(USER_LIMIT + 1)
    ]

    # Assert: the third request is refused. The seconds that are left in the
    # window of 60 seconds come from the time of the fixed clock.
    expected_retry_after = str(60 - int(NOW.timestamp()) % 60)
    assert [response.status_code for response in responses] == [200, 200, 429]
    assert_problem(responses[-1], 429, "rate_limited", "Too many requests")
    assert responses[-1].headers["retry-after"] == expected_retry_after


async def test_get_current_user_counts_each_user_separately_when_limit_is_passed(
    access_level_client: httpx.AsyncClient,
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: the first user passes the limit. Both users send from the same
    # IP address.
    first_user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    second_user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    first_headers = build_bearer_header(
        sign_access_token(build_claims(first_user_id), signing_key)
    )
    second_headers = build_bearer_header(
        sign_access_token(build_claims(second_user_id), signing_key)
    )
    _lower_user_limit(access_level_application)
    for _ in range(USER_LIMIT + 1):
        await access_level_client.get(CURRENT_USER_ROUTE_PATH, headers=first_headers)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=second_headers
    )

    # Assert
    assert response.status_code == 200


async def test_get_current_user_counts_by_user_id_when_token_is_valid(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    headers = build_bearer_header(sign_access_token(build_claims(user_id), signing_key))

    # Act
    response = await access_level_client.get(CURRENT_USER_ROUTE_PATH, headers=headers)

    # Assert: the counter has the group name, the window number and the user id.
    window_number = int(NOW.timestamp() // 60)
    expected_key = f"rate_limit:general_user:{window_number}:{user_id}"
    assert response.status_code == 200
    assert rate_limit_counter_store.counters.get(expected_key) == 1


async def test_get_current_user_does_not_count_user_when_token_is_invalid(
    access_level_client: httpx.AsyncClient,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange and act: a token that is not a token has no user to count.
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header("not-a-token")
    )

    # Assert: only the general limit per IP address counted the request.
    assert response.status_code == 401
    assert not any(
        key.startswith("rate_limit:general_user:")
        for key in rate_limit_counter_store.counters
    )


async def test_get_current_user_returns_200_when_store_down_and_limit_open(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: Redis is down. The general limits fail open (MEMORY D-181).
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    headers = build_bearer_header(sign_access_token(build_claims(user_id), signing_key))
    rate_limit_counter_store.is_unavailable = True

    # Act
    response = await access_level_client.get(CURRENT_USER_ROUTE_PATH, headers=headers)

    # Assert
    assert response.status_code == 200


# --- Logging -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("account_status", "expected_reason"),
    [
        (None, "No account exists for the token user."),
        (AccountStatus.REGISTERED, "The account is not verified yet."),
        (AccountStatus.DELETED, "The account is deleted or purged."),
        (AccountStatus.PURGED, "The account is deleted or purged."),
    ],
    ids=["no_account", "registered", "deleted", "purged"],
)
async def test_get_current_user_logs_reason_without_ids_when_account_is_refused(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
    account_status: AccountStatus | None,
    expected_reason: str,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange: `None` means no `users` row.
    if account_status is None:
        user_id = uuid4()
    else:
        user_id = await save_user(test_database_engine, account_status)
    access_token = sign_access_token(build_claims(user_id), signing_key)
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: exactly one INFO line with the fixed reason (MEMORY D-177).
    refused_records = [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ]
    assert [(record.levelno, record.getMessage()) for record in refused_records] == [
        (logging.INFO, f"The request was refused ({expected_reason})")
    ]
    # No user id, no session id and no token in any log line (RULES §8).
    assert str(user_id) not in caplog.text
    assert TEST_SESSION_ID not in caplog.text
    assert access_token not in caplog.text


async def test_get_current_user_logs_nothing_when_token_and_account_are_valid(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_access_token(build_claims(user_id), signing_key)
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert
    assert [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ] == []


# --- The test-only route never exists in the real app ------------------------


def test_create_app_has_no_test_only_route_when_app_is_built() -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: a normal app, without the fixture of this file.
    application = create_app()

    # Act: the OpenAPI document lists every route of the app. In FastAPI
    # 0.165, `app.routes` holds an included router as one private object,
    # so `/health` is not in that list as its own route. A route added with
    # `include_in_schema=False` would not appear in the OpenAPI paths, so the
    # 404 test below is the second proof.
    route_paths = list(application.openapi()["paths"])

    # Assert: the app has routes, but none of them is test-only.
    assert "/health" in route_paths
    assert not any(
        route_path.startswith(TEST_ONLY_PATH_PREFIX) for route_path in route_paths
    )


async def test_create_app_returns_404_when_test_only_route_is_called(
    api_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: `api_client` talks to a normal app from `create_app`.

    # Act
    response = await api_client.get(CURRENT_USER_ROUTE_PATH)

    # Assert
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
