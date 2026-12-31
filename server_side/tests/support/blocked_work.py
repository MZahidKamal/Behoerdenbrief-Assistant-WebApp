"""Wait until a request really waits for another transaction (MEMORY D-178)."""

import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine

from tests.support.knowledge_requests import wait_until_a_statement_waits


async def wait_until_blocked(engine: AsyncEngine, work: asyncio.Future[Any]) -> None:
    """Wait until some work waits for a lock of another transaction.

    Args:
        engine: The engine for the TestDB.
        work: The work that must wait. It fails the test when it ends before,
            because then it has missed the lock.
    """
    is_blocked = asyncio.create_task(wait_until_a_statement_waits(engine))
    await asyncio.wait({is_blocked, work}, return_when=asyncio.FIRST_COMPLETED)
    if work.done():
        is_blocked.cancel()
        await asyncio.wait({is_blocked})
    assert not work.done(), "The work did not wait for the other transaction."
    await is_blocked
