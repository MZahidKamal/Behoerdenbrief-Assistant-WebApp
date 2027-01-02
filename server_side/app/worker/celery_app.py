"""The Celery app and the Beat schedule for periodic jobs.

The API, the worker and Beat share this code: the API sends tasks, Beat sends the
planned tasks, and the worker runs them. The start commands are in ARCHITECTURE
§12.2.
"""

import os

from celery import Celery
from celery.schedules import crontab

# The worker must know all tables before it saves its first row. The import is
# only for this effect, so Ruff's unused-import rule is off for this line.
from app import database_models  # noqa: F401
from app.core.config import InvalidSettingsError, Settings, get_settings
from app.core.date_and_time import BERLIN_TIME_ZONE
from app.features.billing.constants import (
    END_PAYMENTS_TASK_NAME,
    REPAIR_PAYMENTS_TASK_NAME,
)
from app.features.file_deletion.constants import DELETE_PENDING_FILES_TASK_NAME
from app.worker.beat_sign_of_life import LONGEST_SLEEP_SECONDS
from app.worker.task_base import register_worker_process_signals
from app.worker.worker_error_reports import register_error_report_signals
from app.worker.worker_logging import register_worker_logging_signals

# Tasks and their results travel only as JSON. Pickle can run code that an
# attacker put into Redis, so the worker accepts no other format.
ACCEPTED_CONTENT_TYPES = ["json"]
TASK_AND_RESULT_SERIALIZER = "json"

# When a worker does not confirm a message in this time, Redis gives it out
# again. It is the default of 1 hour, written down because our longest task (30
# minutes, `background_tasks.py`) must always end before it.
VISIBILITY_TIMEOUT_SECONDS = 60 * 60

# The modules whose tasks the worker loads at its start. A feature with
# background tasks adds its module here. These are names and no imports,
# because each of these modules imports `celery_app` from this file.
TASK_MODULES = (
    "app.worker.maintenance_tasks",
    "app.features.billing.tasks",
    "app.features.file_deletion.tasks",
    "app.features.knowledge.tasks",
    "app.features.letters.tasks",
    "app.features.replies.tasks",
    "app.features.users.tasks",
)

# The full names of the jobs, because this file cannot import them.
RESTART_STUCK_WORK_TASK_NAME = (
    "app.worker.maintenance_tasks.restart_stuck_background_work"
)
# Beat never sends this one. The command `start_reencryption` does.
REENCRYPT_TASK_NAME = "app.worker.maintenance_tasks.reencrypt_with_current_key"
EXPIRE_TRIALS_TASK_NAME = "app.features.billing.tasks.expire_trials"
SEND_TRIAL_ENDING_EMAILS_TASK_NAME = (
    "app.features.billing.tasks.send_trial_ending_emails"
)
CREATE_MISSING_STRIPE_PRICES_TASK_NAME = (
    "app.features.billing.tasks.create_missing_stripe_prices"
)
RECRAWL_DUE_SOURCES_TASK_NAME = "app.features.knowledge.tasks.recrawl_due_sources"
DELETE_UNUSED_SOURCE_FILES_TASK_NAME = (
    "app.features.knowledge.tasks.delete_unused_source_files"
)
DELETE_EXPIRED_DATA_EXPORTS_TASK_NAME = (
    "app.features.users.tasks.delete_expired_data_exports"
)
DISABLE_LOGINS_TASK_NAME = "app.features.users.tasks.disable_logins_of_deleted_accounts"

