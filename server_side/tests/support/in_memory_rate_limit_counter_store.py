"""A counter store in memory for tests of the rate limiter."""

from redis.asyncio import Redis

from app.core.rate_limit import RateLimitStoreUnavailableError


class InMemoryRateLimitCounterStore:
    """Counters in a dictionary. It never deletes them, so no test needs to wait.

    A test can also set `is_unavailable` to make the store act like a Redis
    that cannot be reached.

    Attributes:
        counters: The value of every counter by key.
        calls: Every call as `(key, expiry_seconds)`, in order.
        is_unavailable: When `True`, every call raises
            `RateLimitStoreUnavailableError`.
    """

    def __init__(self) -> None:
        self.counters: dict[str, int] = {}
        self.calls: list[tuple[str, int]] = []
        self.is_unavailable = False

    async def increment_counter(self, key: str, expiry_seconds: int) -> int:
        """Add 1 to a counter and return its new value.

        Args:
            key: The key of the counter.
            expiry_seconds: The expiry for a new counter. Only written down.

        Returns:
            The value of the counter after adding 1.

        Raises:
            RateLimitStoreUnavailableError: `is_unavailable` is `True`.
        """
        if self.is_unavailable:
            raise RateLimitStoreUnavailableError("The test store is unavailable.")
        self.calls.append((key, expiry_seconds))
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]


class InMemoryRateLimitCounterStoreForApp(InMemoryRateLimitCounterStore):
    """The in-memory store, with the constructor of `RedisRateLimitCounterStore`.

    `tests/conftest.py` puts it in place of the Redis store in `app.main`, so
    `create_app` can build it with the Redis client as its only argument.

    Args:
        redis_client: The Redis client of the app. It is not used.
    """

    def __init__(self, redis_client: Redis) -> None:
        super().__init__()
