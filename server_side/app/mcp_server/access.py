"""Check the MCP access token of an HTTP request and its limits (SECURITY §10a.2).

Both run before the SDK sees the request. No log line and no error holds the
token, its first characters or the reason why it was refused.
"""

import logging
from datetime import timedelta
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.requests import Request

from app.core.database import open_own_transaction
from app.core.date_and_time import Clock
from app.core.dependencies import (
    get_client_identifier,
    get_clock,
    get_database_session_factory,
    get_rate_limit_groups,
    get_rate_limiter,
)
from app.features.mcp_access.exceptions import McpAccessTokenRefusedError
from app.features.mcp_access.service import (
    check_access_token,
    record_access_token_use,
)
from app.mcp_server.exceptions import InvalidMcpAccessTokenError

logger = logging.getLogger(__name__)

# The last use is only information for the admin, so no call waits long for it.
LAST_USE_LOCK_TIMEOUT: Final = timedelta(seconds=1)

_BEARER_SCHEME: Final = "bearer"


async def check_request_access(request: Request) -> UUID:
    """Find the access token that pays for this request.

    Only a failed check counts for the limit of the IP address, and this counter
    is not the one of the registration. So one client with a wrong token never
    locks out the others behind the same address.

    Args:
        request: The current request.

    Returns:
        The id of the access token.

    Raises:
        InvalidMcpAccessTokenError: The token is missing, wrong, revoked or
            expired, or there is more than one.
        RateLimitExceededError: Too many failed checks from this address.
        RateLimitServiceUnavailableError: The check has failed, and Redis is
            down.
    """
    session_factory = get_database_session_factory(request)
    clock = get_clock(request)
    try:
        # The session is closed here, long before a tool runs.
        async with session_factory() as session:
            access_token_id = await check_access_token(
                session, _read_bearer_token(request), clock=clock
            )
    except McpAccessTokenRefusedError:
        await get_rate_limiter(request).check_rate_limit(
            get_rate_limit_groups(request).mcp_failed_check,
            get_client_identifier(request),
        )
        raise InvalidMcpAccessTokenError from None

    await _save_last_use(session_factory, access_token_id, clock)
    return access_token_id


async def check_access_token_limits(request: Request, access_token_id: UUID) -> None:
    """Count the request for the two limits of its access token.

    Args:
        request: The current request.
        access_token_id: The checked access token.

    Raises:
        RateLimitExceededError: Too many requests in this minute or on this day.
        RateLimitServiceUnavailableError: Redis is down.
    """
    rate_limiter = get_rate_limiter(request)
    rate_limit_groups = get_rate_limit_groups(request)
    # The minute first: a request that it refuses does not count for the day.
    await rate_limiter.check_rate_limit(
        rate_limit_groups.mcp_per_minute, str(access_token_id)
    )
    await rate_limiter.check_rate_limit(
        rate_limit_groups.mcp_per_day, str(access_token_id)
    )


def _read_bearer_token(request: Request) -> str:
    # An empty text has the wrong form, so it is refused like a wrong token.
    authorization_headers = request.headers.getlist("authorization")
    if len(authorization_headers) != 1:
        return ""
    scheme, _, credentials = authorization_headers[0].partition(" ")
    if scheme.lower() != _BEARER_SCHEME:
        return ""
    return credentials.strip(" ")


async def _save_last_use(
    session_factory: async_sessionmaker[AsyncSession],
    access_token_id: UUID,
    clock: Clock,
) -> None:
    try:
        async with open_own_transaction(
            session_factory, lock_timeout=LAST_USE_LOCK_TIMEOUT
        ) as session:
            await record_access_token_use(session, access_token_id, clock=clock)
    except Exception as error:
        # The token is valid, so the request goes on.
        logger.warning(
            "The last use of an MCP access token could not be saved",
            extra={
                "mcp_access_token_id": access_token_id,
                "error_type": type(error).__name__,
            },
        )
