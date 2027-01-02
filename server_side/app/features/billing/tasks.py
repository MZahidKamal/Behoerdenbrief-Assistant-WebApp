"""Background jobs of the `billing` feature (ARCHITECTURE §7.6).

Beat sends them. Their times are in `BEAT_SCHEDULE` (`app/worker/celery_app.py`).
"""

import logging
from collections.abc import Awaitable, Callable
from functools import partial
from uuid import UUID

from celery import Task
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import is_lost_database_connection
from app.core.date_and_time import Clock, SystemClock
from app.core.exceptions import TemporaryError
from app.core.identity_data_retention import IdentityDataRetention
from app.features.billing import (
    payment_end_service,
    payment_state_service,
    service,
)
from app.features.billing.constants import (
    END_PAYMENTS_TASK_NAME,
    PROCESS_STRIPE_EVENT_TASK_NAME,
    REPAIR_PAYMENTS_OF_USER_TASK_NAME,
    REPAIR_PAYMENTS_TASK_NAME,
)
from app.features.billing.payment_end_service import PaymentEndRun
from app.features.billing.payment_state_service import RepairResult
from app.features.billing.stripe_price_service import (
    StripePriceRun,
    create_missing_prices,
)
from app.features.billing.trial_ending_email_service import (
    TrialEndingEmailRun,
    send_due_trial_ending_emails,
)
from app.integrations.email.base import EmailSender
from app.integrations.email.mailjet import create_email_sender
from app.integrations.payment.base import (
    PaymentAdapter,
    PaymentEvent,
    PaymentProviderError,
)
from app.integrations.payment.stripe_payment import create_payment_adapter
from app.worker.background_tasks import add_jitter
from app.worker.celery_app import (
    CREATE_MISSING_STRIPE_PRICES_TASK_NAME,
    EXPIRE_TRIALS_TASK_NAME,
    SEND_TRIAL_ENDING_EMAILS_TASK_NAME,
    celery_app,
)
from app.worker.task_base import (
    TaskTimeLimitExceededError,
    get_worker_session_factory,
    run_async,
)

# Enough for one UPDATE over an index, also when the database is slow.
EXPIRE_TRIALS_TIMEOUT_SECONDS = 60.0

# The hard limit of Celery. It ends a run that hangs.
EXPIRE_TRIALS_TIME_LIMIT_SECONDS = 2 * 60

# Enough for `MAXIMUM_EMAILS_PER_RUN` calls that all wait until their limit (30
# seconds). It is far shorter than `CLAIM_DURATION`, so a run has always ended
# before another one may take its trial.
SEND_TRIAL_ENDING_EMAILS_TIMEOUT_SECONDS = 8 * 60.0
SEND_TRIAL_ENDING_EMAILS_TIME_LIMIT_SECONDS = 10 * 60

# Enough for three prices in a row whose calls all wait until their limit. Each
# price is saved on its own, so the next run only does what is left.
CREATE_MISSING_STRIPE_PRICES_TIMEOUT_SECONDS = 5 * 60.0
CREATE_MISSING_STRIPE_PRICES_TIME_LIMIT_SECONDS = 6 * 60

# The work for one customer has two or three calls, each of at most 10 seconds.
PAYMENT_STATE_TIMEOUT_SECONDS = 60.0
PAYMENT_STATE_TIME_LIMIT_SECONDS = 90

# The last delay is longer, because Stripe can be down for some minutes. All of them
# together are far below the hour after which Redis gives a message out again.
PAYMENT_RETRY_DELAYS_SECONDS = (10.0, 60.0, 5 * 60.0)

# Normally one user takes about a second. A run that reaches the limit has saved all
# users before, and the next one goes on with the others.
REPAIR_PAYMENTS_TIMEOUT_SECONDS = 20 * 60.0
REPAIR_PAYMENTS_TIME_LIMIT_SECONDS = 22 * 60

# Shorter than the 10 minutes between two runs. Each account is saved alone, so the
# next run goes on with the others.
END_PAYMENTS_TIMEOUT_SECONDS = 8 * 60.0
END_PAYMENTS_TIME_LIMIT_SECONDS = 9 * 60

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


def build_payment_adapter(settings: Settings) -> PaymentAdapter | None:
    """Build the real payment adapter. It makes no call.

    Args:
        settings: The app settings.

    Returns:
        The adapter, or `None` when payments are off. Tests replace this
        function.
    """
    return create_payment_adapter(settings)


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


