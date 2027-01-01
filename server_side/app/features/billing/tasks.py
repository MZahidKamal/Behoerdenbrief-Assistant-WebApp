"""Background jobs of the `billing` feature (ARCHITECTURE §7.6).

Beat sends them. Their times are in `BEAT_SCHEDULE` (`app/worker/celery_app.py`).
"""

import logging
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.date_and_time import Clock, SystemClock
from app.features.billing import service
from app.features.billing.trial_ending_email_service import (
    TrialEndingEmailRun,
    send_due_trial_ending_emails,
)
from app.integrations.email.base import EmailSender
from app.integrations.email.mailjet import create_email_sender
from app.worker.celery_app import (
    EXPIRE_TRIALS_TASK_NAME,
    SEND_TRIAL_ENDING_EMAILS_TASK_NAME,
    celery_app,
)
from app.worker.task_base import get_worker_session_factory, run_async

# Enough for one UPDATE over an index, also when the database is slow.
EXPIRE_TRIALS_TIMEOUT_SECONDS = 60.0

# The hard limit of Celery. It ends a run that hangs.
EXPIRE_TRIALS_TIME_LIMIT_SECONDS = 2 * 60

# Enough for `MAXIMUM_EMAILS_PER_RUN` calls that all wait until their limit (30
# seconds). It is far shorter than `CLAIM_DURATION`, so a run has always ended
# before another one may take its trial.
SEND_TRIAL_ENDING_EMAILS_TIMEOUT_SECONDS = 8 * 60.0
SEND_TRIAL_ENDING_EMAILS_TIME_LIMIT_SECONDS = 10 * 60

logger = logging.getLogger(__name__)


def build_email_sender(settings: Settings, clock: Clock) -> EmailSender | None:
    """Build the real email sender. It makes no call.

    Args:
        settings: The app settings.
        clock: The clock of the run.

    Returns:
        The sender, or `None` when email is off.
    """
    return create_email_sender(settings, clock)


def build_clock() -> Clock:
    """Build the clock of a run.

    Returns:
        The real clock. Tests replace this function.
    """
    return SystemClock()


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


@celery_app.task(
    name=SEND_TRIAL_ENDING_EMAILS_TASK_NAME,
    shared=False,
    time_limit=SEND_TRIAL_ENDING_EMAILS_TIME_LIMIT_SECONDS,
)
def send_trial_ending_emails() -> None:
    """Send the email before the end of the trial to every user who is due.

    Two runs at the same time and a missed run do no harm: each trial is taken
    on its own, and the next run does the rest.
    """
    settings = get_settings()
    clock = build_clock()
    email_sender = build_email_sender(settings, clock)
    if email_sender is None:
        # INFO: production gets one warning at the start of the worker.
        logger.info("No trial ending email was sent: email is off")
        return

    async def send_emails(_database_session: AsyncSession) -> TrialEndingEmailRun:
        # The session of `run_async` stays unused, so it holds no connection.
        return await send_due_trial_ending_emails(
            get_worker_session_factory(),
            email_sender=email_sender,
            frontend_base_url=settings.frontend_base_url,
            clock=clock,
        )

    run = run_async(
        send_emails, timeout_seconds=SEND_TRIAL_ENDING_EMAILS_TIMEOUT_SECONDS
    )
    logger.info(
        "Trial ending emails were handled",
        extra={
            "sent_count": run.sent_count,
            "refused_count": run.refused_count,
            "temporary_problem_count": run.temporary_problem_count,
            "stop_reason": run.stop_reason,
        },
    )
