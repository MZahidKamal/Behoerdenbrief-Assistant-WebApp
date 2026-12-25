"""Background jobs of the `billing` feature (ARCHITECTURE §7.6).

Beat sends them. Their times are in `BEAT_SCHEDULE` (`app/worker/celery_app.py`).
"""

import logging
from functools import partial

from app.core.date_and_time import SystemClock
from app.features.billing import service
from app.worker.celery_app import EXPIRE_TRIALS_TASK_NAME, celery_app
from app.worker.task_base import run_async

# Enough for one UPDATE over an index, also when the database is slow.
EXPIRE_TRIALS_TIMEOUT_SECONDS = 60.0

# The hard limit of Celery. It ends a run that hangs.
EXPIRE_TRIALS_TIME_LIMIT_SECONDS = 2 * 60

logger = logging.getLogger(__name__)


@celery_app.task(
    name=EXPIRE_TRIALS_TASK_NAME,
    shared=False,
    time_limit=EXPIRE_TRIALS_TIME_LIMIT_SECONDS,
)
def expire_trials() -> None:
    """Set all trials that have ended to `expired`.

    A late or a failed run gives nobody more access, because the read-only
    check looks at the end of the trial itself. The next run does the rest.
    """
    expired_trial_count = run_async(
        partial(service.expire_ended_trials, now=SystemClock().now()),
        timeout_seconds=EXPIRE_TRIALS_TIMEOUT_SECONDS,
    )
    logger.info(
        "Ended trials have expired", extra={"expired_trial_count": expired_trial_count}
    )
