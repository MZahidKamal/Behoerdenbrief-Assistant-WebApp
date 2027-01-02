"""Task tests: the hourly job `send_trial_ending_emails` (T-314).

The database is the TestDB with committed rows. The email sender is a fake, and
the clock stands still until a test moves it.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
import pytest
from pydantic import HttpUrl, SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.billing import tasks
from app.features.billing.models import Subscription
from app.features.billing.trial_ending_email_repository import claim_trial
from app.features.billing.trial_ending_email_service import (
    CLAIM_DURATION,
    MAXIMUM_EMAILS_PER_RUN,
    TRIAL_ENDING_NOTICE_PERIOD,
    RunStopReason,
    TrialEndingEmailRun,
    send_due_trial_ending_emails,
)
from app.features.users.models import User
from app.integrations.email.base import EmailMessage, EmailOutcome, EmailResult
from app.integrations.email.fake import FakeEmailSender
from app.integrations.email.mailjet import EMAIL_REQUEST_TIMEOUT_SECONDS
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush, add_subscription_of_user
from tests.support.manual_clock import ManualClock
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("billing")]

WHO_STORY = "B-09"
RESULT_STORY = "ARCHITECTURE §7.6"
LOG_STORY = "SECURITY §15"

# 12:00 in Berlin.
NOW = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)
TOMORROW = NOW + timedelta(days=1)
ONE_MOMENT = timedelta(microseconds=1)
FRONTEND_BASE_URL = HttpUrl("https://app.example.test/")

ACCEPTED = EmailResult(outcome=EmailOutcome.ACCEPTED)
TEMPORARY = EmailResult(outcome=EmailOutcome.TEMPORARY_PROBLEM)
LIMIT_REACHED = EmailResult(
    outcome=EmailOutcome.TEMPORARY_PROBLEM, is_account_limit_reached=True
)
EMAIL_REFUSED = EmailResult(outcome=EmailOutcome.EMAIL_REFUSED, error_code="mj-0013")
ACCOUNT_REFUSED = EmailResult(
    outcome=EmailOutcome.ACCOUNT_REFUSED, error_code="mj-0015"
)


class ScriptedEmailSender(FakeEmailSender):
    """A fake that gives one planned result after the other.

    Attributes:
        results: The next results. Without one the email is accepted.
        during_call: Runs once in the middle of the next call.
        call_seconds: How long each call takes.
    """

    def __init__(self, *results: EmailResult, call_seconds: float = 0) -> None:
        super().__init__()
        self.results = list(results)
        self.call_seconds = call_seconds
        self.during_call: Callable[[], Awaitable[object]] | None = None

    async def send_email(self, message: EmailMessage) -> EmailResult:
        """Record the email, run the planned step and give the next result."""
        await super().send_email(message)
        during_call, self.during_call = self.during_call, None
        if during_call is not None:
            await during_call()
        await asyncio.sleep(self.call_seconds)
        return self.results.pop(0) if self.results else ACCEPTED


@dataclass
class World:
    """The TestDB, the clock and the sender of one test."""

    database_url: SecretStr
    clock: ManualClock = field(default_factory=lambda: ManualClock(NOW))
    sender: ScriptedEmailSender = field(default_factory=ScriptedEmailSender)

    async def run_job(
        self, sender: ScriptedEmailSender | None = None
    ) -> TrialEndingEmailRun:
        """Run the service like one worker process, with its own connections."""
        engine = create_database_engine(self.database_url)
        try:
            return await send_due_trial_ending_emails(
                create_session_factory(engine),
                email_sender=sender or self.sender,
                frontend_base_url=FRONTEND_BASE_URL,
                clock=self.clock,
            )
        finally:
            await engine.dispose()

    def run(self) -> TrialEndingEmailRun:
        """Run the service from a synchronous test."""
        return asyncio.run(self.run_job())

    def change(self, statement: object) -> None:
        """Run one statement and commit it."""
        asyncio.run(self.change_async(statement))

    async def change_async(self, statement: object) -> None:
        """Run one statement in its own connection. It never waits for a lock."""

        async def execute(session: AsyncSession) -> None:
            await session.execute(select(func.set_config("lock_timeout", "1s", True)))
            await session.execute(statement)  # type: ignore[call-overload]  # any one

        await use_own_session(self.database_url, execute)

    def read_values(self, trial_id: UUID) -> tuple[datetime | None, datetime | None]:
        """Read when the email was sent and when it can be tried again."""

        async def read(
            session: AsyncSession,
        ) -> tuple[datetime | None, datetime | None]:
            trial = await session.get_one(Subscription, trial_id)
            return (
                trial.trial_ending_email_sent_at,
                trial.trial_ending_email_next_attempt_at,
            )

        return asyncio.run(use_own_session(self.database_url, read))


@dataclass(frozen=True)
class SavedTrial:
    """The ids of a saved trial and the address of its user."""

    id: UUID
    user_id: UUID
    email: str


@pytest.fixture
def world(worker_runtime_on_test_database: SecretStr) -> World:
    """Give the parts around the job, on the empty TestDB."""
    return World(worker_runtime_on_test_database)


def _add_trial(
    world: World,
    *,
    ends_at: datetime = TOMORROW,
    user_values: dict[str, object] | None = None,
    subscription_status: str = "trialing",
    other_subscription_status: str | None = None,
    sent_at: datetime | None = None,
    next_attempt_at: datetime | None = None,
) -> SavedTrial:
    async def save(session: AsyncSession) -> SavedTrial:
        user = build_user(**({"account_status": "active"} | (user_values or {})))
        await add_and_flush(session, user)
        trial = await add_subscription_of_user(
            session,
            user.id,
            subscription_status,
            current_period_end=ends_at,
            trial_ending_email_sent_at=sent_at,
            trial_ending_email_next_attempt_at=next_attempt_at,
        )
        if other_subscription_status is not None:
            await add_subscription_of_user(session, user.id, other_subscription_status)
        assert user.email is not None
        return SavedTrial(trial.id, user.id, user.email)

    return asyncio.run(use_own_session(world.database_url, save))


def _list_recipients(sender: FakeEmailSender) -> list[str]:
    return [message.recipient_address for message in sender.sent_messages]


# Who gets the email.


def test_user_gets_one_email_and_the_time_is_saved(world: World) -> None:
    allure.dynamic.story(WHO_STORY)
    trial = _add_trial(world)

    first_run = world.run()
    world.clock.move_forward(timedelta(hours=1))
    second_run = world.run()

    assert first_run == TrialEndingEmailRun(sent_count=1)
    assert second_run == TrialEndingEmailRun()
    (message,) = world.sender.sent_messages
    assert message.recipient_address == trial.email
    assert message.repeat_key == f"trial-ending-{trial.id}"
    assert message.attachment is None
    assert world.read_values(trial.id) == (NOW, None)


@pytest.mark.parametrize(
    "now",
    [
        NOW,
        # 12:00 in Berlin on the day before each change of the clock.
        datetime(2026, 3, 28, 11, 0, tzinfo=UTC),
        datetime(2026, 10, 24, 10, 0, tzinfo=UTC),
    ],
    ids=["summer", "before-the-short-day", "before-the-long-day"],
)
@pytest.mark.parametrize(
    ("time_to_the_end", "is_due"),
    [
        (TRIAL_ENDING_NOTICE_PERIOD + ONE_MOMENT, False),
        (TRIAL_ENDING_NOTICE_PERIOD, True),
        (ONE_MOMENT, True),
        (timedelta(0), False),
        (-ONE_MOMENT, False),
    ],
)
def test_only_a_trial_that_ends_in_the_next_three_days_is_due(
    world: World, now: datetime, time_to_the_end: timedelta, *, is_due: bool
) -> None:
    allure.dynamic.story(WHO_STORY)
    world.clock = ManualClock(now)
    _add_trial(world, ends_at=now + time_to_the_end)

    assert world.run().sent_count == int(is_due)


@pytest.mark.parametrize(
    ("trial_values", "is_due"),
    [
        pytest.param({"subscription_status": "expired"}, False, id="expired"),
        pytest.param({"sent_at": NOW}, False, id="already-sent"),
        pytest.param({"other_subscription_status": "active"}, False, id="paid"),
        pytest.param(
            {"other_subscription_status": "past_due"}, False, id="failed-payment"
        ),
        pytest.param(
            {"other_subscription_status": "canceled"}, True, id="plan-is-over"
        ),
        pytest.param(
            {"user_values": {"account_status": "registered"}}, False, id="no-code-yet"
        ),
        pytest.param(
            {"user_values": {"account_status": "verified"}}, False, id="no-profile"
        ),
        pytest.param(
            {"user_values": {"account_status": "deleted", "deleted_at": NOW}},
            False,
            id="deleted",
        ),
    ],
)
def test_only_the_right_users_get_the_email(
    world: World, trial_values: dict[str, object], *, is_due: bool
) -> None:
    allure.dynamic.story(WHO_STORY)
    trial = _add_trial(world, **trial_values)  # type: ignore[arg-type]  # mixed values
    before = world.read_values(trial.id)

    run = world.run()

    assert run.sent_count == int(is_due)
    if not is_due:
        assert world.read_values(trial.id) == before


def test_trials_of_deleted_accounts_do_not_fill_the_run(world: World) -> None:
    allure.dynamic.story(WHO_STORY)
    for _ in range(MAXIMUM_EMAILS_PER_RUN + 1):
        _add_trial(
            world,
            ends_at=NOW + timedelta(hours=1),
            user_values={"account_status": "deleted", "deleted_at": NOW},
        )
    active_trial = _add_trial(world)

    world.run()

    assert _list_recipients(world.sender) == [active_trial.email]


@pytest.mark.parametrize(
    ("now", "is_sending_time"),
    [
        # Summer: Berlin is 2 hours before UTC.
        (datetime(2026, 7, 1, 5, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 7, 1, 6, 0, tzinfo=UTC), True),
        (datetime(2026, 7, 1, 18, 0, tzinfo=UTC), True),
        (datetime(2026, 7, 1, 18, 59, 59, tzinfo=UTC), True),
        (datetime(2026, 7, 1, 19, 0, tzinfo=UTC), False),
        # Winter: 1 hour.
        (datetime(2026, 1, 15, 6, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 1, 15, 7, 0, tzinfo=UTC), True),
        (datetime(2026, 1, 15, 19, 59, 59, tzinfo=UTC), True),
        (datetime(2026, 1, 15, 20, 0, tzinfo=UTC), False),
        # The days of the change, already with the new time.
        (datetime(2026, 3, 29, 5, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 3, 29, 6, 0, tzinfo=UTC), True),
        (datetime(2026, 10, 25, 6, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 10, 25, 7, 0, tzinfo=UTC), True),
    ],
)
def test_missed_run_sends_nothing_at_night(
    world: World, now: datetime, *, is_sending_time: bool
) -> None:
    allure.dynamic.story(RESULT_STORY)
    world.clock = ManualClock(now)
    trial = _add_trial(world, ends_at=now + timedelta(days=1))

    run = world.run()

    assert run == TrialEndingEmailRun(sent_count=int(is_sending_time))
    assert (world.read_values(trial.id) == (None, None)) is not is_sending_time


# After a pause (MEMORY D-284).


@pytest.mark.parametrize(
    ("pause", "expected_hours"),
    [(timedelta(hours=1), [2, 73]), (timedelta(days=3), [73, 74, 144])],
)
def test_first_run_after_a_pause_reminds_only_trials_that_still_run(
    world: World, pause: timedelta, expected_hours: list[int]
) -> None:
    allure.dynamic.story("MEMORY D-284")
    # The hours from the last run to the end of each trial. After three days, the
    # trial of the hour 2 has ended, and a notice would come too late.
    trials = {
        hours: _add_trial(world, ends_at=NOW + timedelta(hours=hours))
        for hours in (2, 73, 74, 144, 145)
    }
    world.clock.move_forward(pause)

    world.run()
    world.run()

    assert _list_recipients(world.sender) == [
        trials[hours].email for hours in expected_hours
    ]


def test_trial_of_a_run_that_ended_in_the_middle_is_taken_again(world: World) -> None:
    allure.dynamic.story("MEMORY D-284")
    first_trial = _add_trial(world, ends_at=TOMORROW)
    second_trial = _add_trial(world, ends_at=TOMORROW + timedelta(hours=1))

    async def end_the_run() -> None:
        raise RuntimeError("The run ends here.")

    world.sender.during_call = end_the_run
    with pytest.raises(RuntimeError, match="The run ends here"):
        world.run()

    # The next planned run comes one hour later.
    world.clock.move_forward(timedelta(hours=1))
    next_run = world.run()

    assert next_run == TrialEndingEmailRun(sent_count=2)
    for trial in (first_trial, second_trial):
        assert world.read_values(trial.id) == (NOW + timedelta(hours=1), None)


# The results of the sender.


@pytest.mark.parametrize(
    ("retry_after", "expected_wait"),
    [
        (None, CLAIM_DURATION),
        (timedelta(minutes=10), CLAIM_DURATION),
        (timedelta(hours=2), timedelta(hours=2)),
        # Never later than the end of the trial.
        (timedelta(days=1, seconds=1), timedelta(days=1)),
    ],
)
def test_temporary_problem_waits_for_the_later_time(
    world: World, retry_after: timedelta | None, expected_wait: timedelta
) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world, ends_at=TOMORROW)
    world.sender.results = [
        EmailResult(outcome=EmailOutcome.TEMPORARY_PROBLEM, retry_after=retry_after)
    ]

    run = world.run()

    assert run == TrialEndingEmailRun(temporary_problem_count=1)
    assert world.read_values(trial.id) == (None, NOW + expected_wait)


def test_email_is_tried_again_exactly_when_the_claim_has_ended(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world)
    world.sender.results = [TEMPORARY]
    world.run()

    world.clock.move_forward(CLAIM_DURATION - ONE_MOMENT)
    early_run = world.run()
    world.clock.move_forward(ONE_MOMENT)
    next_run = world.run()

    assert early_run == TrialEndingEmailRun()
    assert next_run == TrialEndingEmailRun(sent_count=1)
    assert world.read_values(trial.id) == (NOW + CLAIM_DURATION, None)


def test_refused_email_is_never_tried_again(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(RESULT_STORY)
    refused_trial = _add_trial(world, ends_at=TOMORROW)
    other_trial = _add_trial(world, ends_at=TOMORROW + timedelta(hours=1))
    world.sender.results = [EMAIL_REFUSED]

    with caplog.at_level(logging.WARNING, logger="app"):
        run = world.run()
        world.clock.move_forward(timedelta(hours=8))
        later_run = world.run()

    # The next user still gets the email.
    assert run == TrialEndingEmailRun(sent_count=1, refused_count=1)
    assert later_run == TrialEndingEmailRun()
    assert world.read_values(refused_trial.id) == (None, TOMORROW)
    assert world.read_values(other_trial.id) == (NOW, None)
    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert vars(record).get("error_code") == "mj-0013"


def test_longer_trial_gives_a_refused_email_a_new_chance(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world, ends_at=TOMORROW)
    world.sender.results = [EMAIL_REFUSED]
    world.run()

    world.change(
        update(Subscription).values(current_period_end=TOMORROW + timedelta(days=2))
    )
    world.clock.move_forward(timedelta(days=1))
    run = world.run()

    assert run == TrialEndingEmailRun(sent_count=1)
    assert world.read_values(trial.id) == (TOMORROW, None)


@pytest.mark.parametrize("value_before", [None, NOW - timedelta(hours=3)])
def test_refused_account_stops_the_run_and_changes_no_trial(
    world: World, caplog: pytest.LogCaptureFixture, value_before: datetime | None
) -> None:
    allure.dynamic.story(RESULT_STORY)
    trials = [_add_trial(world, next_attempt_at=value_before) for _ in range(3)]
    world.sender.results = [ACCOUNT_REFUSED]

    with caplog.at_level(logging.WARNING, logger="app"):
        run = world.run()

    assert run == TrialEndingEmailRun(stop_reason=RunStopReason.ACCOUNT_REFUSED)
    assert len(world.sender.sent_messages) == 1
    assert [world.read_values(trial.id) for trial in trials] == [
        (None, value_before)
    ] * 3
    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    assert vars(record).get("error_code") == "mj-0015"


@pytest.mark.parametrize(
    ("results", "expected_call_count", "expected_stop_reason"),
    [
        pytest.param(
            [TEMPORARY] * 3, 3, RunStopReason.TEMPORARY_PROBLEMS, id="three-in-a-row"
        ),
        pytest.param([TEMPORARY] * 2, 7, None, id="only-two"),
        pytest.param(
            [TEMPORARY, TEMPORARY, ACCEPTED, TEMPORARY, TEMPORARY, EMAIL_REFUSED],
            7,
            None,
            id="an-answer-in-between",
        ),
        pytest.param([LIMIT_REACHED], 1, RunStopReason.ACCOUNT_LIMIT_REACHED, id="429"),
    ],
)
def test_run_stops_when_the_next_emails_would_fail_too(
    world: World,
    results: list[EmailResult],
    expected_call_count: int,
    expected_stop_reason: RunStopReason | None,
) -> None:
    allure.dynamic.story(RESULT_STORY)
    trials = [_add_trial(world) for _ in range(7)]
    world.sender.results = list(results)

    run = world.run()

    assert len(world.sender.sent_messages) == expected_call_count
    assert run.stop_reason == expected_stop_reason
    # A user whose turn did not come is not touched.
    untouched_count = [world.read_values(trial.id) for trial in trials].count(
        (None, None)
    )
    assert untouched_count == 7 - expected_call_count


def test_run_stops_at_its_limit_and_the_next_one_goes_on(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    trials = [_add_trial(world) for _ in range(MAXIMUM_EMAILS_PER_RUN + 2)]

    first_run = world.run()
    second_run = world.run()

    assert first_run == TrialEndingEmailRun(
        sent_count=MAXIMUM_EMAILS_PER_RUN, stop_reason=RunStopReason.EMAIL_LIMIT_OF_RUN
    )
    assert second_run == TrialEndingEmailRun(sent_count=2)
    assert sorted(_list_recipients(world.sender)) == sorted(
        trial.email for trial in trials
    )


def test_user_with_a_problem_does_not_hold_up_the_others(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    tried_trial = _add_trial(
        world,
        ends_at=NOW + timedelta(hours=2),
        next_attempt_at=NOW - timedelta(hours=1),
    )
    later_trial = _add_trial(world, ends_at=NOW + timedelta(days=2))
    sooner_trial = _add_trial(world, ends_at=NOW + timedelta(days=1))

    world.run()

    assert _list_recipients(world.sender) == [
        sooner_trial.email,
        later_trial.email,
        tried_trial.email,
    ]


# Two runs, and changes during a run.


async def _run_two_jobs(
    world: World, senders: tuple[ScriptedEmailSender, ScriptedEmailSender]
) -> list[TrialEndingEmailRun]:
    return list(await asyncio.gather(*(world.run_job(sender) for sender in senders)))


def test_two_runs_at_once_send_each_email_once(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    trials = [_add_trial(world) for _ in range(8)]
    # Slow calls, so both runs are in the middle of the same list.
    senders = (
        ScriptedEmailSender(call_seconds=0.05),
        ScriptedEmailSender(call_seconds=0.05),
    )

    runs = asyncio.run(_run_two_jobs(world, senders))

    recipients = [*_list_recipients(senders[0]), *_list_recipients(senders[1])]
    assert sorted(recipients) == sorted(trial.email for trial in trials)
    assert sum(run.sent_count for run in runs) == 8


def test_second_run_during_the_call_finds_nothing(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    _add_trial(world)
    second_sender = ScriptedEmailSender()
    world.sender.during_call = lambda: world.run_job(second_sender)

    run = world.run()

    assert run.sent_count == 1
    assert second_sender.sent_messages == []


def test_open_claim_of_another_run_is_left_out_without_waiting(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world)

    async def claim_twice(first_session: AsyncSession) -> list[bool]:
        async def claim(session: AsyncSession) -> bool:
            claim = await claim_trial(
                session,
                trial.id,
                now=NOW,
                ends_until=NOW + TRIAL_ENDING_NOTICE_PERIOD,
                claimed_until=NOW + CLAIM_DURATION,
            )
            return claim is not None

        # The first transaction is still open during the second one.
        async with asyncio.timeout(5):
            return [
                await claim(first_session),
                await use_own_session(world.database_url, claim),
            ]

    assert asyncio.run(use_own_session(world.database_url, claim_twice)) == [
        True,
        False,
    ]


@pytest.mark.parametrize("late_result", [TEMPORARY, EMAIL_REFUSED, ACCOUNT_REFUSED])
def test_late_result_does_not_overwrite_a_newer_claim(
    world: World, late_result: EmailResult
) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world)
    second_sender = ScriptedEmailSender(TEMPORARY)

    async def start_second_run_after_the_claim() -> None:
        world.clock.move_forward(CLAIM_DURATION)
        await world.run_job(second_sender)

    world.sender.results = [late_result]
    world.sender.during_call = start_second_run_after_the_claim

    world.run()

    assert len(second_sender.sent_messages) == 1
    assert world.read_values(trial.id) == (None, NOW + 2 * CLAIM_DURATION)


@pytest.mark.parametrize(
    ("second_result", "expected_sent_at"),
    [
        # The newer run has a problem, but the email of the late run is out.
        (TEMPORARY, NOW + CLAIM_DURATION),
        (EMAIL_REFUSED, NOW + CLAIM_DURATION),
        # Both went out. The first saved time stays.
        (ACCEPTED, NOW + CLAIM_DURATION),
    ],
)
def test_late_accepted_email_is_always_saved(
    world: World, second_result: EmailResult, expected_sent_at: datetime
) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world)

    async def start_second_run_after_the_claim() -> None:
        world.clock.move_forward(CLAIM_DURATION)
        await world.run_job(ScriptedEmailSender(second_result))
        if second_result == ACCEPTED:
            world.clock.move_forward(timedelta(minutes=1))

    world.sender.during_call = start_second_run_after_the_claim

    world.run()

    assert world.read_values(trial.id) == (expected_sent_at, None)


@pytest.mark.parametrize(
    "change", ["sent", "expired", "claimed", "longer trial", "deleted", "time"]
)
def test_everything_is_checked_again_directly_before_the_email(
    world: World, change: str
) -> None:
    allure.dynamic.story(WHO_STORY)
    first_trial = _add_trial(world, ends_at=NOW + timedelta(minutes=30))
    second_trial = _add_trial(world, ends_at=NOW + timedelta(minutes=40))
    change_subscription = update(Subscription).where(Subscription.id == second_trial.id)
    statements = {
        "sent": change_subscription.values(trial_ending_email_sent_at=NOW),
        "expired": change_subscription.values(subscription_status="expired"),
        "claimed": change_subscription.values(
            trial_ending_email_next_attempt_at=NOW + ONE_MOMENT
        ),
        "longer trial": change_subscription.values(
            current_period_end=NOW + timedelta(days=9)
        ),
        "deleted": update(User)
        .where(User.id == second_trial.user_id)
        .values(account_status="deleted", deleted_at=NOW),
    }

    async def change_second_user() -> None:
        if change == "time":
            world.clock.move_forward(timedelta(minutes=40))
        else:
            await world.change_async(statements[change])

    world.sender.during_call = change_second_user

    world.run()

    assert _list_recipients(world.sender) == [first_trial.email]


def test_plan_bought_during_the_run_stops_the_email(world: World) -> None:
    allure.dynamic.story(WHO_STORY)
    first_trial = _add_trial(world, ends_at=TOMORROW)
    second_trial = _add_trial(world, ends_at=TOMORROW + timedelta(hours=1))

    async def buy_plan(session: AsyncSession) -> None:
        await add_subscription_of_user(session, second_trial.user_id, "active")

    world.sender.during_call = lambda: use_own_session(world.database_url, buy_plan)

    world.run()

    assert _list_recipients(world.sender) == [first_trial.email]


def test_no_row_is_locked_during_the_call(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world)

    async def change_both_rows() -> None:
        # A lock would end this with an error after one second.
        await world.change_async(
            update(User).where(User.id == trial.user_id).values(last_login_at=NOW)
        )
        await world.change_async(
            update(Subscription)
            .where(Subscription.id == trial.id)
            .values(current_period_end=TOMORROW + timedelta(hours=1))
        )

    world.sender.during_call = change_both_rows

    assert world.run().sent_count == 1


def test_busy_account_is_left_for_the_next_run(world: World) -> None:
    allure.dynamic.story(RESULT_STORY)
    busy_trial = _add_trial(world, ends_at=TOMORROW)
    free_trial = _add_trial(world, ends_at=TOMORROW + timedelta(hours=1))

    async def run_while_account_is_locked(session: AsyncSession) -> None:
        await session.execute(
            select(User.id).where(User.id == busy_trial.user_id).with_for_update()
        )
        async with asyncio.timeout(10):
            await world.run_job()

    asyncio.run(use_own_session(world.database_url, run_while_account_is_locked))
    recipients_of_first_run = _list_recipients(world.sender)
    world.run()

    assert recipients_of_first_run == [free_trial.email]
    assert _list_recipients(world.sender) == [free_trial.email, busy_trial.email]


# The task.


def _list_own_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    # Without the line that Celery writes about each task.
    return [record for record in caplog.records if record.name.startswith("app.")]


def test_task_sends_and_logs_only_numbers(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(LOG_STORY)
    first_trial = _add_trial(world, ends_at=TOMORROW)
    second_trial = _add_trial(world, ends_at=TOMORROW + timedelta(hours=1))
    world.sender.results = [EMAIL_REFUSED]
    monkeypatch.setattr(tasks, "build_clock", lambda: world.clock)
    monkeypatch.setattr(tasks, "build_email_sender", lambda *_: world.sender)

    with caplog.at_level(logging.INFO, logger="app"):
        tasks.send_trial_ending_emails.apply(throw=True)

    summary = _list_own_records(caplog)[-1]
    assert summary.getMessage() == "Trial ending emails were handled"
    assert {
        name: vars(summary).get(name)
        for name in (
            "sent_count",
            "refused_count",
            "temporary_problem_count",
            "stop_reason",
        )
    } == {
        "sent_count": 1,
        "refused_count": 1,
        "temporary_problem_count": 0,
        "stop_reason": None,
    }
    shown_texts = [
        str(value) for record in caplog.records for value in vars(record).values()
    ]
    for trial in (first_trial, second_trial):
        for private_value in (trial.email, str(trial.id), str(trial.user_id)):
            assert not any(private_value in text for text in shown_texts)


def test_task_does_nothing_when_email_is_off(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(RESULT_STORY)
    trial = _add_trial(world)
    monkeypatch.setattr(tasks, "build_clock", lambda: world.clock)
    monkeypatch.setattr(tasks, "build_email_sender", lambda *_: None)

    with caplog.at_level(logging.DEBUG, logger="app"):
        tasks.send_trial_ending_emails.apply(throw=True)

    assert [
        (record.levelno, record.getMessage()) for record in _list_own_records(caplog)
    ] == [(logging.INFO, "No trial ending email was sent: email is off")]
    assert world.read_values(trial.id) == (None, None)


def test_run_ends_long_before_its_claims() -> None:
    allure.dynamic.story(RESULT_STORY)
    time_limit = timedelta(seconds=tasks.SEND_TRIAL_ENDING_EMAILS_TIME_LIMIT_SECONDS)

    # Every call can wait until its limit, and the hard limit comes last.
    longest_calls = MAXIMUM_EMAILS_PER_RUN * EMAIL_REQUEST_TIMEOUT_SECONDS
    assert longest_calls < tasks.SEND_TRIAL_ENDING_EMAILS_TIMEOUT_SECONDS
    assert (
        timedelta(seconds=tasks.SEND_TRIAL_ENDING_EMAILS_TIMEOUT_SECONDS) < time_limit
    )
    assert 2 * time_limit < CLAIM_DURATION
