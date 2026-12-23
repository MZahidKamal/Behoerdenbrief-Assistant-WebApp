"""Help the tests of `run_async` with an interrupted wait and with the TestDB.

Task tests are synchronous, so the helpers for the TestDB are synchronous too.
Each one opens its own connection, apart from the engine of the worker.
"""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, wait

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from pydantic import SecretStr
from sqlalchemy import func, literal_column, select, table
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.authorities.models import Authority
from app.worker import task_base
from tests.support.database_cleanup import empty_application_tables

# Long enough for every test that must not reach its limit.
GENEROUS_TIMEOUT_SECONDS = 30.0


def interrupt_first_wait(
    monkeypatch: pytest.MonkeyPatch, work_has_started: threading.Event
) -> None:
    """Make the first wait of `run_async` end like Celery's soft time limit.

    Celery raises SoftTimeLimitExceeded in the waiting thread from a Unix
    signal, which Windows does not have. So the first wait raises it here, as
    soon as the work runs. Every later wait is the real one.

    Args:
        monkeypatch: Replaces the wait for this test only.
        work_has_started: The work sets it when it can be interrupted.
    """
    waits: list[str] = []

    def interrupted_wait(
        futures: list[Future[object]], timeout: float | None = None
    ) -> object:
        waits.append("wait")
        if len(waits) == 1:
            assert work_has_started.wait(GENEROUS_TIMEOUT_SECONDS)
            raise SoftTimeLimitExceeded()
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(task_base, "wait_for_futures", interrupted_wait)


async def use_own_connection[ResultType](
    database_url: SecretStr,
    database_function: Callable[[AsyncConnection], Awaitable[ResultType]],
) -> ResultType:
    """Run a function on a new connection, commit, and close the connection.

    Args:
        database_url: The checked TestDB URL.
        database_function: Gets the connection. An error rolls back.

    Returns:
        The result of the function.
    """
    engine = create_database_engine(database_url)
    try:
        async with engine.begin() as connection:
            return await database_function(connection)
    finally:
        await engine.dispose()


async def use_own_session[ResultType](
    test_database_url: SecretStr,
    session_function: Callable[[AsyncSession], Awaitable[ResultType]],
) -> ResultType:
    """Run a function in a new session, like in a second worker process.

    Args:
        test_database_url: The checked TestDB URL.
        session_function: Gets the session. Its transaction is committed at the
            end, and an error rolls it back.

    Returns:
        The result of the function.
    """
    engine = create_database_engine(test_database_url)
    try:
        async with create_session_factory(engine)() as session, session.begin():
            return await session_function(session)
    finally:
        await engine.dispose()


def empty_test_database(test_database_url: SecretStr) -> None:
    """Delete all rows of the TestDB from a synchronous test or fixture.

    Args:
        test_database_url: The checked TestDB URL.
    """
    asyncio.run(use_own_connection(test_database_url, empty_application_tables))


async def read_authority_names(test_database_url: SecretStr) -> list[str]:
    """Read the names of all committed authorities from another connection.

    Args:
        test_database_url: The checked TestDB URL.

    Returns:
        The names, sorted.
    """

    async def read_names(connection: AsyncConnection) -> list[str]:
        result = await connection.execute(
            select(Authority.display_name).order_by(Authority.display_name)
        )
        return list(result.scalars())

    return await use_own_connection(test_database_url, read_names)


def is_database_process_running(
    test_database_url: SecretStr, database_process_id: int
) -> bool:
    """Tell whether Postgres still has the server process of a connection.

    Args:
        test_database_url: The checked TestDB URL.
        database_process_id: The value of `pg_backend_pid()` on the connection.

    Returns:
        True while the connection is open.
    """

    async def count_processes(connection: AsyncConnection) -> int:
        result = await connection.execute(
            select(func.count())
            .select_from(table("pg_stat_activity"))
            .where(literal_column("pid") == database_process_id)
        )
        return result.scalar_one()

    return asyncio.run(use_own_connection(test_database_url, count_processes)) > 0
