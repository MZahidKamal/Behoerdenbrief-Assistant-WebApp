"""Unit tests for the event loop thread and `run_async` in `app/worker/task_base.py`.

No test here needs a database: a session opens a connection only for a query.
The transaction rules are tested on the TestDB in
`tests/integration/test_task_transactions.py`.
"""

import asyncio
import logging
import threading
from collections.abc import Iterator
from concurrent.futures import Future, wait

import allure
import pytest
from celery.exceptions import SoftTimeLimitExceeded
from celery.signals import worker_process_init, worker_process_shutdown
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

# Importing the Celery app registers the signal handlers, as in a real worker.
import app.worker.celery_app  # noqa: F401
from app.worker import task_base
from app.worker.task_base import (
    EVENT_LOOP_THREAD_NAME,
    RunAsyncCalledFromEventLoopError,
    TaskTimeLimitExceededError,
    WorkerRuntimeNotStartedError,
    run_async,
    start_worker_runtime,
    stop_worker_runtime,
)

pytestmark = [allure.feature("server")]

# The rule these tests check: one event loop thread per worker process.
WORKER_RUNTIME_STORY = "ARCHITECTURE §1"

# Nothing listens on port 1, so these tests can never reach a real database.
UNREACHABLE_DATABASE_URL = SecretStr(
    "postgresql://test_user:test_password@127.0.0.1:1/no_database"
)

# Long enough for every test that must not reach its limit.
GENEROUS_TIMEOUT_SECONDS = 30.0

# The limit of the tests that must reach it.
SHORT_TIMEOUT_SECONDS = 0.05


@pytest.fixture
def worker_runtime() -> Iterator[None]:
    """Start the runtime for one test and stop it afterwards.

    Yields:
        Nothing. The test calls `run_async`.
    """
    start_worker_runtime(UNREACHABLE_DATABASE_URL)
    try:
        yield
    finally:
        stop_worker_runtime()


def _list_event_loop_threads() -> list[threading.Thread]:
    return [
        thread
        for thread in threading.enumerate()
        if thread.name == EVENT_LOOP_THREAD_NAME
    ]


async def _return_event_loop(session: AsyncSession) -> asyncio.AbstractEventLoop:
    return asyncio.get_running_loop()


async def _return_engine(session: AsyncSession) -> object:
    return session.bind


async def _wait_forever(session: AsyncSession) -> None:
    await asyncio.Event().wait()


def _interrupt_first_wait(
    monkeypatch: pytest.MonkeyPatch, work_has_started: threading.Event
) -> None:
    # Celery raises SoftTimeLimitExceeded in the waiting thread from a Unix
    # signal, which Windows does not have. So the first wait raises it here,
    # as soon as the work runs. Every later wait is the real one.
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


