"""API tests: the rate limit groups in the middleware and on routes (T-080).

The app is the real one, with a clock that stands still and a counter store in
memory, so no Redis is needed. The routes under `/test-only` exist only in the
fixture; `create_app` never adds them. The groups have the real windows and
rules for a Redis outage, but small limits, so a test needs only a few
requests. The general limits are large, so only a test that lowers them
reaches them. The user groups use a fake user instead of a real token; the
real token check is tested in `test_current_user.py`.
"""

import ipaddress
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from fastapi import FastAPI, Request
from pydantic import SecretStr

from app.core.client_ip_address import build_client_ip_identifier
from app.core.config import load_settings
from app.core.dependencies import (
    AuthenticatedUser,
    AuthenticationRateLimit,
    ChatRateLimit,
    CurrentUser,
    ExportRateLimit,
    UploadRateLimit,
    get_current_user,
    get_plan_user,
)
from app.core.rate_limit import RateLimiter
from app.core.rate_limit_groups import RateLimitGroups, build_rate_limit_groups
from app.core.security import MfaLevel, VerifiedAccessToken
from app.features.users.constants import AccountStatus
from app.main import create_app
from tests.factories.users import build_user
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3, MEMORY D-181).
RATE_LIMIT_GROUPS_STORY = "SECURITY §11"

# 20 seconds into a window of 60 seconds: 12:00:00 UTC is the start of a window.
START = datetime(2026, 12, 9, 12, 0, tzinfo=UTC) + timedelta(seconds=20)

# The allowed origin from `tests/conftest.py`.
FRONTEND_ORIGIN = "https://app.example.test"

CLIENT_LOGGER_NAME = "app.core.client_ip_address"

# Invented client addresses (RFC 5737).
FIRST_CLIENT_ADDRESS = "203.0.113.7"
SECOND_CLIENT_ADDRESS = "203.0.113.8"
FORGED_ADDRESS = "198.51.100.1"

HEALTH_PATH = "/health"
GENERAL_ROUTE_PATH = "/test-only/general"
AUTHENTICATION_ROUTE_PATH = "/test-only/authentication"
UPLOAD_ROUTE_PATH = "/test-only/upload"
CHAT_ROUTE_PATH = "/test-only/chat"
EXPORT_ROUTE_PATH = "/test-only/export"

# The three routes with a limit per user.
USER_ROUTE_PATHS = [UPLOAD_ROUTE_PATH, CHAT_ROUTE_PATH, EXPORT_ROUTE_PATH]

# The header that tells the fake user dependency which user sends the request.
TEST_USER_HEADER = "X-Test-User-Id"

# Two requests are allowed in one window for a group under test.
SMALL_LIMIT = 2
LARGE_LIMIT = 1000


@dataclass
class RateLimitTestApp:
    """The app of one test and the counter store behind its rate limiter.

    Attributes:
        application: The real app, with the test-only routes.
        store: The counter store. A test can read its counters and calls, and
            set `is_unavailable` on it.
    """

    application: FastAPI
    store: InMemoryRateLimitCounterStore


def _build_test_groups() -> RateLimitGroups:
    # The real groups, with small limits for the groups under test and large
    # ones for the two general limits.
    settings = load_settings(environment_file=None).model_copy(
        update={
            "rate_limit_per_minute_ip": LARGE_LIMIT,
            "rate_limit_per_minute_user": LARGE_LIMIT,
            "rate_limit_authentication_per_15_minutes_ip": SMALL_LIMIT,
            "rate_limit_uploads_per_hour_user": SMALL_LIMIT,
            "rate_limit_chat_per_minute_user": SMALL_LIMIT,
            "rate_limit_exports_per_day_user": SMALL_LIMIT,
        }
    )
    return build_rate_limit_groups(settings)


async def _get_fake_user(request: Request) -> AuthenticatedUser:
    # The user comes from a header, so a test can send as different users.
    user_id = UUID(request.headers[TEST_USER_HEADER])
    access_token = VerifiedAccessToken(
        user_id=user_id,
        session_id=uuid4(),
        mfa_level=MfaLevel.SINGLE_FACTOR,
        authentication_methods=(),
        session_started_at=START,
        password_authenticated_at=None,
        expires_at=START + timedelta(hours=1),
    )
    user = build_user(id=user_id, account_status=AccountStatus.ACTIVE.value)
    return AuthenticatedUser(
        user=user,
        access_token=access_token,
        raw_access_token=SecretStr("test-access-token"),
    )


