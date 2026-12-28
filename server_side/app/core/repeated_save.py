"""Save a paid result in a transaction of its own, and try only the save again.

A model can work for minutes. Then a short problem of the database must not throw
its answer away, and nobody may pay for the same answer twice (MEMORY D-346).

The caller gives one function that locks its rows, checks that they are still the
ones it has worked for, and changes them. It must check the status too: a commit
can work while its confirmation gets lost. The next try then finds finished work
and must stop.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Final

import asyncpg  # type: ignore[import-untyped]  # the package has no types
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import is_lost_database_connection, open_own_transaction

# The pause before each further try. So there are four tries.
SAVE_PAUSES_SECONDS: Final = (1.0, 3.0, 8.0)
# How long one statement waits for a lock, for example of a request.
SAVE_LOCK_TIMEOUT: Final = timedelta(seconds=2)
# One try with its connection and its commit. A dead connection can hang without
# any error, so the lock timeout alone is not enough. Three locks fit into it.
SAVE_TRY_SECONDS: Final = 7.0
# After the limit of a try, SQLAlchemy closes the hanging connection. For asyncpg
# it waits so long at most.
CONNECTION_CLOSE_SECONDS: Final = 2.0
# The longest time of a whole save, when every try hangs. A task needs at least
# this much time after its paid work.
MAX_SAVE_SECONDS: Final = (SAVE_TRY_SECONDS + CONNECTION_CLOSE_SECONDS) * (
    len(SAVE_PAUSES_SECONDS) + 1
) + sum(SAVE_PAUSES_SECONDS)

# The first two signs of a Postgres error: connection lost (08), too many
# connections or no memory (53), the server stops or starts (57P).
TEMPORARY_SQLSTATE_PREFIXES: Final = ("08", "53", "57P")
# Two transactions were in each other's way, or a lock was not free in time.
TEMPORARY_SQLSTATES: Final = frozenset({"40001", "40P01", "55P03"})

logger = logging.getLogger(__name__)


class SaveFailedError(Exception):
    """Every try to save had a temporary problem.

    It is no `TemporaryError`: a task that runs again would pay for the same
    work a second time.
    """


async def save_in_own_transaction[ResultType](
    session_factory: async_sessionmaker[AsyncSession],
    save: Callable[[AsyncSession], Awaitable[ResultType]],
) -> ResultType:
    """Save with a few tries, each in a new transaction.

    The transaction of the caller must hold no lock on the rows of `save`: the
    two would wait for each other.

    Args:
        session_factory: Gives a new session for each try.
        save: Locks, checks and changes the rows. It does not commit. It can run
            several times, so it changes nothing outside its session that a
            second run could not repeat.

    Returns:
        What `save` returned in the try that was committed.

    Raises:
        SaveFailedError: No try worked.
        Exception: Any error of `save` that is not temporary, at once.
    """
    for pause_seconds in (*SAVE_PAUSES_SECONDS, None):
        try:
            async with (
                asyncio.timeout(SAVE_TRY_SECONDS),
                open_own_transaction(
                    session_factory, lock_timeout=SAVE_LOCK_TIMEOUT
                ) as session,
            ):
                result = await save(session)
        except Exception as error:
            if not _is_temporary_save_problem(error):
                raise
            # Only the type: the text of an error can hold data (SECURITY §15).
            logger.warning(
                "A result could not be saved in this try",
                extra={
                    "error_type": type(error).__name__,
                    "is_last_try": pause_seconds is None,
                },
            )
        else:
            return result
        if pause_seconds is not None:
            await asyncio.sleep(pause_seconds)
    # Raised here and not in the `except`, so no first error is behind it.
    raise SaveFailedError("The result could not be saved.")


def _is_temporary_save_problem(error: Exception) -> bool:
    # A closed port and our own time limit are both an `OSError`.
    if isinstance(error, (OSError, PoolTimeoutError)):
        return True
    if is_lost_database_connection(error):
        return True
    # While a connection opens, the error of the driver comes without a cover.
    driver_error = error.orig if isinstance(error, DBAPIError) else error
    if not isinstance(error, (DBAPIError, asyncpg.PostgresError)):
        return False
    sqlstate = getattr(driver_error, "sqlstate", None) or ""
    return sqlstate in TEMPORARY_SQLSTATES or sqlstate.startswith(
        TEMPORARY_SQLSTATE_PREFIXES
    )
