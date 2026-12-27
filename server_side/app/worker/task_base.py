"""Run async service functions inside the synchronous Celery tasks.

Celery tasks are normal functions, but our services are async. So each worker
process has one runtime: an event loop on its own thread, a database engine
and a session factory (ARCHITECTURE §1, MEMORY D-024, D-271). A task gives its
service function to `run_async` and waits for the result.

Nothing starts at import time. Celery copies the worker process (fork), and a
thread or an open connection does not survive the copy. So the runtime starts
in each new process, after the fork.
"""

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from concurrent.futures import wait as wait_for_futures
from dataclasses import dataclass

from celery.signals import worker_process_init, worker_process_shutdown
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.database import (
    commit_and_run_after_commit_callbacks,
    create_database_engine,
    create_session_factory,
    discard_after_commit_callbacks,
)
from app.integrations.google_cloud import close_google_cloud_clients

EVENT_LOOP_THREAD_NAME = "worker-event-loop"

# How long a clean-up may take before we stop waiting for it: a rollback after
# the time limit, cancelled work, closing the connections, ending the thread.
# Normally each one takes milliseconds.
CLEAN_UP_LIMIT_SECONDS = 5.0

logger = logging.getLogger(__name__)


class WorkerRuntimeNotStartedError(Exception):
    """`run_async` was called in a process without a started runtime."""


class RunAsyncCalledFromEventLoopError(Exception):
    """`run_async` was called on the event loop thread, so it would wait forever."""


class TaskTimeLimitExceededError(Exception):
    """The work took longer than the `timeout_seconds` of its task.

    It is no `TimeoutError`, so a task can tell our limit from a slow outside
    service.
    """


@dataclass(frozen=True)
class _WorkerRuntime:
    event_loop: asyncio.AbstractEventLoop
    event_loop_thread: threading.Thread
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]


# The one runtime of this process. Only start and stop change it.
_worker_runtime: _WorkerRuntime | None = None


def start_worker_runtime(database_url: SecretStr) -> None:
    """Start the event loop thread and create the engine of this process.

    A second start changes nothing. No connection is opened here, so the start
    is fast: Celery kills a new process that needs more than 4 seconds.

    Args:
        database_url: The connection string. Tests pass the TestDB.
    """
    global _worker_runtime
    if _worker_runtime is not None:
        return

    # A daemon thread never keeps the process alive.
    engine = create_database_engine(database_url)
    event_loop = asyncio.new_event_loop()
    event_loop_thread = threading.Thread(
        target=_run_event_loop,
        args=(event_loop,),
        name=EVENT_LOOP_THREAD_NAME,
        daemon=True,
    )
    event_loop_thread.start()

    _worker_runtime = _WorkerRuntime(
        event_loop=event_loop,
        event_loop_thread=event_loop_thread,
        engine=engine,
        session_factory=create_session_factory(engine),
    )


def stop_worker_runtime() -> None:
    """Close the connections, stop the event loop and end its thread.

    A second stop changes nothing. Each step has a limit, so a blocked loop
    cannot stop the worker from ending. A problem is logged, not raised.
    """
    global _worker_runtime
    if _worker_runtime is None:
        return
    stopping_runtime = _worker_runtime
    _worker_runtime = None
    event_loop = stopping_runtime.event_loop

    # The connections belong to the loop, so they are closed on the loop.
    closed_connections = asyncio.run_coroutine_threadsafe(
        _end_work_and_close_connections(stopping_runtime.engine), event_loop
    )
    try:
        closed_connections.result(timeout=CLEAN_UP_LIMIT_SECONDS)
    except Exception:
        logger.exception("The worker could not close its database connections")

    # The loop stops only after that work has ended, also when it ends late. So
    # no work is cut off in the middle.
    closed_connections.add_done_callback(
        lambda _: event_loop.call_soon_threadsafe(event_loop.stop)
    )
    # A thread that does not end is a daemon, so it ends with the process.
    stopping_runtime.event_loop_thread.join(timeout=CLEAN_UP_LIMIT_SECONDS)
    if stopping_runtime.event_loop_thread.is_alive():
        logger.error("The event loop thread of the worker did not end in time")


def _run_event_loop(event_loop: asyncio.AbstractEventLoop) -> None:
    # Runs on the thread of the loop until the loop is stopped.
    try:
        event_loop.run_forever()
    finally:
        event_loop.close()


def get_worker_session_factory() -> async_sessionmaker[AsyncSession]:
    """Give the session factory of this worker process.

    For work that needs a second session beside the one of `run_async`, for
    example one that saves the cost of a model call at once. The task module
    passes it to the service function. Such a session is committed on its own,
    so the rollback of the task does not undo it.

    Returns:
        The factory. Use its sessions only on the event loop of the worker.

    Raises:
        WorkerRuntimeNotStartedError: This process has no started runtime.
    """
    if _worker_runtime is None:
        raise WorkerRuntimeNotStartedError("The worker runtime is not started.")
    return _worker_runtime.session_factory


