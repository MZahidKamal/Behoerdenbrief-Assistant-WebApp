"""Maintenance jobs across features, for example key rotation and data retention.

Beat sends the periodic jobs. Their times are in `BEAT_SCHEDULE`
(`celery_app.py`).
"""

import logging
from datetime import timedelta
from functools import partial

from celery import Task

from app.core.background_work import BackgroundWorkKind, prepare_stuck_work_restarts
from app.worker.background_tasks import get_background_tasks
from app.worker.celery_app import RESTART_STUCK_WORK_TASK_NAME, celery_app
from app.worker.task_base import run_async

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
