"""Unit tests for the guard in `tests/support/redis_test_database.py`.

The client is a mock, so no test connects to Redis. The tests check that
`FLUSHDB` is never awaited for a database that the app could use.
"""

from unittest.mock import AsyncMock

import allure
import pytest

from tests.support.redis_test_database import empty_test_redis_database

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3, ARCHITECTURE §9.2).
TEST_DATA_STORY = "ARCHITECTURE §9.2"


def _make_redis_client(connection_kwargs: dict[str, object]) -> AsyncMock:
    # A client whose connection settings are the given ones. Every method
    # (such as `flushdb`) only records that it was called.
    redis_client = AsyncMock()
    redis_client.connection_pool.connection_kwargs = connection_kwargs
    return redis_client


@pytest.mark.parametrize(
    "connection_kwargs",
    [{"db": 0}, {}, {"db": 16}],
    ids=["database_0", "no_database", "database_16"],
)
async def test_empty_test_redis_database_raises_error_when_database_is_not_1_to_15(
    connection_kwargs: dict[str, object],
) -> None:
    allure.dynamic.story(TEST_DATA_STORY)

    # Arrange
    redis_client = _make_redis_client(connection_kwargs)

    # Act
    with pytest.raises(RuntimeError) as error_information:
        await empty_test_redis_database(redis_client)

    # Assert: refused, and nothing was deleted.
    assert "Refusing to empty" in str(error_information.value)
    redis_client.flushdb.assert_not_awaited()


@pytest.mark.parametrize("database_number", [1, 15])
async def test_empty_test_redis_database_flushes_when_database_is_1_or_15(
    database_number: int,
) -> None:
    allure.dynamic.story(TEST_DATA_STORY)

    # Arrange
    redis_client = _make_redis_client({"db": database_number})

    # Act
    await empty_test_redis_database(redis_client)

    # Assert
    redis_client.flushdb.assert_awaited_once()
