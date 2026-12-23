"""Unit tests for the Redis client in `app/core/redis_client.py`."""

import allure
from pydantic import SecretStr

from app.core.redis_client import REDIS_TIMEOUT_SECONDS, create_redis_client

pytestmark = [allure.feature("server")]


async def test_create_redis_client_uses_database_and_timeouts_when_url_has_path() -> (
    None
):
    allure.dynamic.story("SECURITY §11")

    # Act: creating the client does not connect (nothing listens on port 1).
    redis_client = create_redis_client(SecretStr("redis://127.0.0.1:1/15"))

    # Assert: the database from the path, and a short wait for Redis.
    try:
        connection_kwargs = redis_client.connection_pool.connection_kwargs
        assert connection_kwargs.get("db") == 15
        assert connection_kwargs.get("socket_timeout") == REDIS_TIMEOUT_SECONDS
        assert connection_kwargs.get("socket_connect_timeout") == REDIS_TIMEOUT_SECONDS
    finally:
        await redis_client.aclose()


async def test_create_redis_client_sends_command_once_when_connection_breaks() -> None:
    allure.dynamic.story("SECURITY §7")

    # Act
    redis_client = create_redis_client(SecretStr("redis://127.0.0.1:1/15"))

    # Assert: a one-time token is taken with one command. A silent second try
    # after a broken connection would find nothing and say "unknown token".
    try:
        # redis-py gives this method no types.
        connection = redis_client.connection_pool.make_connection()  # type: ignore[no-untyped-call]
        assert connection.retry.get_retries() == 0
    finally:
        await redis_client.aclose()
