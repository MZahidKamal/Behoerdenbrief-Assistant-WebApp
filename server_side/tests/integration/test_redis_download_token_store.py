"""Integration tests for the Redis store in `app/core/download_tokens.py`.

They need a running Redis (`TEST_REDIS_URL`, a database from 1 to 15). The
fixture `test_redis_client` empties that database before each test. Only the
tests of an unreachable Redis need none: nothing listens at their address.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import allure
import pytest
from pydantic import SecretStr
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.download_tokens import (
    DownloadDisposition,
    DownloadTokenStoreUnavailableError,
    FileDownload,
    RedisDownloadTokenStore,
    create_download_token,
    take_file_download,
)
from app.core.redis_client import create_redis_client
from app.integrations.storage.base import StorageBucket
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
DOWNLOAD_STORY = "SECURITY §7"

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)

EXAMPLE_KEY = "download_token:invented-hash"
EXAMPLE_VALUE = '{"file_name":"invented-value"}'

EXPORT = FileDownload(
    bucket=StorageBucket.EXPORTS,
    storage_path=(
        "11111111-1111-4111-8111-111111111111/33333333-3333-4333-8333-333333333333"
    ),
    content_type="application/zip",
    file_name="data_export_2026-12-23.zip",
    disposition=DownloadDisposition.ATTACHMENT,
)


@pytest.fixture
async def unreachable_redis_client() -> AsyncIterator[Redis]:
    """Give a client for an address where nothing listens.

    Yields:
        The client. It is closed after the test.
    """
    redis_client = create_redis_client(SecretStr("redis://127.0.0.1:1/15"))
    try:
        yield redis_client
    finally:
        await redis_client.aclose()


async def test_take_value_returns_saved_value_when_key_exists(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    store = RedisDownloadTokenStore(test_redis_client)
    await store.save_value(EXAMPLE_KEY, EXAMPLE_VALUE, 900)

    # Act
    value = await store.take_value(EXAMPLE_KEY)

    # Assert: the value comes back once, and the key is gone.
    assert value == EXAMPLE_VALUE.encode("utf-8")
    assert await test_redis_client.exists(EXAMPLE_KEY) == 0


async def test_take_value_returns_none_when_key_is_missing(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    value = await RedisDownloadTokenStore(test_redis_client).take_value(EXAMPLE_KEY)

    # Assert
    assert value is None


async def test_save_value_sets_expiry_when_key_is_new(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    await RedisDownloadTokenStore(test_redis_client).save_value(
        EXAMPLE_KEY, EXAMPLE_VALUE, 900
    )

    # Assert: `-1` would mean that the key lives forever.
    remaining_seconds = await test_redis_client.ttl(EXAMPLE_KEY)
    assert 890 < remaining_seconds <= 900


async def test_download_token_is_not_in_redis_when_token_was_created(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    download_token_response = await create_download_token(
        EXPORT,
        download_token_store=RedisDownloadTokenStore(test_redis_client),
        clock=ManualClock(NOW),
    )

    # Assert: neither a key nor a value holds the token, and the key expires.
    download_token = download_token_response.download_url.rsplit("/", 1)[1].encode()
    keys = await test_redis_client.keys("*")
    assert len(keys) == 1
    assert download_token not in keys[0]
    stored_value = await test_redis_client.get(keys[0])
    assert isinstance(stored_value, bytes)
    assert download_token not in stored_value
    assert 890 < await test_redis_client.ttl(keys[0]) <= 900


async def test_only_one_request_wins_when_many_use_the_token_together(
    test_redis_client: Redis,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    store = RedisDownloadTokenStore(test_redis_client)
    clock = ManualClock(NOW)
    download_token_response = await create_download_token(
        EXPORT, download_token_store=store, clock=clock
    )
    download_token = download_token_response.download_url.rsplit("/", 1)[1]

    # Act: every call has its own connection, so they really overlap.
    results = await asyncio.gather(
        *(
            take_file_download(download_token, download_token_store=store, clock=clock)
            for _ in range(20)
        )
    )

    # Assert
    assert [result for result in results if result is not None] == [EXPORT]


async def test_save_value_raises_own_error_when_redis_is_unreachable(
    unreachable_redis_client: Redis, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act: both error types are caught here, so the asserts below decide.
    with (
        caplog.at_level(logging.DEBUG),
        pytest.raises(
            (DownloadTokenStoreUnavailableError, RedisError)
        ) as error_information,
    ):
        await RedisDownloadTokenStore(unreachable_redis_client).save_value(
            EXAMPLE_KEY, EXAMPLE_VALUE, 900
        )

    # Assert
    _assert_own_error_without_values(error_information.value, caplog, "save_value")


async def test_take_value_raises_own_error_when_redis_is_unreachable(
    unreachable_redis_client: Redis, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    with (
        caplog.at_level(logging.DEBUG),
        pytest.raises(
            (DownloadTokenStoreUnavailableError, RedisError)
        ) as error_information,
    ):
        await RedisDownloadTokenStore(unreachable_redis_client).take_value(EXAMPLE_KEY)

    # Assert
    _assert_own_error_without_values(error_information.value, caplog, "take_value")


def _assert_own_error_without_values(
    error: BaseException, caplog: pytest.LogCaptureFixture, operation_name: str
) -> None:
    # Our own error, and no Redis error is attached to it.
    assert isinstance(error, DownloadTokenStoreUnavailableError)
    assert error.__cause__ is None
    assert error.__context__ is None

    # One WARNING line of our own; no line, also at DEBUG, has key or value.
    # A refused connection is slow on Windows, so there the time limit ends it.
    (record,) = [record for record in caplog.records if record.name.startswith("app.")]
    assert record.levelno == logging.WARNING
    assert vars(record).get("operation_name") == operation_name
    assert vars(record).get("error_type") in ("ConnectionError", "TimeoutError")
    all_values = " ".join(
        str(value) for record in caplog.records for value in vars(record).values()
    )
    assert EXAMPLE_KEY not in all_values
    assert "invented-value" not in all_values
