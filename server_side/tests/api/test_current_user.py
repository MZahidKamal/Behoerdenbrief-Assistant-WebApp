"""API tests: `get_current_user` checks the token and loads the account (T-076).

The real app runs with all its error handlers. Its token verifier uses a fake
key server and a test signing key, so no network is used. Its sessions use
the TestDB, so the real query and the real `users` columns are checked
(API_DESIGN §2.2, §3.3).

The route `/test-only/current-user` exists only in the fixture below. Two
tests prove that `create_app` never adds it.
"""

import logging
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_database_engine, create_session_factory
from app.core.dependencies import CurrentUser
from app.core.security import SupabaseAccessTokenVerifier, SupabaseJsonWebKeySetCache
from app.features.users.constants import AccountStatus
from app.main import create_app
from tests.factories.users import build_user
from tests.support.access_tokens import (
    TEST_KEY_ID,
    FakeJsonWebKeySetServer,
    build_key_set,
    build_public_key_entry,
    create_test_signing_key,
    sign_access_token,
)
from tests.support.database_cleanup import empty_application_tables
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3, MEMORY D-119).
ACCESS_LEVEL_STORY = "API_DESIGN §2.2"
LOGGING_STORY = "SECURITY §15"

# Only the fixture `current_user_client` adds this route.
TEST_ONLY_ROUTE_PATH = "/test-only/current-user"
TEST_ONLY_PATH_PREFIX = "/test-only"

# Invented addresses; the fake key server answers every key request.
TEST_ISSUER = "https://supabase.example.test/auth/v1"
TEST_JSON_WEB_KEY_SET_URL = (
    "https://supabase.example.test/auth/v1/.well-known/jwks.json"
)

# The test "now". Tokens expire one hour later.
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
NOW_TIMESTAMP = int(NOW.timestamp())
TEST_SESSION_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"

DEPENDENCIES_LOGGER_NAME = "app.core.dependencies"


@pytest.fixture
def signing_key() -> ec.EllipticCurvePrivateKey:
    """Give a new test signing key, made only for this test.

    Returns:
        An EC P-256 private key.
    """
    return create_test_signing_key()


@pytest.fixture
def key_server(signing_key: ec.EllipticCurvePrivateKey) -> FakeJsonWebKeySetServer:
    """Give a fake key server that knows the public key of `signing_key`.

    Args:
        signing_key: The test signing key.

    Returns:
        The fake server.
    """
    return FakeJsonWebKeySetServer(
        build_key_set(build_public_key_entry(signing_key, TEST_KEY_ID))
    )


@pytest.fixture
async def test_database_engine(
    migrated_test_database_url: SecretStr,
) -> AsyncIterator[AsyncEngine]:
    """Give an engine for the migrated TestDB, with all tables empty.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The engine. It is closed after the test.
    """
    engine = create_database_engine(migrated_test_database_url)
    try:
        async with engine.begin() as connection:
            await empty_application_tables(connection)
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def current_user_client(
    test_database_engine: AsyncEngine, key_server: FakeJsonWebKeySetServer
) -> AsyncIterator[httpx.AsyncClient]:
    """Give an HTTP client for the real app with the test-only route.

    Args:
        test_database_engine: The engine for the TestDB.
        key_server: The fake key server.

    Yields:
        A client that talks to the app in memory.
    """
    # The real app, with a test clock, the TestDB and the fake key server.
    application = create_app()
    clock = ManualClock(NOW)
    application.state.clock = clock
    application.state.database_session_factory = create_session_factory(
        test_database_engine
    )
    application.state.access_token_verifier = SupabaseAccessTokenVerifier(
        SupabaseJsonWebKeySetCache(
            TEST_JSON_WEB_KEY_SET_URL, clock, http_transport=key_server.transport
        ),
        TEST_ISSUER,
        clock,
    )

    # The route shows what the dependency gave it.
    @application.get(TEST_ONLY_ROUTE_PATH)
    async def get_current_user_for_test(current_user: CurrentUser) -> dict[str, str]:
        return {
            "user_id": str(current_user.user.id),
            "account_status": current_user.user.account_status,
            "session_id": str(current_user.access_token.session_id),
        }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application),
        base_url="http://test",
    ) as client:
        yield client


async def _save_user(engine: AsyncEngine, account_status: AccountStatus) -> UUID:
    user = build_user(account_status=account_status.value)
    user_id = user.id
    async with create_session_factory(engine)() as session:
        session.add(user)
        await session.commit()
    return user_id


def _build_claims(user_id: UUID) -> dict[str, Any]:
    # The claims of a real local user token (T-071), for this user.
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


