"""Integration tests for the Redis test database guard.

They need a running Redis (`TEST_REDIS_URL`, a database from 1 to 15).
"""

import allure
from redis.asyncio import Redis

from app.core.config import ALLOWED_TEST_REDIS_DATABASE_NUMBERS
from tests.support.redis_test_database import empty_test_redis_database

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3, ARCHITECTURE §9.2).
TEST_DATA_STORY = "ARCHITECTURE §9.2"


async def test_empty_test_redis_database_deletes_keys_when_database_is_for_tests(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(TEST_DATA_STORY)

    # Arrange
    await test_redis_client.set("example_key", "example_value")

    # Act
    await empty_test_redis_database(test_redis_client)

    # Assert
    assert await test_redis_client.exists("example_key") == 0


async def test_test_redis_client_uses_allowed_database_when_fixture_creates_it(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(TEST_DATA_STORY)

    # Arrange and act: the number comes from a real client, not from a mock.
    database_number = test_redis_client.connection_pool.connection_kwargs.get("db")

    # Assert: this is the number that the guard reads (never database 0).
    assert database_number in ALLOWED_TEST_REDIS_DATABASE_NUMBERS
