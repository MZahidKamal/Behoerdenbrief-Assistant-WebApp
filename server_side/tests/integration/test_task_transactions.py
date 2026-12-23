"""Integration tests: one transaction per task in `run_async`, on the TestDB.

These tests are synchronous, like the Celery tasks that call `run_async`.
"""

import asyncio
import threading

import allure
import pytest
from celery.exceptions import SoftTimeLimitExceeded
from pydantic import SecretStr
from sqlalchemy import Integer, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import run_after_commit
from app.worker.task_base import (
    TaskTimeLimitExceededError,
    run_async,
    stop_worker_runtime,
)
from tests.factories.authorities import build_authority
from tests.support.worker_runtime import (
    GENEROUS_TIMEOUT_SECONDS,
    interrupt_first_wait,
    is_database_process_running,
    read_authority_names,
)

pytestmark = [allure.feature("server")]

# The rule these tests check: one transaction per task.
TASK_TRANSACTION_STORY = "RULES §4.2"

EXAMPLE_AUTHORITY_NAME = "Invented Authority of a Task"

# Long enough to save a row on the TestDB, short enough for a quick test.
REACHED_TIMEOUT_SECONDS = 0.5

# A query that is still running when the work is cancelled.
SLOW_QUERY = select(func.pg_sleep(GENEROUS_TIMEOUT_SECONDS))


async def _add_example_authority(session: AsyncSession) -> None:
    session.add(build_authority(display_name=EXAMPLE_AUTHORITY_NAME))
    await session.flush()


def _record_callback(session: AsyncSession, called_names: list[str]) -> None:
    async def record_call() -> None:
        called_names.append("called")

    run_after_commit(session, record_call)


def test_run_async_commits_when_service_function_succeeds(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Act
    run_async(_add_example_authority, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert: another connection sees only committed rows.
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == [EXAMPLE_AUTHORITY_NAME]


def test_run_async_runs_callback_after_commit(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange: the callback looks from another connection, like a worker that
    # gets the next task.
    names_seen_by_callback: list[str] = []

    async def read_names() -> None:
        names_seen_by_callback.extend(
            await read_authority_names(worker_runtime_on_test_database)
        )

    async def add_authority_with_callback(session: AsyncSession) -> None:
        run_after_commit(session, read_names)
        await _add_example_authority(session)

    # Act
    run_async(add_authority_with_callback, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert
    assert names_seen_by_callback == [EXAMPLE_AUTHORITY_NAME]


def test_run_async_rolls_back_when_service_function_fails(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange
    called_names: list[str] = []

    async def add_authority_and_fail(session: AsyncSession) -> None:
        _record_callback(session, called_names)
        await _add_example_authority(session)
        raise LookupError("invented error")

    # Act
    with pytest.raises(LookupError, match="invented error"):
        run_async(add_authority_and_fail, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == []
    assert called_names == []


def test_run_async_rolls_back_when_commit_fails(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange: the same name twice. Without a flush, only the commit sends the
    # rows, so the unique index refuses them there.
    called_names: list[str] = []

    async def add_same_authority_twice(session: AsyncSession) -> None:
        _record_callback(session, called_names)
        session.add(build_authority(display_name=EXAMPLE_AUTHORITY_NAME))
        session.add(build_authority(display_name=EXAMPLE_AUTHORITY_NAME))

    # Act
    with pytest.raises(IntegrityError):
        run_async(add_same_authority_twice, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == []
    assert called_names == []


def test_run_async_rolls_back_when_time_limit_is_reached(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange
    called_names: list[str] = []

    async def add_authority_too_slowly(session: AsyncSession) -> None:
        _record_callback(session, called_names)
        await _add_example_authority(session)
        await session.execute(SLOW_QUERY)

    # Act
    with pytest.raises(TaskTimeLimitExceededError):
        run_async(add_authority_too_slowly, timeout_seconds=REACHED_TIMEOUT_SECONDS)

    # Assert
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == []
    assert called_names == []


def test_run_async_rolls_back_when_wait_is_interrupted(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange
    called_names: list[str] = []
    work_has_started = threading.Event()

    async def add_authority_and_wait(session: AsyncSession) -> None:
        _record_callback(session, called_names)
        await _add_example_authority(session)
        work_has_started.set()
        await session.execute(SLOW_QUERY)

    interrupt_first_wait(monkeypatch, work_has_started)

    # Act
    with pytest.raises(SoftTimeLimitExceeded):
        run_async(add_authority_and_wait, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == []
    assert called_names == []


def test_run_async_saves_again_after_time_limit_was_reached(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange: the cancelled query leaves a broken connection behind.
    async def run_slow_query(session: AsyncSession) -> None:
        await session.execute(SLOW_QUERY)

    with pytest.raises(TaskTimeLimitExceededError):
        run_async(run_slow_query, timeout_seconds=REACHED_TIMEOUT_SECONDS)

    # Act
    run_async(_add_example_authority, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == [EXAMPLE_AUTHORITY_NAME]


def test_run_async_keeps_saved_rows_when_callback_reaches_time_limit(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange: the limit also counts the callbacks, which run after the commit.
    async def wait_forever() -> None:
        await asyncio.Event().wait()

    async def add_authority_with_slow_callback(session: AsyncSession) -> None:
        run_after_commit(session, wait_forever)
        await _add_example_authority(session)

    # Act
    with pytest.raises(TaskTimeLimitExceededError):
        run_async(
            add_authority_with_slow_callback, timeout_seconds=REACHED_TIMEOUT_SECONDS
        )

    # Assert: a commit is never undone, so a task must be safe to run twice.
    saved_names = asyncio.run(read_authority_names(worker_runtime_on_test_database))
    assert saved_names == [EXAMPLE_AUTHORITY_NAME]


def test_stop_worker_runtime_closes_database_connection(
    worker_runtime_on_test_database: SecretStr,
) -> None:
    allure.dynamic.story(TASK_TRANSACTION_STORY)

    # Arrange: the pool keeps this connection open for the next task.
    async def read_database_process_id(session: AsyncSession) -> int:
        result = await session.execute(select(func.pg_backend_pid(type_=Integer)))
        return result.scalar_one()

    database_process_id = run_async(
        read_database_process_id, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
    )
    assert is_database_process_running(
        worker_runtime_on_test_database, database_process_id
    )

    # Act
    stop_worker_runtime()

    # Assert: Postgres ends its process a moment after the connection closes.
    # It sends no event for that, so we ask again, for a limited number of times.
    assert not all(
        is_database_process_running(
            worker_runtime_on_test_database, database_process_id
        )
        for _ in range(50)
    )
