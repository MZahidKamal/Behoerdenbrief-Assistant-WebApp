"""Write the log lines of the worker in the same way as the API.

Celery has its own log setup with its own format. It leaves the setup to us
when a handler is connected to its signal `setup_logging`. Then the format,
`LOG_LEVEL` and the filters are the same in the API and in the worker (RULES
§8, MEMORY D-272).
"""

import logging

from billiard.util import get_logger as get_process_pool_logger
from celery.signals import setup_logging, task_postrun, task_prerun

from app.core.config import get_settings
from app.core.logging import configure_logging, current_task_id


def register_worker_logging_signals() -> None:
    """Connect our log setup and the task id to Celery's signals.

    `celery_app.py` calls it. A second call changes nothing. Celery keeps only
    a weak reference to a handler, so the handlers are functions of this
    module.
    """
    setup_logging.connect(_configure_worker_logging)
    task_prerun.connect(_remember_task_id)
    task_postrun.connect(_forget_task_id)


def _configure_worker_logging(**_signal_arguments: object) -> None:
    # An error here stops the start of the worker, so it never runs with
    # another log setup.
    configure_logging(get_settings())

    # The process pool has its own logger, which passes nothing up. Without
    # this, the line about a crashed process would not have our format. Its
    # INFO lines only tell that a process starts or ends, so they are left out.
    process_pool_logger = get_process_pool_logger()
    process_pool_logger.propagate = True
    process_pool_logger.setLevel(logging.WARNING)


def _remember_task_id(task_id: str, **_signal_arguments: object) -> None:
    current_task_id.set(task_id)


def _forget_task_id(**_signal_arguments: object) -> None:
    current_task_id.set(None)