def test_run_async_returns_result_of_service_function(worker_runtime: None) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange
    async def add_two_numbers(session: AsyncSession) -> int:
        await asyncio.sleep(0)
        return 2 + 3

    # Act
    result = run_async(add_two_numbers, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert
    assert result == 5


def test_run_async_raises_error_of_service_function(worker_runtime: None) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange
    async def fail(session: AsyncSession) -> None:
        raise LookupError("invented error")

    # Act and assert
    with pytest.raises(LookupError, match="invented error"):
        run_async(fail, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)


def test_run_async_uses_same_event_loop_for_two_calls(worker_runtime: None) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Act
    first_event_loop = run_async(
        _return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
    )
    second_event_loop = run_async(
        _return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
    )

    # Assert
    assert first_event_loop is second_event_loop
    assert len(_list_event_loop_threads()) == 1


def test_run_async_uses_same_engine_for_two_calls(worker_runtime: None) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Act
    first_engine = run_async(_return_engine, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)
    second_engine = run_async(_return_engine, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Assert
    assert isinstance(first_engine, AsyncEngine)
    assert first_engine is second_engine


def test_run_async_cancels_work_when_time_limit_is_reached(
    worker_runtime: None,
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange
    events: list[str] = []

    async def record_cancellation(session: AsyncSession) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("cancelled")
            raise

    # Act and assert: the work has ended before the error arrives here.
    with pytest.raises(TaskTimeLimitExceededError):
        run_async(record_cancellation, timeout_seconds=SHORT_TIMEOUT_SECONDS)
    assert events == ["cancelled"]


def test_run_async_works_again_after_time_limit_was_reached(
    worker_runtime: None,
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange
    event_loop = run_async(_return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)
    with pytest.raises(TaskTimeLimitExceededError):
        run_async(_wait_forever, timeout_seconds=SHORT_TIMEOUT_SECONDS)

    # Act
    next_event_loop = run_async(
        _return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
    )

    # Assert
    assert next_event_loop is event_loop


def test_run_async_keeps_timeout_error_of_service_function(
    worker_runtime: None,
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: for example an outside service that answers too late.
    async def fail_with_own_timeout(session: AsyncSession) -> None:
        raise TimeoutError("the invented service is slow")

    # Act and assert: this is not our time limit.
    with pytest.raises(TimeoutError, match="the invented service is slow"):
        run_async(fail_with_own_timeout, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)


def test_run_async_ends_when_event_loop_is_blocked(
    worker_runtime: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: a blocking call stops the whole loop, so the limit inside the
    # loop cannot work. Only the waiting thread can still end the wait.
    monkeypatch.setattr(task_base, "CLEAN_UP_LIMIT_SECONDS", SHORT_TIMEOUT_SECONDS)
    block_is_over = threading.Event()

    async def block_event_loop(session: AsyncSession) -> None:
        block_is_over.wait(GENEROUS_TIMEOUT_SECONDS)

    # Act and assert
    try:
        with (
            caplog.at_level(logging.ERROR, logger="app"),
            pytest.raises(TaskTimeLimitExceededError),
        ):
            run_async(block_event_loop, timeout_seconds=SHORT_TIMEOUT_SECONDS)
    finally:
        monkeypatch.undo()
        block_is_over.set()
    assert [record.getMessage() for record in caplog.records] == [
        "Cancelled work did not end in time and may still run"
    ]


def test_run_async_cancels_work_when_wait_is_interrupted(
    worker_runtime: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: the clean-up needs one more step of the loop, so it is seen
    # only when `run_async` really waits for the end.
    events: list[str] = []
    work_has_started = threading.Event()

    async def record_cancellation(session: AsyncSession) -> None:
        work_has_started.set()
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            events.append("ended")

    _interrupt_first_wait(monkeypatch, work_has_started)

    # Act and assert
    with pytest.raises(SoftTimeLimitExceeded):
        run_async(record_cancellation, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)
    assert events == ["ended"]


def test_run_async_stops_waiting_when_work_ignores_cancellation(
    worker_runtime: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: bad work that goes on after its cancellation.
    monkeypatch.setattr(task_base, "CLEAN_UP_LIMIT_SECONDS", SHORT_TIMEOUT_SECONDS)
    work_has_started = threading.Event()

    async def ignore_first_cancellation(session: AsyncSession) -> None:
        work_has_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await asyncio.Event().wait()

    _interrupt_first_wait(monkeypatch, work_has_started)

    # Act and assert: the interruption still arrives, and the log names the
    # problem. The fixture then stops the runtime with the normal limit.
    try:
        with (
            caplog.at_level(logging.ERROR, logger="app"),
            pytest.raises(SoftTimeLimitExceeded),
        ):
            run_async(
                ignore_first_cancellation, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
            )
    finally:
        monkeypatch.undo()
    assert [record.getMessage() for record in caplog.records] == [
        "Cancelled work did not end in time and may still run"
    ]


def test_run_async_raises_clear_error_when_runtime_is_not_started() -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Act and assert: importing the app has not started anything.
    assert _list_event_loop_threads() == []
    with pytest.raises(WorkerRuntimeNotStartedError):
        run_async(_return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)


def test_run_async_raises_clear_error_when_called_from_event_loop(
    worker_runtime: None,
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: without the check, the loop would wait for itself.
    async def call_run_async_again(session: AsyncSession) -> None:
        run_async(_wait_forever, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Act and assert
    with pytest.raises(RunAsyncCalledFromEventLoopError):
        run_async(call_run_async_again, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)


def test_start_worker_runtime_changes_nothing_when_started_twice(
    worker_runtime: None,
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange
    event_loop = run_async(_return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Act
    start_worker_runtime(UNREACHABLE_DATABASE_URL)

    # Assert
    assert len(_list_event_loop_threads()) == 1
    assert event_loop is run_async(
        _return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
    )


def test_stop_worker_runtime_leaves_no_thread_when_stopped_twice() -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: `to_thread` also starts a helper thread of the loop.
    threads_before = set(threading.enumerate())
    start_worker_runtime(UNREACHABLE_DATABASE_URL)

    async def use_helper_thread(session: AsyncSession) -> asyncio.AbstractEventLoop:
        await asyncio.to_thread(threading.get_ident)
        return asyncio.get_running_loop()

    event_loop = run_async(use_helper_thread, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)

    # Act
    stop_worker_runtime()
    stop_worker_runtime()

    # Assert
    assert set(threading.enumerate()) <= threads_before
    assert event_loop.is_closed()
    with pytest.raises(WorkerRuntimeNotStartedError):
        run_async(_return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS)


def test_stop_worker_runtime_cancels_work_that_is_left_over() -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: the service function ends, but its background work goes on.
    async def leave_work_behind(session: AsyncSession) -> asyncio.Task[bool]:
        return asyncio.create_task(asyncio.Event().wait())

    start_worker_runtime(UNREACHABLE_DATABASE_URL)
    left_over_work = run_async(
        leave_work_behind, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
    )

    # Act
    stop_worker_runtime()

    # Assert
    assert left_over_work.cancelled()
    assert _list_event_loop_threads() == []


def test_stop_worker_runtime_logs_error_when_connections_do_not_close(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange
    async def fail_to_dispose(engine: AsyncEngine) -> None:
        raise OSError("invented error")

    monkeypatch.setattr(AsyncEngine, "dispose", fail_to_dispose)
    start_worker_runtime(UNREACHABLE_DATABASE_URL)

    # Act
    with caplog.at_level(logging.ERROR, logger="app"):
        stop_worker_runtime()

    # Assert: the error is in the log, and the thread still ends.
    assert [record.getMessage() for record in caplog.records] == [
        "The worker could not close its database connections"
    ]
    assert _list_event_loop_threads() == []


def test_stop_worker_runtime_ends_when_event_loop_is_blocked(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Arrange: the loop is still blocked by work that reached its limit.
    monkeypatch.setattr(task_base, "CLEAN_UP_LIMIT_SECONDS", SHORT_TIMEOUT_SECONDS)
    block_is_over = threading.Event()

    async def block_event_loop(session: AsyncSession) -> None:
        block_is_over.wait(GENEROUS_TIMEOUT_SECONDS)

    start_worker_runtime(UNREACHABLE_DATABASE_URL)
    [event_loop_thread] = _list_event_loop_threads()
    try:
        with pytest.raises(TaskTimeLimitExceededError):
            run_async(block_event_loop, timeout_seconds=SHORT_TIMEOUT_SECONDS)

        # Act
        with caplog.at_level(logging.ERROR, logger="app"):
            stop_worker_runtime()
    finally:
        block_is_over.set()
        event_loop_thread.join(GENEROUS_TIMEOUT_SECONDS)

    # Assert: the stop did not hang, and the thread ended after the block.
    assert caplog.records[-1].getMessage() == (
        "The event loop thread of the worker did not end in time"
    )
    assert not event_loop_thread.is_alive()


def test_worker_process_signals_start_and_stop_runtime() -> None:
    allure.dynamic.story(WORKER_RUNTIME_STORY)

    # Act: Celery sends this signal in each new worker process.
    worker_process_init.send(sender=None)
    try:
        event_loop = run_async(
            _return_event_loop, timeout_seconds=GENEROUS_TIMEOUT_SECONDS
        )
    finally:
        worker_process_shutdown.send(sender=None, pid=0, exitcode=0)

    # Assert
    assert event_loop.is_closed()
    assert _list_event_loop_threads() == []
