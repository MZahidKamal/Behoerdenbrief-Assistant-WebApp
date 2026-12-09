"""Limit how many requests a user or an IP address can send, with Redis.

A limit says: at most `limit` requests in `window_seconds` for one identifier,
for example one user id. The limiter counts the requests in Redis, with one
counter for each limit, identifier and window (SECURITY §11).

How a window works (a "fixed window"): time is cut into equal parts, for
example 60 seconds each. Every request adds 1 to the counter of the current
part. When the counter is larger than the limit, the request is refused until
the part ends. Then a new counter starts. This costs one Redis command per
request. Its weak point: at the border of two parts, a client can send up to
twice the limit in a short moment (MEMORY D-180).

The window is found with the injected clock, never with the clock of Redis. So
a test can move the clock and never needs to wait (RULES §10.2). Redis only
deletes old counters, with an expiry.
"""

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Protocol

from pydantic import SecretStr
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.date_and_time import Clock
from app.core.exceptions import AppException, CommonErrorCode

logger = logging.getLogger(__name__)

# Time to connect to Redis and to wait for an answer. A Redis that does not
# answer must not hold a request for a long time (MEMORY D-180).
REDIS_TIMEOUT_SECONDS: Final = 1.0

# Every counter key starts with this, so the counters are easy to find in Redis.
COUNTER_KEY_PREFIX: Final = "rate_limit"


@dataclass(frozen=True)
class RateLimit:
    """One rate limit: how many requests are allowed in one time window.

    Attributes:
        name: The name of the limit, for example `general`. It is part of the
            Redis key, so it must not be empty and must not contain ":".
        limit: The largest number of requests allowed in one window. Larger
            than 0.
        window_seconds: The length of the window in whole seconds. Larger than
            0.
        allow_requests_when_store_unavailable: What happens when Redis cannot
            be reached. `True`: the request is allowed ("fail open"). `False`:
            the request is refused with `503 service_unavailable` ("fail
            closed"). There is no default, so every limit chooses on purpose.

    Raises:
        ValueError: The name is empty or has a ":", or the limit or the window
            is not larger than 0.
    """

    name: str
    limit: int
    window_seconds: int
    allow_requests_when_store_unavailable: bool

    def __post_init__(self) -> None:
        if self.name == "" or ":" in self.name:
            raise ValueError("The name must not be empty and must not contain ':'.")
        if self.limit <= 0:
            raise ValueError("The limit must be larger than 0.")
        if self.window_seconds <= 0:
            raise ValueError("The window must be larger than 0 seconds.")


class RateLimitStoreUnavailableError(Exception):
    """The counter store cannot be reached: Redis is down, too slow or refuses.

    The limiter catches this error. It never reaches a router, because no
    Redis error type may leak out of the store (RULES §7).
    """


class RateLimitExceededError(AppException):
    """A client sent more requests than the limit allows (API_DESIGN §1.9).

    Args:
        retry_after_seconds: How many seconds until the window ends and the
            client may try again.

    Attributes:
        retry_after_seconds: The same value, sent as the `Retry-After` header.
    """

    code = CommonErrorCode.RATE_LIMITED
    status = 429
    title = "Too many requests"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__()
        self.retry_after_seconds = retry_after_seconds

    def get_response_headers(self) -> Mapping[str, str]:
        """Return the `Retry-After` header with the seconds until the window ends.

        Returns:
            For example `{"Retry-After": "40"}`.
        """
        return {"Retry-After": str(self.retry_after_seconds)}


