"""Tell users by email that their trial ends soon (PRD B-09, ARCHITECTURE §7.6).

The host can be off for hours, so the job runs every hour of the day and does
only what is due. For each user it takes the trial in a short transaction, sends
without an open transaction, and saves the result in a second one. This is the
pattern of `restart_due_web_pages` (knowledge): the time of the next try moves
on before the work starts.

A worker that stops between the answer of the provider and the second
transaction leaves the trial unsaved. The user can get a second email then.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from pydantic import HttpUrl
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import open_own_transaction
from app.core.date_and_time import BERLIN_TIME_ZONE, Clock
from app.features.billing import trial_ending_email_repository as repository
from app.features.billing.subscription_page import build_subscription_page_url
from app.features.billing.trial_ending_email_repository import DueTrial, TrialClaim
from app.features.users import service as users_service
from app.integrations.email.base import (
    EmailMessage,
    EmailOutcome,
    EmailResult,
    EmailSender,
)

logger = logging.getLogger(__name__)

# The text of the email names these days too.
TRIAL_ENDING_NOTICE_PERIOD: Final = timedelta(days=3)

# Nobody gets an email at night. Beat plans a run at each of these hours.
FIRST_SENDING_HOUR: Final = 8
LAST_SENDING_HOUR: Final = 20

# 13 runs a day give at most 130 emails. Mailjet Free has 200 a day, and the
# codes for registration and login need the rest.
MAXIMUM_EMAILS_PER_RUN: Final = 10

# Shorter than the hour between two runs, and far longer than one run
# (`SEND_TRIAL_ENDING_EMAILS_TIME_LIMIT_SECONDS`).
CLAIM_DURATION: Final = timedelta(minutes=50)

MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW: Final = 3

# The claim never waits for a lock. Only the save of a result can wait, and it is
# worth a while: without it the user would get a second email.
_LOCK_TIMEOUT: Final = timedelta(seconds=20)

TRIAL_ENDING_EMAIL_SUBJECT: Final = (
    "আপনার ফ্রি ট্রায়াল শীঘ্রই শেষ হবে · Your free trial ends soon"
)
_TRIAL_ENDING_EMAIL_TEXT: Final = """\
হ্যালো,

Behördenbrief Assistant-এ আপনার ফ্রি ট্রায়াল আগামী ৩ দিনের মধ্যে শেষ হবে।

এরপর আপনার অ্যাকাউন্ট শুধু দেখার জন্য থাকবে:
- আপনার চিঠি, ব্যাখ্যা ও উত্তরগুলো থাকবে। আপনি সেগুলো দেখতে পারবেন।
- নতুন চিঠি আপলোড করতে বা নতুন উত্তর তৈরি করতে একটি প্ল্যান লাগবে।
আপনি কিছু না করলে কোনো টাকা কাটা হবে না।

আপনার প্ল্যান এখানে দেখুন:
{subscription_page_url}

এই ইমেইলটি অ্যাপ থেকে নিজে নিজে পাঠানো হয়েছে।

---

Hello,

Your free trial of Behördenbrief Assistant ends within the next 3 days.

After that, your account is read-only:
- Your letters, explanations and replies stay. You can still view them.
- You need a plan to upload new letters or to create new replies.
If you do nothing, you will not be charged.

See your plan here:
{subscription_page_url}