def _build_bearer_header(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def _assert_problem(
    response: httpx.Response, status: int, code: str, title: str
) -> None:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == code
    # The client gets only the general title, never which check failed.
    assert response.json()["detail"] == title


# --- A valid request ---------------------------------------------------------


@pytest.mark.parametrize(
    "account_status", [AccountStatus.VERIFIED, AccountStatus.ACTIVE]
)
async def test_get_current_user_returns_account_when_token_and_status_are_valid(
    current_user_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await _save_user(test_database_engine, account_status)
    access_token = sign_access_token(_build_claims(user_id), signing_key)

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
    )

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "user_id": str(user_id),
        "account_status": account_status.value,
        "session_id": TEST_SESSION_ID,
    }


async def test_get_current_user_returns_account_when_scheme_has_other_letter_case(
    current_user_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: RFC 7235 says the scheme name has no letter case.
    user_id = await _save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = sign_access_token(_build_claims(user_id), signing_key)

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers={"Authorization": f"bEaReR {access_token}"}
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
    current_user_client: httpx.AsyncClient,
    key_server: FakeJsonWebKeySetServer,
    request_headers: dict[str, str],
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the fixture has built the app with the test-only route.

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=request_headers
    )

    # Assert: RFC 6750 asks for the Bearer challenge on a 401.
    _assert_problem(response, 401, "authentication_required", "Authentication required")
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
    return sign_access_token(_build_claims(user_id), create_test_signing_key())


def _build_expired_token(signing_key: ec.EllipticCurvePrivateKey, user_id: UUID) -> str:
    # From the second of `exp` on, the token is expired (MEMORY D-176).
    claims = _build_claims(user_id)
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
    current_user_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    build_access_token: Callable[[ec.EllipticCurvePrivateKey, UUID], str],
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the account itself is fine; only the token is wrong.
    user_id = await _save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = build_access_token(signing_key, user_id)

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
    )

    # Assert
    _assert_problem(response, 401, "invalid_token", "Invalid or expired token")
    assert response.headers.get("www-authenticate") == "Bearer"


async def test_get_current_user_returns_401_invalid_token_when_account_does_not_exist(
    current_user_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: a valid token, but no `users` row has its id (MEMORY D-177).
    access_token = sign_access_token(_build_claims(uuid4()), signing_key)

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
    )

    # Assert
    _assert_problem(response, 401, "invalid_token", "Invalid or expired token")
    assert response.headers.get("www-authenticate") == "Bearer"


async def test_get_current_user_returns_401_invalid_token_when_account_is_registered(
    current_user_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange: the email is not confirmed yet (API_DESIGN §2.2, MEMORY D-177).
    user_id = await _save_user(test_database_engine, AccountStatus.REGISTERED)
    access_token = sign_access_token(_build_claims(user_id), signing_key)

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
    )

    # Assert
    _assert_problem(response, 401, "invalid_token", "Invalid or expired token")
    assert response.headers.get("www-authenticate") == "Bearer"


# --- Deleted or purged account -----------------------------------------------


@pytest.mark.parametrize(
    "account_status", [AccountStatus.DELETED, AccountStatus.PURGED]
)
async def test_get_current_user_returns_403_account_deleted_when_account_is_deleted(
    current_user_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await _save_user(test_database_engine, account_status)
    access_token = sign_access_token(_build_claims(user_id), signing_key)

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
    )

    # Assert: a 403 has no login challenge.
    _assert_problem(response, 403, "account_deleted", "Account deleted")
    assert "www-authenticate" not in response.headers


# --- Keys not available ------------------------------------------------------


async def test_get_current_user_returns_503_service_unavailable_when_key_fetch_fails(
    current_user_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    key_server: FakeJsonWebKeySetServer,
) -> None:
    allure.dynamic.story(ACCESS_LEVEL_STORY)

    # Arrange
    user_id = await _save_user(test_database_engine, AccountStatus.VERIFIED)
    access_token = sign_access_token(_build_claims(user_id), signing_key)
    key_server.status_code = 500

    # Act
    response = await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
    )

    # Assert: the token may be fine, so there is no login challenge.
    _assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert "www-authenticate" not in response.headers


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
    current_user_client: httpx.AsyncClient,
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
        user_id = await _save_user(test_database_engine, account_status)
    access_token = sign_access_token(_build_claims(user_id), signing_key)
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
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
    current_user_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    user_id = await _save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = sign_access_token(_build_claims(user_id), signing_key)
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await current_user_client.get(
        TEST_ONLY_ROUTE_PATH, headers=_build_bearer_header(access_token)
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
    response = await api_client.get(TEST_ONLY_ROUTE_PATH)

    # Assert
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
