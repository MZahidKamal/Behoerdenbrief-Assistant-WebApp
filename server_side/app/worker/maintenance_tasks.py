"""Maintenance jobs across features, for example key rotation and data retention.

Beat sends the periodic jobs. Their times are in `BEAT_SCHEDULE`
(`celery_app.py`).
"""

import logging
from datetime import timedelta
from functools import partial
from typing import Any, Final

from celery import Task
from celery.exceptions import Ignore, Retry
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkKind, prepare_stuck_work_restarts
from app.core.config import Settings, get_settings
from app.core.encryption import EncryptionKeys
from app.integrations.storage.supabase import SupabaseStorageAdapter
from app.key_rotation.files import FileTools
from app.key_rotation.progress import RotationProgress
from app.key_rotation.service import PartResult, run_part
from app.worker.background_tasks import (
    DEFAULT_RETRY_DELAYS_SECONDS,
    HARD_LIMIT_MARGIN_SECONDS,
    add_jitter,
    get_background_tasks,
)
from app.worker.celery_app import (
    REENCRYPT_TASK_NAME,
    RESTART_STUCK_WORK_TASK_NAME,
    celery_app,
)
from app.worker.task_base import get_worker_session_factory, run_async

# One minute of work, and then the last file with its time limits: 3 requests of
# the storage (60 seconds each) and 3 short transactions with all their tries (48
# seconds each) are 324 seconds.
REENCRYPT_TIMEOUT_SECONDS: Final = 7 * 60

# Enough for the locks of 100 rows, also when the database is slow.
PREPARE_RESTARTS_TIMEOUT_SECONDS = 30.0

# The hard limit of Celery. It ends a run that hangs, for example while it sends
# to Redis, so the process is free again for other tasks.
RESTART_JOB_TIME_LIMIT_SECONDS = 4 * 60

logger = logging.getLogger(__name__)


@celery_app.task(
    name=RESTART_STUCK_WORK_TASK_NAME,
    shared=False,
    time_limit=RESTART_JOB_TIME_LIMIT_SECONDS,
)
def restart_stuck_background_work() -> None:
    """Send the task again for all background work that is stuck.

    Work gets stuck when its message is lost, for example because Redis was
    down after the commit, or because the worker died. A second message is
    safe: the start of the task checks the row first (RULES §4.4).
    """
    for task, work_kind in get_background_tasks(celery_app):
        # Every kind of error is caught, because a problem of one feature must
        # not stop the work of the others. A row whose message was not sent is
        # found again after 15 minutes.
        try:
            _restart_stuck_work_of_kind(task, work_kind)
        except Exception:
            logger.exception(
                "Stuck background work of one kind could not be restarted",
                extra={"work_kind": work_kind.name},
            )


def build_key_rotation_tools(settings: Settings) -> FileTools:
    """Build the real outside parts for a new encryption key. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        New parts for one part of the run.
    """
    return FileTools(
        session_factory=get_worker_session_factory(),
        storage_adapter=SupabaseStorageAdapter(
            str(settings.supabase_url), settings.supabase_secret_key
        ),
        encryption_keys=EncryptionKeys.from_settings(settings),
    )


@celery_app.task(
    name=REENCRYPT_TASK_NAME,
    bind=True,
    shared=False,
    acks_late=True,
    reject_on_worker_lost=True,
    time_limit=REENCRYPT_TIMEOUT_SECONDS + HARD_LIMIT_MARGIN_SECONDS,
    max_retries=len(DEFAULT_RETRY_DELAYS_SECONDS),
)
def reencrypt_with_current_key(
    task: Task[..., None], progress_message: dict[str, Any] | None = None
) -> None:
    """Give all encrypted values and files the current key (SECURITY §5.3).

    It works for about one minute and then sends its next part, so letters are
    not blocked behind it (MEMORY K-98). When a part gets lost, the command
    `start_reencryption` starts a new run, and what is done stays done.

    Args:
        task: The task itself.
        progress_message: The end of the part before, or `None` for a new run.
    """
    try:
        _reencrypt_and_send_next_part(task, progress_message)
    except Retry:
        raise
    except Exception as error:
        # Only the type: an error text of the database can show a path, and one
        # of the queue its address (SECURITY §15).
        logger.error(
            "The change to the current encryption key has stopped. Start it again.",
            extra={"error_type": type(error).__name__},
        )
        raise Ignore from None


def _reencrypt_and_send_next_part(
    task: Task[..., None], progress_message: dict[str, Any] | None
) -> None:
    result = run_async(
        partial(_reencrypt_part, progress_message=progress_message),
        timeout_seconds=REENCRYPT_TIMEOUT_SECONDS,
    )
    progress = result.progress
    next_arguments = (progress.to_message(),)

    if result.temporary_error is not None:
        retry_number = task.request.retries
        if retry_number >= len(DEFAULT_RETRY_DELAYS_SECONDS):
            raise result.temporary_error
        logger.warning(
            "A part of the change to the current encryption key had a temporary "
            "problem. It will go on later.",
            extra={"error_type": type(result.temporary_error).__name__},
        )
        # With the new place, so the work of this part is not done twice.
        raise task.retry(
            args=next_arguments,
            kwargs={},
            countdown=add_jitter(DEFAULT_RETRY_DELAYS_SECONDS[retry_number]),
            throw=False,
        )

    if progress.step_name is not None:
        task.apply_async(args=next_arguments)
        return
    logger.info(
        "The change to the current encryption key is finished",
        extra={
            "key_version": progress.key_version,
            "changed_count": progress.changed_count,
            "still_old_count": progress.still_old_count,
            "unreadable_count": progress.unreadable_count,
            "old_key_can_be_removed": (
                "yes" if progress.can_old_key_be_removed else "no"
            ),
        },
    )


async def _reencrypt_part(
    _database_session: AsyncSession, *, progress_message: dict[str, Any] | None
) -> PartResult:
    # The work opens a short session of its own for each step.
    progress = (
        None
        if progress_message is None
        else RotationProgress.from_message(progress_message)
    )
    return await run_part(progress, tools=build_key_rotation_tools(get_settings()))


def _restart_stuck_work_of_kind(
    task: Task[[str], None], work_kind: BackgroundWorkKind
) -> None:
    stuck_works = run_async(
        partial(prepare_stuck_work_restarts, work_kind=work_kind),
        timeout_seconds=PREPARE_RESTARTS_TIMEOUT_SECONDS,
    )

    # Here the rows are committed and their locks are free, so a worker can
    # start a task at once (RULES §4.2). When one message cannot be sent, Redis
    # is down, so the loop ends with this error.
    for stuck_work in stuck_works:
        task.delay(str(stuck_work.work_id))
        logger.warning(
            "Stuck background work was sent again",
            extra={
                "work_kind": work_kind.name,
                "work_id": stuck_work.work_id,
                "old_status": stuck_work.status,
                "start_count": stuck_work.start_count,
                "age_minutes": stuck_work.age // timedelta(minutes=1),
            },
        )
