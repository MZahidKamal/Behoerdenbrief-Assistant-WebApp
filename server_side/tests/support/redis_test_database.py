"""Empty the Redis test database, but never a database the app could use."""

from redis.asyncio import Redis

from app.core.config import ALLOWED_TEST_REDIS_DATABASE_NUMBERS


async def empty_test_redis_database(redis_client: Redis) -> None:
    """Delete all keys of the database that the client uses.

    This is the second guard against deleting your development data. The
    first one is the check of `TEST_REDIS_URL` in `app/core/config.py`. Here the
    number comes from the client itself, so even a wrong URL cannot get past.
    `FLUSHDB` runs only for the databases 1 to 15, never for database 0.

    Args:
        redis_client: A client that was made from `TEST_REDIS_URL`.

    Raises:
        RuntimeError: The client does not use a database from 1 to 15. Nothing
            was deleted.
    """
    # A URL without a path leaves out the key, so `None` is refused as well.
    database_number = redis_client.connection_pool.connection_kwargs.get("db")
    if database_number not in ALLOWED_TEST_REDIS_DATABASE_NUMBERS:
        raise RuntimeError(
            f"Refusing to empty Redis database {database_number!r}. "
            "The tests may only empty a database from 1 to 15."
        )
    await redis_client.flushdb()