async def _get_fake_plan_user(current_user: CurrentUser) -> AuthenticatedUser:
    # Every fake user has a running plan. These tests have no database; the
    # real check is in `test_access_levels.py`.
    return current_user


@pytest.fixture
def rate_limit_test_app() -> RateLimitTestApp:
    """Give the real app with test-only routes, a fixed clock and a store.

    Returns:
        The app and its counter store.
    """
    # The real app, with a fixed clock and the store in memory.
    application = create_app()
    store = InMemoryRateLimitCounterStore()
    application.state.rate_limiter = RateLimiter(store, ManualClock(START))
    application.state.rate_limit_groups = _build_test_groups()

    # The user groups need a logged-in user. A fake one replaces the token
    # check (the real check is in `test_current_user.py`).
    application.dependency_overrides[get_current_user] = _get_fake_user
    application.dependency_overrides[get_plan_user] = _get_fake_plan_user

    @application.get(GENERAL_ROUTE_PATH)
    async def get_general_route_for_test() -> dict[str, str]:
        return {"status": "ok"}

    @application.get(AUTHENTICATION_ROUTE_PATH, dependencies=[AuthenticationRateLimit])
    async def get_authentication_route_for_test() -> dict[str, str]:
        return {"status": "ok"}

    @application.get(UPLOAD_ROUTE_PATH, dependencies=[UploadRateLimit])
    async def get_upload_route_for_test() -> dict[str, str]:
        return {"status": "ok"}

    @application.get(CHAT_ROUTE_PATH, dependencies=[ChatRateLimit])
    async def get_chat_route_for_test() -> dict[str, str]:
        return {"status": "ok"}

    @application.get(EXPORT_ROUTE_PATH, dependencies=[ExportRateLimit])
    async def get_export_route_for_test() -> dict[str, str]:
        return {"status": "ok"}

    return RateLimitTestApp(application=application, store=store)