This email was sent automatically by the app.
"""


class RunStopReason(StrEnum):
    """Why a run ended before all due emails were tried."""

    EMAIL_LIMIT_OF_RUN = "email_limit_of_run"
    ACCOUNT_LIMIT_REACHED = "account_limit_reached"
    TEMPORARY_PROBLEMS = "temporary_problems"
    ACCOUNT_REFUSED = "account_refused"


@dataclass(kw_only=True)
class TrialEndingEmailRun:
    """What one run has done.

    Attributes:
        sent_count: The emails that the provider has accepted.
        refused_count: The emails that are never tried again.
        temporary_problem_count: The emails that a later run tries again.
        stop_reason: Why the run stopped early, or `None`.
    """

    sent_count: int = 0
    refused_count: int = 0
    temporary_problem_count: int = 0
    stop_reason: RunStopReason | None = None


@dataclass(frozen=True, kw_only=True)
class _ClaimedEmail:
    claim: TrialClaim
    recipient_address: str


def build_trial_ending_email(
    claim: TrialClaim, recipient_address: str, frontend_base_url: HttpUrl
) -> EmailMessage:
    """Build the email. It is the same for everybody except for the address.

    Args:
        claim: The claimed trial. Its id is the name of this email, so the
            provider should not send it twice.
        recipient_address: The address of the user.
        frontend_base_url: The address of the web app.

    Returns:
        The email, with the Bengali text first. The app does not know the
        language of the user.
    """
    subscription_page_url = build_subscription_page_url(frontend_base_url)
    return EmailMessage(
        recipient_address=recipient_address,
        subject=TRIAL_ENDING_EMAIL_SUBJECT,
        text=_TRIAL_ENDING_EMAIL_TEXT.format(
            subscription_page_url=subscription_page_url
        ),
        repeat_key=f"trial-ending-{claim.subscription_id}",
    )


def is_sending_time(now: datetime) -> bool:
    """Tell whether emails may be sent now.

    A run can wait in the queue while the worker is off or busy, and a person can
    start the job by hand. So the time of the plan alone is not enough.

    Args:
        now: The current time.

    Returns:
        `True` from 08:00 until just before 21:00 in Berlin. The run of 20:00
        needs some minutes.
    """
    berlin_hour = now.astimezone(BERLIN_TIME_ZONE).hour
    return FIRST_SENDING_HOUR <= berlin_hour <= LAST_SENDING_HOUR


async def send_due_trial_ending_emails(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    email_sender: EmailSender,
    frontend_base_url: HttpUrl,
    clock: Clock,
) -> TrialEndingEmailRun:
    """Send the email to every user whose trial ends soon.

    Args:
        session_factory: Gives the short sessions of the run.
        email_sender: Sends the emails.
        frontend_base_url: The address of the web app, for the link.
        clock: Gives "now", new for each user.

    Returns:
        What the run has done.
    """
    run = TrialEndingEmailRun()
    if not is_sending_time(clock.now()):
        return run

    tried_count = 0
    problems_in_a_row = 0
    for due_trial in await _list_due_trials(session_factory, clock):
        if tried_count == MAXIMUM_EMAILS_PER_RUN:
            run.stop_reason = RunStopReason.EMAIL_LIMIT_OF_RUN
            break
        claimed_email = await _claim_email(session_factory, due_trial, clock)
        if claimed_email is None:
            # It does not count: the trial of a deleted account stays in the list
            # until its end, and such trials must not fill the run.
            continue

        # No transaction and no lock is open during the call.
        tried_count += 1
        result = await email_sender.send_email(
            build_trial_ending_email(
                claimed_email.claim, claimed_email.recipient_address, frontend_base_url
            )
        )
        await _save_result(session_factory, claimed_email.claim, result, clock)
        _count_result(run, result)

        if result.outcome != EmailOutcome.TEMPORARY_PROBLEM:
            problems_in_a_row = 0
        else:
            problems_in_a_row += 1
        run.stop_reason = _find_stop_reason(result, problems_in_a_row)
        if run.stop_reason is not None:
            break
    return run


async def _list_due_trials(
    session_factory: async_sessionmaker[AsyncSession], clock: Clock
) -> list[DueTrial]:
    now = clock.now()
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        return await repository.list_due_trials(
            database_session, now=now, ends_until=now + TRIAL_ENDING_NOTICE_PERIOD
        )


async def _claim_email(
    session_factory: async_sessionmaker[AsyncSession],
    due_trial: DueTrial,
    clock: Clock,
) -> _ClaimedEmail | None:
    # The account comes first, as in every transaction (MEMORY D-228). Both locks
    # never wait, so a busy row is only left for the next run.
    now = clock.now()
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        recipient_address = await users_service.lock_email_of_active_account(
            database_session, due_trial.user_id
        )
        if recipient_address is None:
            return None
        claim = await repository.claim_trial(
            database_session,
            due_trial.id,
            now=now,
            ends_until=now + TRIAL_ENDING_NOTICE_PERIOD,
            claimed_until=now + CLAIM_DURATION,
        )
    if claim is None:
        return None
    return _ClaimedEmail(claim=claim, recipient_address=recipient_address)


async def _save_result(
    session_factory: async_sessionmaker[AsyncSession],
    claim: TrialClaim,
    result: EmailResult,
    clock: Clock,
) -> None:
    now = clock.now()
    async with open_own_transaction(
        session_factory, lock_timeout=_LOCK_TIMEOUT
    ) as database_session:
        if result.outcome == EmailOutcome.ACCEPTED:
            await repository.set_email_sent(
                database_session, claim.subscription_id, now
            )
        else:
            await repository.set_next_attempt_of_claim(
                database_session, claim, _get_next_attempt_at(claim, result, now)
            )


def _get_next_attempt_at(
    claim: TrialClaim, result: EmailResult, now: datetime
) -> datetime | None:
    if result.outcome == EmailOutcome.ACCOUNT_REFUSED:
        # The user is not the reason, so the trial is given back.
        return claim.previous_next_attempt_at
    if result.outcome == EmailOutcome.EMAIL_REFUSED:
        # Never due again. A longer trial would give the email a new chance.
        return claim.trial_ends_at
    return min(
        max(claim.claimed_until, now + (result.retry_after or timedelta(0))),
        claim.trial_ends_at,
    )


def _count_result(run: TrialEndingEmailRun, result: EmailResult) -> None:
    # No log line names the user or the trial (SECURITY §15).
    if result.outcome == EmailOutcome.ACCEPTED:
        run.sent_count += 1
    elif result.outcome == EmailOutcome.TEMPORARY_PROBLEM:
        run.temporary_problem_count += 1
    elif result.outcome == EmailOutcome.EMAIL_REFUSED:
        run.refused_count += 1
        logger.warning(
            "An email about the end of a trial was refused and is not tried again.",
            extra={"error_code": result.error_code},
        )
    else:
        logger.error(
            "The email provider refuses our account. No email can be sent.",
            extra={"error_code": result.error_code},
        )


def _find_stop_reason(
    result: EmailResult, problems_in_a_row: int
) -> RunStopReason | None:
    if result.outcome == EmailOutcome.ACCOUNT_REFUSED:
        return RunStopReason.ACCOUNT_REFUSED
    if result.is_account_limit_reached:
        return RunStopReason.ACCOUNT_LIMIT_REACHED
    if problems_in_a_row == MAXIMUM_TEMPORARY_PROBLEMS_IN_A_ROW:
        return RunStopReason.TEMPORARY_PROBLEMS
    return None
