"""Integration tests for the Redis counter store in `app/core/rate_limit.py`.

They need a running Redis (`TEST_REDIS_URL`, a database from 1 to 15). The
fixture `test_redis_client` empties that database before each test. Only the
last test needs no Redis: it uses an address where nothing listens.
"""

import allure
import pytest
from pydantic import SecretStr
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.rate_limit import (
    RateLimitStoreUnavailableError,
    RedisRateLimitCounterStore,
)
from app.core.redis_client import create_redis_client

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
RATE_LIMIT_STORY = "SECURITY §11"

EXAMPLE_KEY = "rate_limit:example:1:user-1"
OTHER_EXAMPLE_KEY = "rate_limit:example:1:user-2"


async def test_increment_counter_returns_next_count_when_called_again(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    store = RedisRateLimitCounterStore(test_redis_client)

    # Act
    counts = [await store.increment_counter(EXAMPLE_KEY, 60) for _ in range(3)]

    # Assert
    assert counts == [1, 2, 3]


async def test_increment_counter_sets_expiry_when_key_is_new(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    store = RedisRateLimitCounterStore(test_redis_client)

    # Act
    await store.increment_counter(EXAMPLE_KEY, 60)

    # Assert: the key will be deleted within 60 seconds. `-1` would mean that
    # it lives forever.
    remaining_seconds = await test_redis_client.ttl(EXAMPLE_KEY)
    assert 0 < remaining_seconds <= 60


async def test_increment_counter_keeps_expiry_when_key_exists(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    store = RedisRateLimitCounterStore(test_redis_client)
    await store.increment_counter(EXAMPLE_KEY, 60)

    # Act: a later request asks for a much longer expiry.
    await store.increment_counter(EXAMPLE_KEY, 3600)

    # Assert: the counter still ends with its first window.
    remaining_seconds = await test_redis_client.ttl(EXAMPLE_KEY)
    assert 0 < remaining_seconds <= 60


async def test_increment_counter_counts_separately_when_keys_differ(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    store = RedisRateLimitCounterStore(test_redis_client)
    await store.increment_counter(EXAMPLE_KEY, 60)
    await store.increment_counter(EXAMPLE_KEY, 60)

    # Act
    count_of_other_key = await store.increment_counter(OTHER_EXAMPLE_KEY, 60)

    # Assert
    assert count_of_other_key == 1


async def test_increment_counter_raises_error_when_redis_is_unreachable() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: nothing listens on port 1, so the connection is refused.
    redis_client = create_redis_client(SecretStr("redis://127.0.0.1:1/15"))
    store = RedisRateLimitCounterStore(redis_client)

    # Act: both error types are caught here, so the asserts below decide.
    try:
        with pytest.raises(
            (RateLimitStoreUnavailableError, RedisError)
        ) as error_information:
            await store.increment_counter(EXAMPLE_KEY, 60)
    finally:
        await redis_client.aclose()

    # Assert: our own error, caused by the Redis error, with no key in it.
    assert isinstance(error_information.value, RateLimitStoreUnavailableError)
    assert isinstance(error_information.value.__cause__, RedisError)
    assert EXAMPLE_KEY not in str(error_information.value)
