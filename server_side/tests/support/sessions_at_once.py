"""Run work in two real database sessions at the same moment.

Shared by the tests of the monthly limits and of the reply tables.
"""

import asyncio
from collections.abc import Awaitable
from contextlib import suppress

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from tests.support.knowledge_requests import wait_until_a_statement_waits

# No deadlock and no endless wait can stop the whole run.
MAXIMUM_WAIT_SECONDS = 20


async def run_second_while_first_is_open[ResultType](
    engine: AsyncEngine,
    first_session: AsyncSession,
    second: Awaitable[ResultType],
    *,
    first_commits: bool,
) -> tuple[ResultType, bool]:
    """Start the second work while the transaction of the first is open.

    The function waits until the second work is blocked or has ended. Only then
    it ends the first transaction.

    Args:
        engine: The engine for the connection that watches the locks.
        first_session: A session that has already done its work, but has not
            committed it.
        second: The work of the second session.
        first_commits: Whether the first transaction is committed. Otherwise it
            is rolled back.

    Returns:
        The result of the second work, and whether it had to wait.
    """
    second_task = asyncio.ensure_future(second)
    waiting_task = asyncio.create_task(wait_until_a_statement_waits(engine))
    await asyncio.wait({second_task, waiting_task}, return_when=asyncio.FIRST_COMPLETED)
    has_waited = not second_task.done()
    waiting_task.cancel()
    with suppress(asyncio.CancelledError):
        await waiting_task

    if first_commits:
        await first_session.commit()
    else:
        await first_session.rollback()
    return await second_task, has_waited