@celery_app.task(
    name=CREATE_MISSING_STRIPE_PRICES_TASK_NAME,
    shared=False,
    time_limit=CREATE_MISSING_STRIPE_PRICES_TIME_LIMIT_SECONDS,
)
def create_missing_stripe_prices() -> None:
    """Create every missing product and price of the paid plans in Stripe.

    Two runs at the same time and a missed run do no harm: Stripe gets our own
    ids, and the next run does the rest.
    """
    payment_adapter = build_payment_adapter(get_settings())
    if payment_adapter is None:
        # INFO: production gets one warning at the start of the worker.
        logger.info("No Stripe price was created: payments are off")
        return

    async def create_prices(_database_session: AsyncSession) -> StripePriceRun:
        # The session of `run_async` stays unused, so it holds no connection.
        return await create_missing_prices(
            get_worker_session_factory(), payment_adapter
        )

    run = run_async(
        create_prices, timeout_seconds=CREATE_MISSING_STRIPE_PRICES_TIMEOUT_SECONDS
    )
    logger.info(
        "Missing Stripe prices were handled",
        extra={
            "synced_count": run.synced_count,
            "failed_count": run.failed_count,
            "temporary_problem_count": run.temporary_problem_count,
            "stop_reason": run.stop_reason,
        },
    )


@celery_app.task(
    name=PROCESS_STRIPE_EVENT_TASK_NAME,
    bind=True,
    shared=False,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=len(PAYMENT_RETRY_DELAYS_SECONDS),
    time_limit=PAYMENT_STATE_TIME_LIMIT_SECONDS,
)
def process_stripe_event(
    task: Task[[str, str, str], None], event_id: str, event_type: str, customer_id: str
) -> None:
    """Make the rows of one customer equal to Stripe after an event.

    A second run of the same event changes nothing. When every try fails, the next
    hourly repair does the work.

    Args:
        task: The running task.
        event_id: The event at Stripe.
        event_type: The kind of the event.
        customer_id: The customer at Stripe.
    """
    event = PaymentEvent(
        event_id=event_id, event_type=event_type, customer_id=customer_id
    )
    _run_payment_work(
        task,
        lambda payment_adapter, retention: payment_state_service.process_event(
            get_worker_session_factory(),
            payment_adapter,
            event,
            identity_data_retention=retention,
            clock=build_clock(),
        ),
        # A message that comes a second time has the same event id, so this is enough
        # to find the event in the dashboard.
        log_fields={"provider_ids": [event_id]},
    )


@celery_app.task(
    name=REPAIR_PAYMENTS_OF_USER_TASK_NAME,
    bind=True,
    shared=False,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=len(PAYMENT_RETRY_DELAYS_SECONDS),
    time_limit=PAYMENT_STATE_TIME_LIMIT_SECONDS,
)
def repair_payments_of_user(task: Task[[str], None], user_id_text: str) -> None:
    """Make the rows of one user equal to Stripe, because an event can be lost.

    Args:
        task: The running task.
        user_id_text: The account.
    """
    user_id = UUID(user_id_text)
    _run_payment_work(
        task,
        lambda payment_adapter, retention: payment_state_service.repair_user(
            get_worker_session_factory(),
            payment_adapter,
            user_id,
            identity_data_retention=retention,
            clock=build_clock(),
        ),
        log_fields={},
    )


@celery_app.task(
    name=REPAIR_PAYMENTS_TASK_NAME,
    shared=False,
    time_limit=REPAIR_PAYMENTS_TIME_LIMIT_SECONDS,
)
def repair_payments() -> None:
    """Make the rows of all users equal to Stripe who were not checked lately.

    A missed run and two runs at once do no harm: each user is saved alone, and the
    next run does the rest.
    """
    settings = get_settings()
    payment_adapter = build_payment_adapter(settings)
    if payment_adapter is None:
        # INFO: production gets one warning at the start of the worker.
        logger.info("No payment was repaired: payments are off")
        return

    async def repair(_database_session: AsyncSession) -> RepairResult:
        # The session of `run_async` stays unused, so it holds no connection.
        return await payment_state_service.repair_due_users(
            get_worker_session_factory(),
            payment_adapter,
            identity_data_retention=IdentityDataRetention.from_settings(settings),
            clock=build_clock(),
        )

    result = run_async(repair, timeout_seconds=REPAIR_PAYMENTS_TIMEOUT_SECONDS)
    logger.info(
        "Payments were compared with Stripe",
        extra={
            "checked_count": result.checked_count,
            "failed_count": result.failed_count,
        },
    )