# The planned tasks that Beat sends (ARCHITECTURE §7.10). The host can be off at any
# time, and Beat never makes up a missed run. So no job has one fixed time of the
# day: each one runs every hour or more often and takes everything that is due.
# The times are Berlin times. Never plan a daily task between 02:00 and 03:00: on
# the days of the clock change, this hour is missing or comes twice (RULES §4.5).
# No two jobs have the same minute, because the worker has only two processes, and
# letters need them too.
# `expires` (seconds) is shorter than the time between two runs. A run that no
# worker took in this time is dropped, so runs do not pile up.
BEAT_SCHEDULE: dict[str, dict[str, object]] = {
    "restart-stuck-background-work-every-5-minutes": {
        "task": RESTART_STUCK_WORK_TASK_NAME,
        "schedule": crontab(minute="*/5"),
        "options": {"expires": 240},
    },
    "disable-logins-of-deleted-accounts-every-10-minutes": {
        "task": DISABLE_LOGINS_TASK_NAME,
        "schedule": crontab(minute="2-59/10"),
        "options": {"expires": 9 * 60},
    },
    "end-payments-of-deleted-accounts-every-10-minutes": {
        "task": END_PAYMENTS_TASK_NAME,
        "schedule": crontab(minute="7-59/10"),
        "options": {"expires": 9 * 60},
    },
    "expire-trials-every-hour": {
        "task": EXPIRE_TRIALS_TASK_NAME,
        "schedule": crontab(minute=1),
        "options": {"expires": 50 * 60},
    },
    # Nobody gets an email at night. The job checks the hour itself too
    # (`is_sending_time`).
    "send-trial-ending-emails-every-hour-from-08-00-to-20-00": {
        "task": SEND_TRIAL_ENDING_EMAILS_TASK_NAME,
        "schedule": crontab(hour="8-20", minute=8),
        "options": {"expires": 50 * 60},
    },
    # Without a missing price it makes no call.
    "create-missing-stripe-prices-every-hour": {
        "task": CREATE_MISSING_STRIPE_PRICES_TASK_NAME,
        "schedule": crontab(minute=14),
        "options": {"expires": 50 * 60},
    },
    # It can take 22 minutes, so the next long job starts after it.
    "repair-payments-every-hour": {
        "task": REPAIR_PAYMENTS_TASK_NAME,
        "schedule": crontab(minute=19),
        "options": {"expires": 50 * 60},
    },
    "delete-pending-files-every-hour": {
        "task": DELETE_PENDING_FILES_TASK_NAME,
        "schedule": crontab(minute=41),
        "options": {"expires": 50 * 60},
    },
    "delete-expired-data-exports-every-hour": {
        "task": DELETE_EXPIRED_DATA_EXPORTS_TASK_NAME,
        "schedule": crontab(minute=46),
        "options": {"expires": 50 * 60},
    },
    "delete-unused-source-files-every-hour": {
        "task": DELETE_UNUSED_SOURCE_FILES_TASK_NAME,
        "schedule": crontab(minute=51),
        "options": {"expires": 50 * 60},
    },
    "recrawl-due-sources-every-hour": {
        "task": RECRAWL_DUE_SOURCES_TASK_NAME,
        "schedule": crontab(minute=56),
        "options": {"expires": 50 * 60},
    },
}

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
        # A worker imports these modules before its processes start. A module
        # that cannot be imported stops the start of the worker.
        include=TASK_MODULES,
        accept_content=ACCEPTED_CONTENT_TYPES,
        result_accept_content=ACCEPTED_CONTENT_TYPES,
        task_serializer=TASK_AND_RESULT_SERIALIZER,
        result_serializer=TASK_AND_RESULT_SERIALIZER,
        # Nothing reads the results: the frontend asks the database. Celery then
        # stores no error either, so no error text gets into Redis.
        task_ignore_result=True,
        broker_transport_options={"visibility_timeout": VISIBILITY_TIMEOUT_SECONDS},
        # The time above runs from the moment the worker takes a message. So a
        # process takes the next message only when it is free.
        worker_prefetch_multiplier=1,
        # The schedule uses Berlin time, so a daily task keeps its local time in
        # summer and winter. The times inside the messages stay in UTC.
        timezone=BERLIN_TIME_ZONE.key,
        enable_utc=True,
        beat_schedule=BEAT_SCHEDULE,
        # The plan stays in memory. The default of Celery writes a file, and an
        # error of this file has ended Beat once (MEMORY D-284).
        beat_scheduler="app.worker.beat_scheduler:SignOfLifeScheduler",
        beat_max_loop_interval=LONGEST_SLEEP_SECONDS,
    )
    return configured_celery_app


celery_app = create_celery_app(get_settings())

# Each worker process starts its event loop and engine after the fork, and the
# worker writes its log lines like the API. The API imports this module too, but
# Celery sends these signals only where tasks run.
register_worker_process_signals()
register_worker_logging_signals()
# After the runtime, so an error of the end of the runtime is still reported.
register_error_report_signals()
