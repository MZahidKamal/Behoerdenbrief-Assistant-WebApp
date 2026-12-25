"""Limit how many letter uploads use the memory of the server at the same time.

The files of an upload, up to 30 MB, lie in memory until they are stored, and
the encryption needs more. Without a limit, many uploads at once could fill the
memory and stop the server (SECURITY §8).

So every upload needs a place before the server reads its first byte. When all
places are taken, it waits a short time. The places are counted in this process
only: two server processes have twice as many (MEMORY K-113).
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

# Constants and no settings: they belong to the memory of the server. MEMORY
# K-113 has the measured numbers, and K-98 decides about the hosting. Change
# them only together with that memory.
MAXIMUM_UPLOADS_AT_ONCE: Final = 4
MAXIMUM_UPLOADS_AT_ONCE_PER_USER: Final = 1

# How long an upload waits for a free place.
UPLOAD_PLACE_WAIT_SECONDS: Final = 10.0

# When the client should try again. Most uploads end within this time.
UPLOAD_RETRY_AFTER_SECONDS: Final = 10

_RETRY_AFTER_HEADER: Final = MappingProxyType(
    {"Retry-After": str(UPLOAD_RETRY_AFTER_SECONDS)}
)


class UploadAlreadyRunningError(AppException):
    """Another upload of this user is still running or waits for a place."""

    code = CommonErrorCode.RATE_LIMITED
    status = 429
    title = "Another upload is still running"
    headers = _RETRY_AFTER_HEADER


class NoFreeUploadPlaceError(AppException):
    """All places stayed taken while this upload waited."""

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"
    headers = _RETRY_AFTER_HEADER


class UploadPlaces:
    """The places for uploads in this server process. The app has one object.

    Args:
        wait_seconds: How long an upload waits for a free place. Only tests
            use another value.
    """

    def __init__(self, *, wait_seconds: float = UPLOAD_PLACE_WAIT_SECONDS) -> None:
        self._wait_seconds = wait_seconds
        # It gives the places in the order in which the uploads came.
        self._free_places = asyncio.Semaphore(MAXIMUM_UPLOADS_AT_ONCE)
        self._upload_count_by_user: Counter[UUID] = Counter()

    @asynccontextmanager
    async def hold_place(self, user_id: UUID) -> AsyncIterator[None]:
        """Take a place, and give it back when the `async with` block ends.

        The block can end in every way: done, an error, a time limit or a
        cancelled request. The caller must hold no database connection,
        because this can wait.

        Args:
            user_id: The user who uploads.

        Yields:
            Nothing. The upload has a place until the block ends.

        Raises:
            UploadAlreadyRunningError: The user has another upload. This error
                comes at once.
            NoFreeUploadPlaceError: No place became free in time.
        """
        if self._upload_count_by_user[user_id] >= MAXIMUM_UPLOADS_AT_ONCE_PER_USER:
            raise UploadAlreadyRunningError

        # A waiting upload counts too. Otherwise one user could fill the queue.
        self._upload_count_by_user[user_id] += 1
        try:
            await self._wait_for_free_place()
            try:
                yield
            finally:
                self._free_places.release()
        finally:
            self._upload_count_by_user[user_id] -= 1
            # A user without an upload leaves no entry, so nothing grows.
            if self._upload_count_by_user[user_id] == 0:
                del self._upload_count_by_user[user_id]

    async def _wait_for_free_place(self) -> None:
        try:
            async with asyncio.timeout(self._wait_seconds):
                await self._free_places.acquire()
        except TimeoutError as error:
            # Without the user: the line says only that the server is full.
            logger.warning("An upload was refused: all upload places are taken.")
            raise NoFreeUploadPlaceError from error
