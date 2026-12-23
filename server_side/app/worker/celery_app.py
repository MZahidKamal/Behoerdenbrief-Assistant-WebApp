"""The Celery app, its queues and the Beat schedule for periodic jobs.

The API and the worker share this code: the API sends tasks, and the worker
runs them with `celery -A app.worker.celery_app worker -B` (ARCHITECTURE §12.2).
The queues and the Beat schedule come in later tasks.
"""

import os

from celery import Celery

from app.core.config import InvalidSettingsError, Settings, get_settings
from app.worker.task_base import register_worker_process_signals
from app.worker.worker_logging import register_worker_logging_signals

# Tasks and their results travel only as JSON. Pickle can run code that an
# attacker put into Redis, so the worker accepts no other format.
ACCEPTED_CONTENT_TYPES = ["json"]
TASK_AND_RESULT_SERIALIZER = "json"

# The full name of the sample task, so it never clashes with a feature's task.
PING_TASK_NAME = "app.worker.celery_app.ping"

# Celery reads these variables itself, and they win over the URLs this app
# gives it (`celery/app/utils.py` in Celery 5.7.0). One of them could send the
# tasks to another Redis without our checks, so the app refuses to start.
CELERY_URL_ENVIRONMENT_VARIABLE_NAMES = (
    "CELERY_BROKER_URL",
    "CELERY_BROKER_READ_URL",
    "CELERY_BROKER_WRITE_URL",
    "CELERY_RESULT_BACKEND",
)


def create_celery_app(settings: Settings) -> Celery:
    """Build the Celery app with Redis as broker and as result backend.

    Args:
        settings: The app settings with the two Celery URLs.

    Returns:
        The Celery app. It connects to Redis only when a task is sent or a
        worker starts, never here.

    Raises:
        InvalidSettingsError: A Celery variable that would win over our URLs
            is set in the environment. The message names only the variables,
            never their values, because a value can hold a password.
    """
    # Fail closed: Celery would use such a variable instead of our checked URLs.
    set_variable_names = [
        variable_name
        for variable_name in CELERY_URL_ENVIRONMENT_VARIABLE_NAMES
        if variable_name in os.environ
    ]
    if set_variable_names:
        raise InvalidSettingsError(
            "Remove these environment variables, because Celery would use them "
            "instead of TASK_QUEUE_REDIS_URL and TASK_RESULT_REDIS_URL: "
            + ", ".join(set_variable_names)
        )

    configured_celery_app = Celery(
        "behoerdenbrief_assistant",
        broker=settings.task_queue_redis_url.get_secret_value(),
        backend=settings.task_result_redis_url.get_secret_value(),
    )
    configured_celery_app.conf.update(
        accept_content=ACCEPTED_CONTENT_TYPES,
        result_accept_content=ACCEPTED_CONTENT_TYPES,
        task_serializer=TASK_AND_RESULT_SERIALIZER,
        result_serializer=TASK_AND_RESULT_SERIALIZER,
    )
    return configured_celery_app


celery_app = create_celery_app(get_settings())

# Each worker process starts its event loop and engine after the fork, and the
# worker writes its log lines like the API. The API imports this module too, but
# Celery sends these signals only where tasks run.
register_worker_process_signals()
register_worker_logging_signals()


@celery_app.task(name=PING_TASK_NAME)
def ping() -> str:
    """Answer "pong", so a manual check can see that a worker runs tasks.

    Returns:
        The text "pong".
    """
    return "pong"
