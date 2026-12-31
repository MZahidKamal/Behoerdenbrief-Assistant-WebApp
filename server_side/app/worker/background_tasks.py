"""Build the Celery task for one kind of background work.

A feature calls `create_background_task` in its `tasks.py` and names its kind
of work, its time limit and its service function. Everything else is the same
for all tasks: a safe second run, retries after a temporary error, the error
code after the final failure, the limits and the log lines (RULES §4.4, §7,
MEMORY D-273).

A task has up to three steps, and each one is a transaction of its own
(`run_async`, RULES §4.2):

1. Claim: set the row to running and count the start.
2. Work: call the service function and set the final status.
3. Only after a final failure: set the row to failed with its error code.
"""

import logging
import random
from collections.abc import Callable
from functools import partial
from uuid import UUID

from celery import Celery, Task
from celery.exceptions import Ignore
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import (
    MAXIMUM_WORK_STARTS,
    BackgroundWorkKind,
    BackgroundWorkStoppedError,
    WorkFailureFunction,
    WorkServiceFunction,
    WorkStopReason,
    claim_background_work,
    do_background_work,
    mark_background_work_failed,
)
from app.core.database import DatabaseUnavailableError, is_lost_database_connection
from app.core.exceptions import CommonErrorCode, TemporaryError
from app.worker.task_base import TaskTimeLimitExceededError, run_async

# Three retries with a growing delay. Each delay changes by up to 20 percent,
# so tasks that failed together do not all come back at the same moment.
DEFAULT_RETRY_DELAYS_SECONDS = (10.0, 20.0, 40.0)
RETRY_JITTER_SHARE = 0.2

# Redis gives a message out again after 1 hour (`celery_app.py`). So a task must
# end long before that.
MAXIMUM_TIMEOUT_SECONDS = 30 * 60

# The hard limit of Celery kills the process, so it comes only when our own
# limit did not work. This time is enough for the short steps before and after
# the work, and for the clean-up after our limit (up to 10 seconds, MEMORY
# D-271).
HARD_LIMIT_MARGIN_SECONDS = 30

# A step that only changes the status takes milliseconds.
STATUS_STEP_TIMEOUT_SECONDS = 4.0

logger = logging.getLogger(__name__)


def create_background_task(
    celery_app: Celery,
    *,
    name: str,
    work_kind: BackgroundWorkKind,
    service_function: WorkServiceFunction,
    timeout_seconds: int,
    retry_delays_seconds: tuple[float, ...] = DEFAULT_RETRY_DELAYS_SECONDS,
    failure_function: WorkFailureFunction | None = None,
    is_expected_failure: Callable[[Exception], bool] | None = None,
) -> Task[[str], None]:
    """Create and register the task for one kind of background work.

    A service sends it after its commit, with the id of the row as text:
    `process_letter.delay(str(letter_id))`.

    Args:
        celery_app: The app of the worker.
        name: The full, unique name of the task.
        work_kind: Describes the row that the work belongs to.
        service_function: Does the work. It gets the session and the id.
        timeout_seconds: The time limit of the work, at most 30 minutes. Work
            that reaches it is not tried again, because a second long run of
            the AI would cost its money again.
        retry_delays_seconds: The delay before each retry after a temporary
            error. Their number is the number of retries.
        failure_function: Saves more after the final failure, in the same
            transaction as the status. It does not run before a retry or when
            the row is gone. When it fails, the row stays open too.
        is_expected_failure: Says whether nobody has to act after this final
            failure. Then its log line is a `WARNING`, so no error report is
            sent. Without it, every final failure is an `ERROR`.

    Returns:
        The task.

    Raises:
        ValueError: The time limit is not allowed, or there are too many
            retries. It is raised when the module of the task is imported, not
            when the task runs.
    """
    if not 0 < timeout_seconds <= MAXIMUM_TIMEOUT_SECONDS:
        raise ValueError(
            "timeout_seconds must be more than 0 and at most "
            f"{MAXIMUM_TIMEOUT_SECONDS}."
        )
    if len(retry_delays_seconds) >= MAXIMUM_WORK_STARTS:
        raise ValueError(
            "retry_delays_seconds must have fewer entries than the "
            f"{MAXIMUM_WORK_STARTS} allowed starts."
        )

    # `acks_late` and `reject_on_worker_lost`: the message is removed only after
    # the task, and it comes back when the process dies. `shared=False`:
    # otherwise Celery adds the task to every app that is created later. Celery
    # keeps `work_kind` as an attribute of the task: `get_background_tasks`
    # finds it there.
    @celery_app.task(
        name=name,
        bind=True,
        shared=False,
        work_kind=work_kind,
        acks_late=True,
        reject_on_worker_lost=True,
        time_limit=timeout_seconds + HARD_LIMIT_MARGIN_SECONDS,
        max_retries=len(retry_delays_seconds),
    )
    def run_background_task(task: Task[[str], None], work_id_text: str) -> None:
        work_id = UUID(work_id_text)
        attempt = task.request.retries + 1
        log_fields: dict[str, object] = {
            "task_name": name,
            "work_id": work_id,
            "attempt": attempt,
        }
        try:
            # Two transactions: the start is saved before the work begins.
            may_begin = _claim_work(work_kind, work_id)
            if may_begin:
                run_async(
                    partial(
                        do_background_work,
                        work_kind=work_kind,
                        work_id=work_id,
                        service_function=service_function,
                    ),
                    timeout_seconds=timeout_seconds,
                )
        except BackgroundWorkStoppedError as error:
            _log_stopped_work(error.reason, log_fields)
            return
        except Exception as error:
            # This is the last place that sees the error, so every kind is
            # caught: the row must never stay open without a reason.
            if _is_temporary(error) and attempt <= len(retry_delays_seconds):
                delay_seconds = add_jitter(retry_delays_seconds[attempt - 1])
                logger.warning(
                    "A background task failed and will run again",
                    extra={
                        **log_fields,
                        "error_type": type(error).__name__,
                        "retry_in_seconds": delay_seconds,
                    },
                )
                # Celery gets no error here, so its own log line and the
                # message in Redis do not show the error text.
                raise task.retry(countdown=delay_seconds, throw=False) from None

            _end_failed_work(
                work_kind,
                work_id,
                error,
                failure_function,
                is_expected_failure,
                log_fields,
            )
            # `Ignore`: Celery removes the message and writes no second error.
            raise Ignore from None

        if not may_begin:
            logger.error(
                "A background task was started too often and failed finally",
                extra={**log_fields, "error_code": CommonErrorCode.INTERNAL_ERROR},
            )
            raise Ignore

    # The types of Celery know only a task with any arguments.
    registered_task: Task[[str], None] = run_background_task
    return registered_task