@asynccontextmanager
async def create_client(
    application: FastAPI, client_address: str = FIRST_CLIENT_ADDRESS
) -> AsyncIterator[httpx.AsyncClient]:
    """Give an HTTP client that the app sees with this connection address.

    Args:
        application: The app to talk to.
        client_address: The IP address of the connection, as the app reads it.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application, client=(client_address, 50000)),
        base_url="http://test",
    ) as http_client:
        yield http_client


@pytest.fixture
async def client(
    rate_limit_test_app: RateLimitTestApp,
) -> AsyncIterator[httpx.AsyncClient]:
    """Give an HTTP client with the address of the first test client.

    Args:
        rate_limit_test_app: The app of the test.

    Yields:
        A client that talks to the app in memory.
    """
    async with create_client(rate_limit_test_app.application) as http_client:
        yield http_client


def _lower_general_ip_limit(test_app: RateLimitTestApp) -> None:
    # Only the tests of the general IP limit need a small value.
    groups = test_app.application.state.rate_limit_groups
    test_app.application.state.rate_limit_groups = replace(
        groups, general_ip=replace(groups.general_ip, limit=SMALL_LIMIT)
    )


def _close_general_ip_limit(test_app: RateLimitTestApp) -> None:
    # The real general limit fails open. This one refuses requests when Redis
    # is down, to test the answer of the middleware.
    groups = test_app.application.state.rate_limit_groups
    test_app.application.state.rate_limit_groups = replace(
        groups,
        general_ip=replace(
            groups.general_ip, allow_requests_when_store_unavailable=False
        ),
    )


def _build_counter_key(group_name: str, window_seconds: int, identifier: str) -> str:
    # The key form of SECURITY §11: the name of the limit, the number of the
    # window and who is counted.
    window_number = int(START.timestamp() // window_seconds)
    return f"rate_limit:{group_name}:{window_number}:{identifier}"


def _build_user_headers(user_id: UUID | None = None) -> dict[str, str]:
    return {TEST_USER_HEADER: str(user_id or uuid4())}


async def _send_requests(
    http_client: httpx.AsyncClient,
    path: str,
    request_count: int,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    # Send the requests one after the other and return the last answer.
    response = await http_client.get(path, headers=headers)
    for _ in range(request_count - 1):
        response = await http_client.get(path, headers=headers)
    return response


# --- General limit per IP address (the middleware) ----------------------------


async def test_general_limit_returns_429_problem_details_when_ip_limit_passed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: two requests are allowed.
    _lower_general_ip_limit(rate_limit_test_app)

    # Act: the third request is one too many.
    response = await _send_requests(client, GENERAL_ROUTE_PATH, SMALL_LIMIT + 1)

    # Assert: the standard error form, with 40 seconds left in the window.
    assert response.status_code == 429
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["retry-after"] == "40"
    body = response.json()
    assert body["status"] == 429
    assert body["code"] == "rate_limited"
    assert body["title"] == "Too many requests"
    assert body["type"] == f"{FRONTEND_ORIGIN}/problems/rate_limited"
    assert body["instance"] == GENERAL_ROUTE_PATH


async def test_general_limit_answer_matches_route_answer_when_limits_passed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: client 1 passes the lowered general limit. Then the original
    # groups (large general limit) are put back, so client 2 can pass the
    # authentication limit of a route.
    application = rate_limit_test_app.application
    original_groups = application.state.rate_limit_groups
    _lower_general_ip_limit(rate_limit_test_app)
    middleware_response = await _send_requests(
        client, GENERAL_ROUTE_PATH, SMALL_LIMIT + 1
    )
    application.state.rate_limit_groups = original_groups
    async with create_client(application, SECOND_CLIENT_ADDRESS) as second_client:
        route_response = await _send_requests(
            second_client, AUTHENTICATION_ROUTE_PATH, SMALL_LIMIT + 1
        )

    # Act: leave out the path, which differs.
    middleware_body = middleware_response.json()
    route_body = route_response.json()
    del middleware_body["instance"]
    del route_body["instance"]

    # Assert: the same form. The retry times differ, because the windows
    # differ: 60 seconds for the general limit and 900 for authentication.
    assert middleware_response.status_code == 429
    assert route_response.status_code == 429
    assert middleware_body == route_body
    assert (
        middleware_response.headers["content-type"]
        == route_response.headers["content-type"]
    )
    assert middleware_response.headers["retry-after"] == "40"
    assert route_response.headers["retry-after"] == "880"


async def test_general_limit_counts_each_ip_address_separately_when_limit_passed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: client 1 passes the limit.
    _lower_general_ip_limit(rate_limit_test_app)
    first_response = await _send_requests(client, GENERAL_ROUTE_PATH, SMALL_LIMIT + 1)

    # Act: client 2 sends one request.
    async with create_client(
        rate_limit_test_app.application, SECOND_CLIENT_ADDRESS
    ) as second_client:
        second_response = await second_client.get(GENERAL_ROUTE_PATH)

    # Assert: client 2 has its own counter, and Redis holds no address.
    assert first_response.status_code == 429
    assert second_response.status_code == 200
    counters = rate_limit_test_app.store.counters
    assert len(counters) == 2
    for counter_key in counters:
        assert FIRST_CLIENT_ADDRESS not in counter_key
        assert SECOND_CLIENT_ADDRESS not in counter_key


async def test_general_limit_does_not_count_request_when_path_is_health(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: two requests are allowed.
    _lower_general_ip_limit(rate_limit_test_app)

    # Act: the health check of Docker and Render must always work.
    responses = [await client.get(HEALTH_PATH) for _ in range(SMALL_LIMIT + 3)]

    # Assert: no request is limited, and none is counted.
    status_codes = [response.status_code for response in responses]
    assert status_codes == [200] * (SMALL_LIMIT + 3)
    assert rate_limit_test_app.store.calls == []


async def test_general_limit_returns_200_when_store_down_and_limit_open(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: Redis is down. The general limit fails open.
    rate_limit_test_app.store.is_unavailable = True

    # Act
    response = await client.get(GENERAL_ROUTE_PATH)

    # Assert
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_general_limit_returns_503_problem_details_when_store_down_and_closed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: Redis is down, and this limit refuses requests then.
    _close_general_ip_limit(rate_limit_test_app)
    rate_limit_test_app.store.is_unavailable = True

    # Act
    response = await client.get(GENERAL_ROUTE_PATH)

    # Assert: the middleware builds the answer itself, in the standard form.
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "service_unavailable"
    assert response.json()["instance"] == GENERAL_ROUTE_PATH
    assert "retry-after" not in response.headers


async def test_general_limit_exposes_retry_after_to_frontend_when_origin_allowed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: a browser of the web app sends the requests.
    _lower_general_ip_limit(rate_limit_test_app)

    # Act
    response = await _send_requests(
        client,
        GENERAL_ROUTE_PATH,
        SMALL_LIMIT + 1,
        headers={"Origin": FRONTEND_ORIGIN},
    )

    # Assert: the `429` of the middleware has the CORS headers, so the
    # frontend can read `Retry-After` (SECURITY §12).
    assert response.status_code == 429
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    assert "Retry-After" in response.headers["access-control-expose-headers"]


async def test_general_limit_counts_unknown_clients_together_when_address_not_found(
    rate_limit_test_app: RateLimitTestApp,
    client: httpx.AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: one proxy is trusted, but the requests have no
    # `X-Forwarded-For` header, so no address is found.
    _lower_general_ip_limit(rate_limit_test_app)
    rate_limit_test_app.application.state.trusted_proxy_count = 1

    # Act: two clients with different addresses send three requests together.
    with caplog.at_level(logging.WARNING, logger=CLIENT_LOGGER_NAME):
        first_response = await client.get(GENERAL_ROUTE_PATH)
        async with create_client(
            rate_limit_test_app.application, SECOND_CLIENT_ADDRESS
        ) as second_client:
            second_response = await second_client.get(GENERAL_ROUTE_PATH)
            third_response = await second_client.get(GENERAL_ROUTE_PATH)

    # Assert: they share the counter `unknown`, so the third request is
    # refused. Each request writes one WARNING line, without an address.
    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert third_response.status_code == 429
    assert list(rate_limit_test_app.store.counters) == [
        _build_counter_key("general_ip", 60, "unknown")
    ]
    warnings = [
        record for record in caplog.records if record.name == CLIENT_LOGGER_NAME
    ]
    assert len(warnings) == 3
    assert FIRST_CLIENT_ADDRESS not in caplog.text
    assert SECOND_CLIENT_ADDRESS not in caplog.text


async def test_general_limit_counts_forwarded_client_when_one_proxy_is_trusted(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: one proxy is trusted. The client wrote the first entry, our
    # proxy added the second one. The connection address is the first test
    # client, which stands for the proxy.
    application = rate_limit_test_app.application
    application.state.trusted_proxy_count = 1
    expected_identifier = build_client_ip_identifier(
        ipaddress.ip_address(SECOND_CLIENT_ADDRESS),
        application.state.rate_limit_ip_hash_key,
    )

    # Act
    response = await client.get(
        GENERAL_ROUTE_PATH,
        headers={"X-Forwarded-For": f"{FORGED_ADDRESS}, {SECOND_CLIENT_ADDRESS}"},
    )

    # Assert: the counter is the one of the entry that our proxy added, and
    # not the one of the connection or of the forged entry.
    assert response.status_code == 200
    assert list(rate_limit_test_app.store.counters) == [
        _build_counter_key("general_ip", 60, expected_identifier)
    ]


async def test_general_limit_skips_cors_preflight_when_origin_allowed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: a real preflight: `OPTIONS` with `Origin` and
    # `Access-Control-Request-Method`. More preflights than the limit allows.
    _lower_general_ip_limit(rate_limit_test_app)
    headers = {"Origin": FRONTEND_ORIGIN, "Access-Control-Request-Method": "GET"}

    # Act
    responses = [
        await client.options(GENERAL_ROUTE_PATH, headers=headers)
        for _ in range(SMALL_LIMIT + 1)
    ]

    # Assert: CORS answers every preflight itself, and the limiter is never
    # called (MEMORY D-181).
    for response in responses:
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
        assert response.headers["access-control-max-age"] == "600"
    assert rate_limit_test_app.store.calls == []


async def test_general_limit_counts_options_request_when_it_is_not_a_preflight(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange and act: `OPTIONS` with an `Origin`, but without
    # `Access-Control-Request-Method`, is not a preflight.
    response = await client.options(
        GENERAL_ROUTE_PATH, headers={"Origin": FRONTEND_ORIGIN}
    )

    # Assert: CORS passes it on, the middleware counts it, and the route has
    # no `OPTIONS` method.
    assert response.status_code == 405
    assert len(rate_limit_test_app.store.calls) == 1


# --- Authentication limit per IP address (a route dependency) -----------------


async def test_authentication_limit_returns_429_when_ip_limit_passed(
    client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange and act: the third request is one too many.
    response = await _send_requests(client, AUTHENTICATION_ROUTE_PATH, SMALL_LIMIT + 1)

    # Assert: the window is 15 minutes, 20 seconds of it are over.
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert response.json()["instance"] == AUTHENTICATION_ROUTE_PATH
    assert response.headers["retry-after"] == "880"


async def test_authentication_limit_counts_each_ip_address_separately_when_passed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: client 1 passes the limit.
    first_response = await _send_requests(
        client, AUTHENTICATION_ROUTE_PATH, SMALL_LIMIT + 1
    )

    # Act: client 2 sends one request.
    async with create_client(
        rate_limit_test_app.application, SECOND_CLIENT_ADDRESS
    ) as second_client:
        second_response = await second_client.get(AUTHENTICATION_ROUTE_PATH)

    # Assert
    assert first_response.status_code == 429
    assert second_response.status_code == 200


async def test_authentication_limit_returns_503_when_store_down_and_limit_closed(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: Redis is down. The general limit lets the request pass, but the
    # authentication limit refuses it: it protects against guessing codes
    # (MEMORY K-48).
    rate_limit_test_app.store.is_unavailable = True

    # Act
    response = await client.get(AUTHENTICATION_ROUTE_PATH)

    # Assert
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "service_unavailable"
    assert "retry-after" not in response.headers


# --- Upload, chat and export limits per user (route dependencies) -------------


@pytest.mark.parametrize("route_path", USER_ROUTE_PATHS)
async def test_user_limit_returns_429_when_same_user_passes_limit(
    client: httpx.AsyncClient, route_path: str
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange and act: one user sends one request too many.
    response = await _send_requests(
        client, route_path, SMALL_LIMIT + 1, headers=_build_user_headers()
    )

    # Assert
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert "retry-after" in response.headers


@pytest.mark.parametrize("route_path", USER_ROUTE_PATHS)
async def test_user_limit_counts_each_user_separately_when_one_ip_sends_both(
    client: httpx.AsyncClient, route_path: str
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: the first user passes the limit. Both users send from the same
    # IP address, so a count per IP address would refuse the second user too.
    first_response = await _send_requests(
        client, route_path, SMALL_LIMIT + 1, headers=_build_user_headers()
    )

    # Act
    second_response = await client.get(route_path, headers=_build_user_headers())

    # Assert
    assert first_response.status_code == 429
    assert second_response.status_code == 200


@pytest.mark.parametrize("route_path", USER_ROUTE_PATHS)
async def test_user_limit_returns_503_when_store_down_and_limit_closed(
    rate_limit_test_app: RateLimitTestApp,
    client: httpx.AsyncClient,
    route_path: str,
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: Redis is down. These limits protect work that needs Redis
    # anyway (the background tasks), so they refuse the request.
    rate_limit_test_app.store.is_unavailable = True

    # Act
    response = await client.get(route_path, headers=_build_user_headers())

    # Assert
    assert response.status_code == 503
    assert response.json()["code"] == "service_unavailable"
    assert "retry-after" not in response.headers


@pytest.mark.parametrize(
    ("route_path", "group_name", "window_seconds"),
    [
        (UPLOAD_ROUTE_PATH, "upload", 3600),
        (CHAT_ROUTE_PATH, "chat", 60),
        (EXPORT_ROUTE_PATH, "export", 86400),
    ],
    ids=["upload", "chat", "export"],
)
async def test_user_limit_counts_by_user_id_when_request_is_allowed(
    rate_limit_test_app: RateLimitTestApp,
    client: httpx.AsyncClient,
    route_path: str,
    group_name: str,
    window_seconds: int,
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange
    user_id = uuid4()

    # Act
    response = await client.get(route_path, headers=_build_user_headers(user_id))

    # Assert: the counter has the name of the group, the window of the group
    # (one hour, one minute, one day) and the id of the user.
    expected_key = _build_counter_key(group_name, window_seconds, str(user_id))
    assert response.status_code == 200
    assert rate_limit_test_app.store.counters.get(expected_key) == 1


async def test_user_limit_does_not_count_request_when_login_is_missing(
    rate_limit_test_app: RateLimitTestApp, client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange: take the fake user away, so the real login check runs.
    rate_limit_test_app.application.dependency_overrides.clear()

    # Act: a request without a token.
    response = await client.get(UPLOAD_ROUTE_PATH)

    # Assert: refused with `401`, and the upload limit was not counted. Only
    # the general limit per IP address counted the request.
    assert response.status_code == 401
    counter_keys = list(rate_limit_test_app.store.counters)
    assert len(counter_keys) == 1
    assert counter_keys[0].startswith("rate_limit:general_ip:")
    assert not any(key.startswith("rate_limit:upload:") for key in counter_keys)
