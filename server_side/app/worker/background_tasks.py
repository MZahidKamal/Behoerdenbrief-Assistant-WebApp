"""Build the Celery task for one kind of background work.

A feature calls `create_background_task` in its `tasks.py` and names its kind
of work, its time limit and its service function. Everything else is the same
for all tasks: retries after a temporary error, the error code after the final
failure, the limits and the log lines (RULES §4.4, §7, MEMORY D-273).

A task has several steps, and each step is one transaction of its own
(`run_async`, RULES §4.2). So a failure can be saved after the work itself was
rolled back.
"""

import logging
import random
from functools import partial
from uuid import UUID

from celery import Celery, Task
from celery.exceptions import Ignore

from app.core.background_work import (
    BackgroundWorkGoneError,
    BackgroundWorkKind,
    WorkServiceFunction,
    do_background_work,
    mark_background_work_failed,
)
from app.core.database import is_lost_database_connection
from app.core.exceptions import TemporaryError
from app.worker.task_base import run_async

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

    Returns:
        The task.

    Raises:
        ValueError: The time limit is not allowed. It is raised when the module
            of the task is imported, not when the task runs.
    """
    if not 0 < timeout_seconds <= MAXIMUM_TIMEOUT_SECONDS:
        raise ValueError(
            "timeout_seconds must be more than 0 and at most "
            f"{MAXIMUM_TIMEOUT_SECONDS}."
        )

    # `acks_late` and `reject_on_worker_lost`: the message is removed only after
    # the task, and it comes back when the process dies. `shared=False`:
    # otherwise Celery adds the task to every app that is created later.
    @celery_app.task(
        name=name,
        bind=True,
        shared=False,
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
            run_async(
                partial(
                    do_background_work,
                    work_kind=work_kind,
                    work_id=work_id,
                    service_function=service_function,
                ),
                timeout_seconds=timeout_seconds,
            )
        except BackgroundWorkGoneError:
            _log_deleted_work(log_fields)
        except Exception as error:
            # This is the last place that sees the error, so every kind is
            # caught: the row must never stay open without a reason.
            if _is_temporary(error) and attempt <= len(retry_delays_seconds):
                delay_seconds = _add_jitter(retry_delays_seconds[attempt - 1])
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

            _end_failed_work(work_kind, work_id, error, log_fields)
            # `Ignore`: Celery removes the message and writes no second error.
            raise Ignore from None

    # The types of Celery know only a task with any arguments.
    registered_task: Task[[str], None] = run_background_task
    return registered_task


def _is_temporary(error: Exception) -> bool:
    return isinstance(error, TemporaryError) or is_lost_database_connection(error)


def _add_jitter(delay_seconds: float) -> float:
    # The number is no secret, so a simple random number is enough.
    factor = random.uniform(1 - RETRY_JITTER_SHARE, 1 + RETRY_JITTER_SHARE)  # noqa: S311
    return round(delay_seconds * factor, 1)


def _end_failed_work(
    work_kind: BackgroundWorkKind,
    work_id: UUID,
    error: Exception,
    log_fields: dict[str, object],
) -> None:
    error_code = work_kind.get_error_code(error)
    row_exists = True
    try:
        row_exists = run_async(
            partial(
                mark_background_work_failed,
                work_kind=work_kind,
                work_id=work_id,
                error_code=error_code,
            ),
            timeout_seconds=STATUS_STEP_TIMEOUT_SECONDS,
        )
    except Exception:
        # Every kind of error, because the first error must reach the log too.
        # The row stays open, and T-389 finds it later.
        logger.exception(
            "The failure of a background task could not be saved", extra=log_fields
        )

    # The user deleted the item while the work ran. Then errors are normal, for
    # example a missing parent row, and nobody waits for the result.
    if not row_exists:
        _log_deleted_work({**log_fields, "error_type": type(error).__name__})
        return
    logger.error(
        "A background task failed finally",
        exc_info=error,
        extra={**log_fields, "error_code": error_code},
    )


def _log_deleted_work(log_fields: dict[str, object]) -> None:
    logger.info(
        "The item of a background task was deleted during the work", extra=log_fields
    )
