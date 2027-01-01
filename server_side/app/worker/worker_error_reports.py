"""Send error reports from the processes of the Celery worker.

The worker has one main process and several child processes, which run the tasks.
Each child starts its own reporter after it was split off, because a thread and
a connection of the main process do not work in a child. The main process has no
reporter: it runs no task (SECURITY §15).
"""

from typing import Protocol

from celery.signals import (
    task_failure,
    task_postrun,
    task_prerun,
    worker_process_init,
    worker_process_shutdown,
    worker_ready,
)

from app.core.config import get_settings
from app.core.date_and_time import SystemClock
from app.core.error_reports import (
    forget_current_task,
    remember_current_task,
    report_unexpected_error,
    start_error_reports,
    stop_error_reports,
    warn_when_error_reports_are_off,
)
from app.integrations.email.mailjet import warn_when_email_is_off
from app.integrations.payment.stripe_payment import warn_when_payments_are_off


class _NamedTask(Protocol):
    """The part of a Celery task that is needed here."""

    name: str


def register_error_report_signals() -> None:
    """Connect the error reports with the signals of Celery.

    Call it after the runtime of the worker is registered. Then the runtime
    stops first, and an error of its end is still reported.
    """
    # `weak=False`: Celery keeps the function, also when nothing else does.
    worker_ready.connect(_warn_once_in_main_process, weak=False)
    worker_process_init.connect(_start_in_new_process, weak=False)
    worker_process_shutdown.connect(_stop_in_ending_process, weak=False)
    task_prerun.connect(_remember_task, weak=False)
    task_failure.connect(_report_failed_task, weak=False)
    task_postrun.connect(_forget_task, weak=False)


def _warn_once_in_main_process(**signal_arguments: object) -> None:
    warn_when_error_reports_are_off(get_settings())
    # The same kind of start warning. The worker sends all emails.
    warn_when_email_is_off(get_settings())
    # The worker creates the prices.
    warn_when_payments_are_off(get_settings())


def _start_in_new_process(**signal_arguments: object) -> None:
    start_error_reports(get_settings(), part="worker", clock=SystemClock())


def _stop_in_ending_process(**signal_arguments: object) -> None:
    stop_error_reports()


def _remember_task(task_id: str, task: _NamedTask, **signal_arguments: object) -> None:
    # The signal also has the arguments of the task. They are not read.
    remember_current_task(task.name, task_id)


def _report_failed_task(exception: BaseException, **signal_arguments: object) -> None:
    # Celery sends this signal only for the last failure of a task: not for a
    # retry that still follows, and not for a task that ends with `Ignore`. A
    # task of `background_tasks.py` ends so, after its own log line.
    report_unexpected_error(exception)


def _forget_task(**signal_arguments: object) -> None:
    forget_current_task()