def run_async[ResultType](
    service_function: Callable[[AsyncSession], Awaitable[ResultType]],
    *,
    timeout_seconds: float,
) -> ResultType:
    """Run an async service function on the event loop and wait for its result.

    Each call has one session and one transaction; a task with several steps
    calls it once per step (RULES §4.2). It is committed when the service
    function succeeds, and then the after-commit callbacks run. Any error rolls
    everything of this call back.

    When the time limit is reached, the work is cancelled and rolled back
    first, and then the error is raised. The same happens when the wait is
    interrupted, for example by Celery's soft time limit. So old work does not
    run beside the next task.

    Args:
        service_function: Gets the session of this task. Other arguments are
            bound before, for example with a `lambda`.
        timeout_seconds: The time limit of the whole work, also of the commit
            and the callbacks. After the commit, the rows stay saved. It has no
            default, because each task must choose its own limit.

    Returns:
        The result of the service function.

    Raises:
        WorkerRuntimeNotStartedError: This process has no started runtime.
        RunAsyncCalledFromEventLoopError: The caller already runs on the event
            loop thread. Async code uses `await` instead.
        TaskTimeLimitExceededError: The time limit was reached.
        Exception: Any error of the service function, unchanged.
    """
    # Both mistakes would otherwise end in a wait without a result.
    if _worker_runtime is None:
        raise WorkerRuntimeNotStartedError(
            "The worker runtime is not started. It starts with the signal "
            "worker_process_init in a Celery worker process."
        )
    if threading.current_thread() is _worker_runtime.event_loop_thread:
        raise RunAsyncCalledFromEventLoopError(
            "run_async was called from the event loop. Use await instead."
        )

    event_loop = _worker_runtime.event_loop
    work = asyncio.run_coroutine_threadsafe(
        _run_with_time_limit(
            _worker_runtime.session_factory, service_function, timeout_seconds
        ),
        event_loop,
    )

    # The limit inside the loop comes first. This longer limit is only for a
    # loop that is blocked. `BaseException`: Celery can also interrupt the wait
    # with SystemExit when the process must end.
    try:
        wait_for_futures([work], timeout=timeout_seconds + CLEAN_UP_LIMIT_SECONDS)
    except BaseException:
        _cancel_and_wait_for_end(work, event_loop)
        raise
    if not work.done():
        _cancel_and_wait_for_end(work, event_loop)
        raise TaskTimeLimitExceededError(
            f"The task reached its limit of {timeout_seconds} seconds, and the "
            "event loop did not end it in time."
        )
    return work.result()


async def _run_with_time_limit[ResultType](
    session_factory: async_sessionmaker[AsyncSession],
    service_function: Callable[[AsyncSession], Awaitable[ResultType]],
    timeout_seconds: float,
) -> ResultType:
    time_limit = asyncio.timeout(timeout_seconds)
    try:
        async with time_limit:
            return await _run_in_one_transaction(session_factory, service_function)
    except TimeoutError as error:
        # Only `expired` tells our limit from a TimeoutError of the service.
        if time_limit.expired():
            raise TaskTimeLimitExceededError(
                f"The task reached its limit of {timeout_seconds} seconds."
            ) from error
        raise


async def _run_in_one_transaction[ResultType](
    session_factory: async_sessionmaker[AsyncSession],
    service_function: Callable[[AsyncSession], Awaitable[ResultType]],
) -> ResultType:
    # The same rules as `get_database_session` of the API (RULES §4.2).
    async with session_factory() as session:
        try:
            result = await service_function(session)
            await commit_and_run_after_commit_callbacks(session)
        except BaseException:
            # `BaseException`, because a cancellation (time limit, interrupted
            # wait) is no `Exception`. After a commit, this changes nothing.
            discard_after_commit_callbacks(session)
            await session.rollback()
            raise
        return result


def _cancel_and_wait_for_end[ResultType](
    work: Future[ResultType], event_loop: asyncio.AbstractEventLoop
) -> None:
    # A cancelled future counts as done at once, but its work still rolls
    # back on the loop. So we wait for the work itself, for a limited time.
    work.cancel()
    end_of_work = asyncio.run_coroutine_threadsafe(_wait_for_other_work(), event_loop)
    wait_for_futures([end_of_work], timeout=CLEAN_UP_LIMIT_SECONDS)
    if not end_of_work.done():
        # This also cancels the work once more, because `gather` passes it on.
        end_of_work.cancel()
        logger.error("Cancelled work did not end in time and may still run")


async def _wait_for_other_work() -> None:
    # A process runs one task at a time, so all other work on the loop belongs
    # to the cancelled task.
    other_work = asyncio.all_tasks() - {asyncio.current_task()}
    await asyncio.gather(*other_work, return_exceptions=True)


async def _end_work_and_close_connections(engine: AsyncEngine) -> None:
    # Work can be left here: background work that a service function started, or
    # work that ignored its cancellation.
    left_over_work = asyncio.all_tasks() - {asyncio.current_task()}
    for work in left_over_work:
        work.cancel()
    await asyncio.gather(*left_over_work, return_exceptions=True)

    try:
        await close_google_cloud_clients()
    finally:
        await engine.dispose()

    # The loop starts helper threads, for example for `asyncio.to_thread`.
    await asyncio.get_running_loop().shutdown_default_executor()


def register_worker_process_signals() -> None:
    """Connect the start and the stop of the runtime to Celery's signals.

    `celery_app.py` calls it. A second call changes nothing. Celery keeps only
    a weak reference to a handler, so the handlers are functions of this
    module: they live as long as the process.
    """
    worker_process_init.connect(_start_runtime_of_new_process)
    worker_process_shutdown.connect(_stop_runtime_of_ending_process)


def _start_runtime_of_new_process(**_signal_arguments: object) -> None:
    # Celery only logs an error of this handler, and the process goes on. Each
    # task then fails with WorkerRuntimeNotStartedError and never hangs.
    start_worker_runtime(get_settings().database_url)


def _stop_runtime_of_ending_process(**_signal_arguments: object) -> None:
    stop_worker_runtime()
