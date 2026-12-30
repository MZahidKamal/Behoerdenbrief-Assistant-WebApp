"""Limit how many MCP requests run at the same time (SECURITY §11).

The MCP server and the rest of the app share one pool of 15 database
connections. Without a limit, one partner could take all of them, and every
page of the app would have to wait.

It works like `core/upload_places.py`: a request needs a place, and it waits a
short time when all are taken. The places are counted in this process only.
"""

import asyncio
import logging
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import MappingProxyType
from typing import Final
from uuid import UUID

from app.core.exceptions import AppException, CommonErrorCode

logger = logging.getLogger(__name__)

# Constants and no settings: they belong to the pool of the server. A call uses
# at most one connection at a time, so 7 of the 15 are always left.
MAXIMUM_MCP_CALLS_AT_ONCE: Final = 8
MAXIMUM_MCP_CALLS_AT_ONCE_PER_TOKEN: Final = 4

# How long a request waits for a free place.
MCP_CALL_PLACE_WAIT_SECONDS: Final = 10.0

# When the client should try again.
MCP_CALL_RETRY_AFTER_SECONDS: Final = 10

_RETRY_AFTER_HEADER: Final = MappingProxyType(
    {"Retry-After": str(MCP_CALL_RETRY_AFTER_SECONDS)}
)


class TooManyMcpCallsAtOnceError(AppException):
    """This access token has already as many running requests as allowed."""

    code = CommonErrorCode.RATE_LIMITED
    status = 429
    title = "Too many MCP requests at the same time"
    headers = _RETRY_AFTER_HEADER


class NoFreeMcpCallPlaceError(AppException):
    """All places stayed taken while this request waited."""

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"
    headers = _RETRY_AFTER_HEADER


class McpCallPlaces:
    """The places for MCP requests in this server process. The app has one object.

    Args:
        wait_seconds: How long a request waits for a free place. Only tests
            use another value.
    """

    def __init__(self, *, wait_seconds: float = MCP_CALL_PLACE_WAIT_SECONDS) -> None:
        self._wait_seconds = wait_seconds
        # It gives the places in the order in which the requests came.
        self._free_places = asyncio.Semaphore(MAXIMUM_MCP_CALLS_AT_ONCE)
        self._call_count_by_token: Counter[UUID] = Counter()

    @asynccontextmanager
    async def hold_place(self, access_token_id: UUID) -> AsyncIterator[None]:
        """Take a place, and give it back when the `async with` block ends.

        The block can end in every way: done, an error, a time limit or a
        cancelled request. The caller must hold no database connection,
        because this can wait.

        Args:
            access_token_id: The access token of the request.

        Yields:
            Nothing. The request has a place until the block ends.

        Raises:
            TooManyMcpCallsAtOnceError: The token has too many running
                requests. This error comes at once.
            NoFreeMcpCallPlaceError: No place became free in time.
        """
        call_count = self._call_count_by_token[access_token_id]
        if call_count >= MAXIMUM_MCP_CALLS_AT_ONCE_PER_TOKEN:
            raise TooManyMcpCallsAtOnceError

        # A waiting request counts too. Otherwise one token could fill the queue.
        self._call_count_by_token[access_token_id] += 1
        try:
            await self._wait_for_free_place()
            try:
                yield
            finally:
                self._free_places.release()
        finally:
            self._call_count_by_token[access_token_id] -= 1
            # A token without a request leaves no entry, so nothing grows.
            if self._call_count_by_token[access_token_id] == 0:
                del self._call_count_by_token[access_token_id]

    async def _wait_for_free_place(self) -> None:
        try:
            async with asyncio.timeout(self._wait_seconds):
                await self._free_places.acquire()
        except TimeoutError as error:
            # Without the token: the line says only that the server is full.
            logger.warning("An MCP request was refused: all places are taken.")
            raise NoFreeMcpCallPlaceError from error
