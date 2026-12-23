"""Create the Redis client of the app.

The rate limiter and the one-time download tokens share one client, so the
client has its own module.
"""

from typing import Final

from pydantic import SecretStr
from redis.asyncio import Redis

# Time to connect to Redis and to wait for an answer. A Redis that does not
# answer must not hold a request for a long time (MEMORY D-180).
REDIS_TIMEOUT_SECONDS: Final = 1.0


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
