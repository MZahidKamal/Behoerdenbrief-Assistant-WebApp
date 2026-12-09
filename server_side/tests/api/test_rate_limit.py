"""API tests: a route with a rate limit answers `429 rate_limited` (API_DESIGN §1.9).

The app is the real one, with a clock that stands still and a counter store in
memory, so no Redis is needed. The routes under `/test-only` exist only in the
fixture; `create_app` never adds them.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated

import allure
import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient, Response

from app.core.dependencies import get_rate_limiter
from app.core.rate_limit import RateLimit, RateLimiter
from app.main import create_app
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
RATE_LIMIT_STORY = "API_DESIGN §1.9"

# 20 seconds into a window of 60 seconds: 12:00:00 UTC is the start of a window.
START = datetime(2026, 12, 9, 12, 0, tzinfo=UTC) + timedelta(seconds=20)

# The allowed origin from `tests/conftest.py`.
FRONTEND_ORIGIN = "https://app.example.test"

OPEN_ROUTE_PATH = "/test-only/rate-limit-open"
CLOSED_ROUTE_PATH = "/test-only/rate-limit-closed"

# Two requests are allowed in one window. The "open" limit allows requests when
# Redis is down, the "closed" limit refuses them.
OPEN_LIMIT = RateLimit(
    name="example_open",
    limit=2,
    window_seconds=60,
    allow_requests_when_store_unavailable=True,
)
CLOSED_LIMIT = RateLimit(
    name="example_closed",
    limit=2,
    window_seconds=60,
    allow_requests_when_store_unavailable=False,
)


@pytest.fixture
def rate_limit_store() -> InMemoryRateLimitCounterStore:
    """Give a new counter store in memory, made only for this test.

    Returns:
        The store. The test can set `is_unavailable` on it.
    """
    return InMemoryRateLimitCounterStore()


@pytest.fixture
async def rate_limited_client(
    rate_limit_store: InMemoryRateLimitCounterStore,
) -> AsyncIterator[AsyncClient]:
    """Give an HTTP client for the real app with two rate limited test routes.

    Args:
        rate_limit_store: The counter store of the app's rate limiter.

    Yields:
        A client that talks to the app in memory.
    """
    # The real app, with a fixed clock and the store in memory.
    application = create_app()
    application.state.rate_limiter = RateLimiter(rate_limit_store, ManualClock(START))

    @application.get(OPEN_ROUTE_PATH)
    async def get_open_route_for_test(
        rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    ) -> dict[str, str]:
        await rate_limiter.check_rate_limit(OPEN_LIMIT, "test-client")
        return {"status": "ok"}

    @application.get(CLOSED_ROUTE_PATH)
    async def get_closed_route_for_test(
        rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    ) -> dict[str, str]:
        await rate_limiter.check_rate_limit(CLOSED_LIMIT, "test-client")
        return {"status": "ok"}

    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://test",
    ) as client:
        yield client


async def _send_requests(
    client: AsyncClient,
    path: str,
    request_count: int,
    headers: dict[str, str] | None = None,
) -> Response:
    # Send the requests one after the other and return the last answer.
    response = await client.get(path, headers=headers)
    for _ in range(request_count - 1):
        response = await client.get(path, headers=headers)
    return response


async def test_limited_route_returns_200_when_under_limit(
    rate_limited_client: AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange and act: the second request is exactly at the limit of 2.
    response = await _send_requests(rate_limited_client, OPEN_ROUTE_PATH, 2)

    # Assert: no `Retry-After` on a normal answer.
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "retry-after" not in response.headers


async def test_limited_route_returns_429_problem_details_when_limit_passed(
    rate_limited_client: AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange and act: the third request is one too many.
    response = await _send_requests(rate_limited_client, OPEN_ROUTE_PATH, 3)

    # Assert: the standard error form (API_DESIGN §3.1, §3.3).
    assert response.status_code == 429
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == 429
    assert body["code"] == "rate_limited"
    assert body["title"] == "Too many requests"
    assert body["type"] == f"{FRONTEND_ORIGIN}/problems/rate_limited"
    assert body["instance"] == OPEN_ROUTE_PATH


async def test_limited_route_sends_retry_after_header_when_limit_passed(
    rate_limited_client: AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange and act: 20 seconds into a window of 60 seconds.
    response = await _send_requests(rate_limited_client, OPEN_ROUTE_PATH, 3)

    # Assert: 40 seconds are left.
    assert response.status_code == 429
    assert response.headers.get("retry-after") == "40"


async def test_limited_route_exposes_retry_after_to_frontend_when_origin_allowed(
    rate_limited_client: AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange and act: a browser of the web app sends the requests.
    response = await _send_requests(
        rate_limited_client,
        OPEN_ROUTE_PATH,
        3,
        headers={"Origin": FRONTEND_ORIGIN},
    )

    # Assert: the frontend may read `Retry-After` (SECURITY §12).
    assert response.status_code == 429
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    exposed_headers = response.headers.get("access-control-expose-headers", "")
    assert "Retry-After" in exposed_headers


async def test_limited_route_returns_503_problem_details_when_store_down_and_closed(
    rate_limited_client: AsyncClient,
    rate_limit_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: Redis is down, and this limit refuses requests then.
    rate_limit_store.is_unavailable = True

    # Act
    response = await rate_limited_client.get(CLOSED_ROUTE_PATH)

    # Assert
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "service_unavailable"
    assert "retry-after" not in response.headers


async def test_limited_route_returns_200_when_store_down_and_open(
    rate_limited_client: AsyncClient,
    rate_limit_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: Redis is down, and this limit allows requests then.
    rate_limit_store.is_unavailable = True

    # Act
    response = await rate_limited_client.get(OPEN_ROUTE_PATH)

    # Assert
    assert response.status_code == 200