def get_background_tasks(
    celery_app: Celery,
) -> list[tuple[Task[[str], None], BackgroundWorkKind]]:
    """Find every task that `create_background_task` has made.

    So the job for stuck work knows each kind of work, and no feature has to
    register its kind a second time.

    Args:
        celery_app: The app of the worker, with its loaded tasks.

    Returns:
        Each task with its kind of work.
    """
    background_tasks = []
    for task in celery_app.tasks.values():
        # Other tasks, such as the job itself and those of Celery, have no kind.
        work_kind = getattr(task, "work_kind", None)
        if isinstance(work_kind, BackgroundWorkKind):
            background_tasks.append((task, work_kind))
    return background_tasks


def _claim_work(work_kind: BackgroundWorkKind, work_id: UUID) -> bool:
    try:
        return run_async(
            partial(claim_background_work, work_kind=work_kind, work_id=work_id),
            timeout_seconds=STATUS_STEP_TIMEOUT_SECONDS,
        )
    except TaskTimeLimitExceededError as error:
        # Only the work itself is too expensive for a second try. Here it has
        # not begun, so a slow database is a temporary problem.
        raise DatabaseUnavailableError(
            "The database did not answer in time at the start of a task."
        ) from error


def _is_temporary(error: Exception) -> bool:
    return isinstance(error, TemporaryError) or is_lost_database_connection(error)


def add_jitter(delay_seconds: float) -> float:
    """Change the delay before a retry by up to 20 percent.

    Args:
        delay_seconds: The planned delay.

    Returns:
        The delay for this retry.
    """
    # The number is no secret, so a simple random number is enough.
    factor = random.uniform(1 - RETRY_JITTER_SHARE, 1 + RETRY_JITTER_SHARE)  # noqa: S311
    return round(delay_seconds * factor, 1)


async def _save_failure(
    session: AsyncSession,
    work_kind: BackgroundWorkKind,
    work_id: UUID,
    error: Exception,
    failure_function: WorkFailureFunction | None,
) -> bool:
    row_exists = await mark_background_work_failed(
        session,
        work_kind=work_kind,
        work_id=work_id,
        error_code=work_kind.get_error_code(error),
    )
    if row_exists and failure_function is not None:
        await failure_function(session, work_id, error)
    return row_exists


def _end_failed_work(
    work_kind: BackgroundWorkKind,
    work_id: UUID,
    error: Exception,
    failure_function: WorkFailureFunction | None,
    is_expected_failure: Callable[[Exception], bool] | None,
    log_fields: dict[str, object],
) -> None:
    row_exists = True
    try:
        row_exists = run_async(
            partial(
                _save_failure,
                work_kind=work_kind,
                work_id=work_id,
                error=error,
                failure_function=failure_function,
            ),
            timeout_seconds=STATUS_STEP_TIMEOUT_SECONDS,
        )
    except Exception:
        # Every kind of error, because the first error must reach the log too.
        # The row stays open, and `restart_stuck_background_work` finds it.
        logger.exception(
            "The failure of a background task could not be saved", extra=log_fields
        )

    # The user deleted the item while the work ran. Then errors are normal, for
    # example a missing parent row, and nobody waits for the result.
    if not row_exists:
        _log_stopped_work(
            WorkStopReason.ROW_DELETED,
            {**log_fields, "error_type": type(error).__name__},
        )
        return
    # Only an `ERROR` line sends an error report (SECURITY §15).
    is_expected = is_expected_failure is not None and is_expected_failure(error)
    logger.log(
        logging.WARNING if is_expected else logging.ERROR,
        "A background task failed finally",
        exc_info=error,
        extra={**log_fields, "error_code": work_kind.get_error_code(error)},
    )


def _log_stopped_work(reason: WorkStopReason, log_fields: dict[str, object]) -> None:
    message = "A background task had nothing to do or to save"
    if reason == WorkStopReason.RESULT_SAVED:
        message = "A background task has saved its result"
    logger.info(message, extra={**log_fields, "reason": reason})
