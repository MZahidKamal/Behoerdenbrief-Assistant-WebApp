"""Unit tests for the rate limiter in `app/core/rate_limit.py`.

The tests use a store in memory and a clock that the test moves forward, so
none of them needs Redis or waits for a real second (RULES §10.2).
"""

import logging
from datetime import UTC, datetime, timedelta

import allure
import pytest
from pydantic import SecretStr

from app.core.rate_limit import (
    REDIS_TIMEOUT_SECONDS,
    RateLimit,
    RateLimiter,
    RateLimitExceededError,
    RateLimitServiceUnavailableError,
    RateLimitStoreUnavailableError,
    create_redis_client,
)
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
RATE_LIMIT_STORY = "SECURITY §11"

# 12:00:00 UTC is exactly the start of a 60-second window, because 60 divides
# the seconds since 1970. So "START + 20 seconds" is 20 seconds into a window.
START = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
WINDOW_SECONDS = 60

GENERAL_LIMIT = RateLimit(
    name="general",
    limit=3,
    window_seconds=WINDOW_SECONDS,
    allow_requests_when_store_unavailable=True,
)
AUTHENTICATION_LIMIT = RateLimit(
    name="authentication",
    limit=3,
    window_seconds=WINDOW_SECONDS,
    allow_requests_when_store_unavailable=False,
)


def _create_limiter(
    start: datetime = START,
) -> tuple[RateLimiter, InMemoryRateLimitCounterStore, ManualClock]:
    # A limiter with a store in memory and a clock that the test can move.
    store = InMemoryRateLimitCounterStore()
    clock = ManualClock(start)
    return RateLimiter(store, clock), store, clock


async def _send_requests(
    rate_limiter: RateLimiter,
    rate_limit: RateLimit,
    request_count: int,
    identifier: str = "user-1",
) -> None:
    for _ in range(request_count):
        await rate_limiter.check_rate_limit(rate_limit, identifier)


async def _read_retry_after_seconds(rate_limiter: RateLimiter) -> int:
    # Use up the limit, then send one request too many and read the answer.
    await _send_requests(rate_limiter, GENERAL_LIMIT, GENERAL_LIMIT.limit)
    with pytest.raises(RateLimitExceededError) as error_information:
        await rate_limiter.check_rate_limit(GENERAL_LIMIT, "user-1")
    return error_information.value.retry_after_seconds


async def test_check_rate_limit_allows_request_when_count_reaches_limit() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    rate_limiter, store, _clock = _create_limiter()

    # Act: the third request is exactly at the limit of 3.
    await _send_requests(rate_limiter, GENERAL_LIMIT, 3)

    # Assert: no error, and one counter that stands at 3.
    assert list(store.counters.values()) == [3]


async def test_check_rate_limit_raises_error_when_count_passes_limit() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    rate_limiter, _store, _clock = _create_limiter()
    await _send_requests(rate_limiter, GENERAL_LIMIT, 3)

    # Act
    with pytest.raises(RateLimitExceededError) as error_information:
        await rate_limiter.check_rate_limit(GENERAL_LIMIT, "user-1")

    # Assert
    assert error_information.value.status == 429
    assert error_information.value.code == "rate_limited"


async def test_check_rate_limit_sets_retry_after_to_rest_when_over_limit() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 20 seconds into a window of 60 seconds.
    rate_limiter, _store, _clock = _create_limiter(START + timedelta(seconds=20))

    # Act
    retry_after_seconds = await _read_retry_after_seconds(rate_limiter)

    # Assert: 40 seconds are left.
    assert retry_after_seconds == 40


async def test_check_rate_limit_sets_retry_after_to_one_when_one_second_left() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 59 seconds into a window of 60 seconds.
    rate_limiter, _store, _clock = _create_limiter(START + timedelta(seconds=59))

    # Act
    retry_after_seconds = await _read_retry_after_seconds(rate_limiter)

    # Assert
    assert retry_after_seconds == 1


async def test_check_rate_limit_rounds_retry_after_up_when_time_has_fraction() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 20.2 seconds into the window, so 39.8 seconds are left.
    rate_limiter, _store, _clock = _create_limiter(
        START + timedelta(seconds=20, milliseconds=200)
    )

    # Act
    retry_after_seconds = await _read_retry_after_seconds(rate_limiter)

    # Assert: round up, so the client never comes back too early.
    assert retry_after_seconds == 40


async def test_check_rate_limit_allows_request_when_new_window_starts() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: the limit is used up in the middle of a window.
    rate_limiter, store, clock = _create_limiter(START + timedelta(seconds=30))
    await _send_requests(rate_limiter, GENERAL_LIMIT, 3)

    # Act: move exactly to the end of the window. A new window starts here.
    clock.move_forward(timedelta(seconds=30))
    await rate_limiter.check_rate_limit(GENERAL_LIMIT, "user-1")

    # Assert: no error, and a second counter for the new window.
    assert len(store.counters) == 2