class RateLimitServiceUnavailableError(AppException):
    """The counter store is down and the limit says: refuse the request.

    This is the "fail closed" answer, used for limits that protect against
    guessing (for example the authentication limit).
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"


class RateLimitCounterStore(Protocol):
    """Where the request counters live. The real one is Redis; tests use a fake."""

    async def increment_counter(self, key: str, expiry_seconds: int) -> int:
        """Add 1 to a counter and return its new value.

        A new counter gets an expiry of `expiry_seconds`. The expiry of an
        existing counter stays as it is.

        Args:
            key: The key of the counter.
            expiry_seconds: How long a new counter lives.

        Returns:
            The value of the counter after adding 1.

        Raises:
            RateLimitStoreUnavailableError: The store cannot be reached.
        """
        ...


class RedisRateLimitCounterStore:
    """Counters in Redis (SECURITY §11).

    One `INCR` and one `EXPIRE ... NX` run together in one transaction, so a
    counter can never stay without an expiry. `NX` sets the expiry only when
    the counter has none, so later requests do not make the counter live
    longer.

    Args:
        redis_client: The Redis client. The app creates one for all requests.
    """

    def __init__(self, redis_client: Redis) -> None:
        self._redis_client = redis_client

    async def increment_counter(self, key: str, expiry_seconds: int) -> int:
        """Add 1 to a counter in Redis and return its new value.

        Args:
            key: The key of the counter.
            expiry_seconds: How long a new counter lives.

        Returns:
            The value of the counter after adding 1.

        Raises:
            RateLimitStoreUnavailableError: Redis cannot be reached, answers
                too slowly or refuses the command.
        """
        try:
            async with self._redis_client.pipeline(transaction=True) as pipeline:
                pipeline.incr(key)
                pipeline.expire(key, expiry_seconds, nx=True)
                results = await pipeline.execute()
        except RedisError as error:
            # The message has no key, because a key holds an identifier.
            raise RateLimitStoreUnavailableError(
                "The rate limit counter store is not available."
            ) from error
        return int(results[0])


class RateLimiter:
    """Counts requests and refuses the ones over the limit.

    Args:
        counter_store: Where the counters live.
        clock: The clock that finds the window of a request.
    """

    def __init__(self, counter_store: RateLimitCounterStore, clock: Clock) -> None:
        self._counter_store = counter_store
        self._clock = clock

    async def check_rate_limit(self, rate_limit: RateLimit, identifier: str) -> None:
        """Count one request and refuse it when the limit is passed.

        Args:
            rate_limit: The limit that applies to this request.
            identifier: Who is counted, for example a user id. The caller
                decides what it is; the limiter only uses it in the key.

        Raises:
            RateLimitExceededError: The counter of this window is larger than
                the limit. `Retry-After` is the time until the window ends.
            RateLimitServiceUnavailableError: The store cannot be reached and
                the limit does not allow requests then.
        """
        # The window is a whole number of windows since 1970, so every
        # request of the same window uses the same counter.
        timestamp = self._clock.now().timestamp()
        window_number = int(timestamp // rate_limit.window_seconds)
        counter_key = _build_counter_key(rate_limit.name, window_number, identifier)

        try:
            request_count = await self._counter_store.increment_counter(
                counter_key, rate_limit.window_seconds
            )
        except RateLimitStoreUnavailableError as error:
            # Read the flag once; the log line and the decision use the same value.
            requests_allowed = rate_limit.allow_requests_when_store_unavailable

            # One WARNING line, without the identifier (RULES §8).
            logger.warning(
                "The rate limit counter store is unavailable.",
                extra={
                    "rate_limit_name": rate_limit.name,
                    "requests_allowed": requests_allowed,
                },
            )
            if requests_allowed:
                return
            raise RateLimitServiceUnavailableError from error

        if request_count > rate_limit.limit:
            # Round up, so the client never comes back one moment too early.
            window_end_timestamp = (window_number + 1) * rate_limit.window_seconds
            retry_after_seconds = math.ceil(window_end_timestamp - timestamp)
            raise RateLimitExceededError(retry_after_seconds)


def _build_counter_key(name: str, window_number: int, identifier: str) -> str:
    """Build the Redis key of one counter.

    The identifier comes last. It can hold ":" (an IPv6 address does), and the
    name never does, so two different keys can never look the same.

    Args:
        name: The name of the limit.
        window_number: The number of the window of the request.
        identifier: Who is counted.

    Returns:
        For example `rate_limit:general:29000000:user-id`.
    """
    return f"{COUNTER_KEY_PREFIX}:{name}:{window_number}:{identifier}"


def create_redis_client(redis_url: SecretStr) -> Redis:
    """Create the Redis client of the app.

    Creating it does not connect, so the app also starts (and tests run) when
    Redis is not reachable. Connecting and waiting for an answer take at most
    `REDIS_TIMEOUT_SECONDS` each.

    Args:
        redis_url: The Redis address from the settings.

    Returns:
        The client. The app closes it with `aclose()` when it stops.
    """
    return Redis.from_url(
        redis_url.get_secret_value(),
        socket_connect_timeout=REDIS_TIMEOUT_SECONDS,
        socket_timeout=REDIS_TIMEOUT_SECONDS,
    )
