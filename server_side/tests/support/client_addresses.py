"""Helpers for API tests that count requests per IP address (SECURITY §11).

The test app counts the direct connection (`TRUSTED_PROXY_COUNT` 0), so each
client here is one IP address. All addresses are invented.
"""

import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
from fastapi import FastAPI


@asynccontextmanager
async def open_client_from_address(
    application: FastAPI, client_address: str
) -> AsyncIterator[httpx.AsyncClient]:
    """Open an HTTP client whose requests come from one IP address.

    Args:
        application: The app of the test.
        client_address: The IP address of the client, for example from
            RFC 5737.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application, client=(client_address, 50000)),
        base_url="http://test",
    ) as client:
        yield client


def build_expected_retry_after(window_seconds: int, now: datetime) -> str:
    """Return the `Retry-After` value of a fixed window at `now`.

    Args:
        window_seconds: The window of the limit, in seconds.
        now: The time of the request.

    Returns:
        The seconds until the window ends, rounded up, as text.
    """
    timestamp = now.timestamp()
    window_end = (int(timestamp // window_seconds) + 1) * window_seconds
    return str(math.ceil(window_end - timestamp))