@celery_app.task(
    name=END_PAYMENTS_TASK_NAME,
    shared=False,
    time_limit=END_PAYMENTS_TIME_LIMIT_SECONDS,
)
def end_payments_of_deleted_accounts() -> None:
    """End the subscriptions of deleted accounts and remove their payment methods.

    The deletion of an account sends this task, and Beat sends it too. So a lost
    task does no harm. Two runs at once never work on the same account.
    """
    settings = get_settings()
    clock = build_clock()
    payment_adapter = build_payment_adapter(settings)

    async def close_accounts(_database_session: AsyncSession) -> int:
        # The session of `run_async` stays unused, so it holds no connection.
        return await payment_end_service.close_accounts_without_customer(
            get_worker_session_factory(), clock=clock
        )

    if payment_adapter is None:
        # INFO: production gets one warning at the start of the worker.
        closed_count = run_async(
            close_accounts, timeout_seconds=END_PAYMENTS_TIMEOUT_SECONDS
        )
        logger.info(
            "No payments were ended at Stripe: payments are off",
            extra={"ended_count": closed_count},
        )
        return

    async def end_payments(_database_session: AsyncSession) -> PaymentEndRun:
        return await payment_end_service.end_payments_of_deleted_accounts(
            get_worker_session_factory(),
            payment_adapter,
            identity_data_retention=IdentityDataRetention.from_settings(settings),
            clock=clock,
        )

    run = run_async(end_payments, timeout_seconds=END_PAYMENTS_TIMEOUT_SECONDS)
    logger.info(
        "Payments of deleted accounts were handled",
        extra={
            "ended_count": run.ended_count,
            "waiting_count": run.waiting_count,
            "failed_count": run.failed_count,
        },
    )


def _run_payment_work(
    task: Task[..., None],
    do_work: Callable[[PaymentAdapter, IdentityDataRetention], Awaitable[None]],
    *,
    log_fields: dict[str, object],
) -> None:
    settings = get_settings()
    payment_adapter = build_payment_adapter(settings)
    if payment_adapter is None:
        logger.warning("A payment was not saved: payments are off", extra=log_fields)
        return

    async def work(_database_session: AsyncSession) -> None:
        # The session of `run_async` stays unused, so it holds no connection.
        await do_work(payment_adapter, IdentityDataRetention.from_settings(settings))

    try:
        run_async(work, timeout_seconds=PAYMENT_STATE_TIMEOUT_SECONDS)
    except Exception as error:
        if _is_temporary(error):
            _try_again(task, error, log_fields)
            return
        if isinstance(error, PaymentProviderError):
            # A wrong key or a customer that somebody has deleted. A second try
            # gives the same answer, and the hourly repair tries it again.
            logger.error(  # noqa: TRY400  (the traceback says nothing more)
                "Stripe refuses to show the payments of a customer",
                extra={
                    **log_fields,
                    **payment_state_service.describe_provider_error(error),
                },
            )
            return
        raise


def _is_temporary(error: Exception) -> bool:
    # `OSError`: the database does not accept a connection.
    return isinstance(
        error, TemporaryError | TaskTimeLimitExceededError | OSError
    ) or is_lost_database_connection(error)


def _try_again(
    task: Task[..., None], error: Exception, log_fields: dict[str, object]
) -> None:
    fields = {**log_fields, "error_type": type(error).__name__}
    tries_so_far = task.request.retries
    if tries_so_far >= len(PAYMENT_RETRY_DELAYS_SECONDS):
        logger.warning("A payment waits for the hourly repair", extra=fields)
        return
    delay_seconds = add_jitter(PAYMENT_RETRY_DELAYS_SECONDS[tries_so_far])
    logger.warning(
        "A payment could not be saved and will be tried again",
        extra={**fields, "retry_in_seconds": delay_seconds},
    )
    # Celery gets no error here, so the message in Redis does not show its text.
    raise task.retry(countdown=delay_seconds, throw=False) from None