async def test_check_rate_limit_counts_separately_when_identifiers_differ() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: one user has used up the limit.
    rate_limiter, store, _clock = _create_limiter()
    await _send_requests(rate_limiter, GENERAL_LIMIT, 3, identifier="user-1")

    # Act: another user sends a request.
    await rate_limiter.check_rate_limit(GENERAL_LIMIT, "user-2")

    # Assert: no error, and one counter for each user.
    assert len(store.counters) == 2


async def test_check_rate_limit_counts_separately_when_limit_names_differ() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: the limit "general" is used up by one user.
    rate_limiter, store, _clock = _create_limiter()
    await _send_requests(rate_limiter, GENERAL_LIMIT, 3)

    # Act: the same user sends a request under another limit.
    await rate_limiter.check_rate_limit(AUTHENTICATION_LIMIT, "user-1")

    # Assert: no error, and one counter for each limit.
    assert len(store.counters) == 2


async def test_check_rate_limit_uses_window_key_and_expiry_when_counting() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    rate_limiter, store, _clock = _create_limiter()
    window_number = (START - EPOCH) // timedelta(seconds=WINDOW_SECONDS)

    # Act
    await rate_limiter.check_rate_limit(GENERAL_LIMIT, "user-1")

    # Assert: the key has the name, the window and the identifier, and a new
    # counter lives as long as one window.
    assert store.calls == [(f"rate_limit:general:{window_number}:user-1", 60)]


@pytest.mark.parametrize("limit", [0, -1])
async def test_rate_limit_raises_value_error_when_limit_is_not_positive(
    limit: int,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    with pytest.raises(ValueError) as error_information:
        RateLimit(
            name="general",
            limit=limit,
            window_seconds=WINDOW_SECONDS,
            allow_requests_when_store_unavailable=True,
        )

    # Assert
    assert "limit" in str(error_information.value)


@pytest.mark.parametrize("window_seconds", [0, -1])
async def test_rate_limit_raises_value_error_when_window_is_not_positive(
    window_seconds: int,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    with pytest.raises(ValueError) as error_information:
        RateLimit(
            name="general",
            limit=3,
            window_seconds=window_seconds,
            allow_requests_when_store_unavailable=True,
        )

    # Assert
    assert "window" in str(error_information.value)


async def test_check_rate_limit_allows_request_when_store_is_unavailable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: Redis is down, and the limit "general" allows requests then.
    rate_limiter, store, _clock = _create_limiter()
    store.is_unavailable = True

    # Act: no error means that the request is allowed.
    with caplog.at_level(logging.WARNING):
        await rate_limiter.check_rate_limit(GENERAL_LIMIT, "user-1")

    # Assert: one WARNING with the name of the limit, never the identifier
    # (RULES §8).
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert caplog.records[0].__dict__["rate_limit_name"] == "general"
    assert "user-1" not in caplog.text


async def test_check_rate_limit_raises_503_when_store_down_and_fail_closed() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: Redis is down, and the limit "authentication" refuses then.
    rate_limiter, store, _clock = _create_limiter()
    store.is_unavailable = True

    # Act
    with pytest.raises(RateLimitServiceUnavailableError) as error_information:
        await rate_limiter.check_rate_limit(AUTHENTICATION_LIMIT, "user-1")

    # Assert
    assert error_information.value.status == 503
    assert error_information.value.code == "service_unavailable"
    assert isinstance(error_information.value.__cause__, RateLimitStoreUnavailableError)


def test_exceeded_error_has_retry_after_header_when_created() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    error = RateLimitExceededError(40)

    # Assert
    assert error.get_response_headers() == {"Retry-After": "40"}
    assert error.retry_after_seconds == 40


@pytest.mark.parametrize("name", ["", "a:b"], ids=["empty", "colon"])
async def test_rate_limit_raises_value_error_when_name_is_empty_or_has_colon(
    name: str,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act
    with pytest.raises(ValueError) as error_information:
        RateLimit(
            name=name,
            limit=3,
            window_seconds=WINDOW_SECONDS,
            allow_requests_when_store_unavailable=True,
        )

    # Assert
    assert "name" in str(error_information.value)


async def test_create_redis_client_uses_database_and_timeouts_when_url_has_path() -> (
    None
):
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Act: creating the client does not connect (nothing listens on port 1).
    redis_client = create_redis_client(SecretStr("redis://127.0.0.1:1/15"))

    # Assert: the database from the path, and a short wait for Redis (Q5).
    try:
        connection_kwargs = redis_client.connection_pool.connection_kwargs
        assert connection_kwargs.get("db") == 15
        assert connection_kwargs.get("socket_timeout") == REDIS_TIMEOUT_SECONDS
        assert connection_kwargs.get("socket_connect_timeout") == REDIS_TIMEOUT_SECONDS
    finally:
        await redis_client.aclose()
