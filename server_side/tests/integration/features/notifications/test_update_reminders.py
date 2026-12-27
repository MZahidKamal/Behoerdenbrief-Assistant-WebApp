"""Integration tests: bring the reminders of letters into the wanted state (T-317)."""

import random
from collections import Counter
from collections.abc import Collection, Mapping
from datetime import date, timedelta
from uuid import UUID

import allure
import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.letters.models import Letter
from app.features.notifications import service
from app.features.notifications.constants import ReminderStatus
from app.features.notifications.models import Reminder
from tests.factories.letters import build_letter
from tests.factories.reminders import INVENTED_SENT_TIME, build_reminder
from tests.support.database_rows import add_and_flush, add_new_letter, add_new_user
from tests.support.reminder_rows import expect_reminders, read_reminders_in_session

pytestmark = [allure.feature("notifications")]

RESCHEDULE_STORY = "N-03"

TODAY = date(2026, 12, 5)
DEADLINE = date(2026, 12, 20)
DAYS = (7, 3, 1)

SCHEDULED = ReminderStatus.SCHEDULED.value
SENT = ReminderStatus.SENT.value
CANCELED = ReminderStatus.CANCELED.value


def _december(rows: Mapping[int, str]) -> dict[date, str]:
    return {date(2026, 12, day): status for day, status in rows.items()}


async def _add_letter_with_reminders(
    session: AsyncSession, rows: Mapping[date, str]
) -> Letter:
    letter = await add_new_letter(session)
    for remind_on, reminder_status in rows.items():
        await add_and_flush(
            session,
            build_reminder(
                letter.id, letter.user_id, reminder_status, remind_on=remind_on
            ),
        )
    return letter


async def _update_one(
    session: AsyncSession,
    letter: Letter,
    deadline: date | None,
    days: Collection[int] = DAYS,
    today: date = TODAY,
) -> dict[date, str]:
    await service.update_reminders(
        session,
        user_id=letter.user_id,
        deadlines={letter.id: deadline},
        days_before_deadline=days,
        today=today,
    )
    return await read_reminders_in_session(session, letter.id)


@pytest.mark.parametrize(
    ("rows", "deadline", "expected_rows"),
    [
        ({}, None, {}),
        ({}, DEADLINE, {13: SCHEDULED, 17: SCHEDULED, 19: SCHEDULED}),
        (
            {13: SCHEDULED, 17: SCHEDULED, 19: SCHEDULED},
            DEADLINE,
            {13: SCHEDULED, 17: SCHEDULED, 19: SCHEDULED},
        ),
        # The 17th fits to both dates: 3 days before the 20th, 7 before the 24th.
        (
            {13: SCHEDULED, 17: SCHEDULED, 19: SCHEDULED},
            date(2026, 12, 24),
            {17: SCHEDULED, 21: SCHEDULED, 23: SCHEDULED},
        ),
        ({13: SCHEDULED, 17: SCHEDULED}, None, {}),
        ({13: SCHEDULED, 17: SCHEDULED}, date(2026, 12, 1), {}),
        # A final row stays and blocks its day.
        (
            {13: SENT, 17: CANCELED},
            DEADLINE,
            {13: SENT, 17: CANCELED, 19: SCHEDULED},
        ),
        ({13: SENT, 17: CANCELED, 19: SCHEDULED}, None, {13: SENT, 17: CANCELED}),
        ({6: SENT, 8: CANCELED}, date(2026, 12, 5), {6: SENT, 8: CANCELED}),
    ],
    ids=[
        "empty",
        "first_deadline",
        "same_deadline",
        "later_deadline",
        "no_deadline",
        "deadline_over",
        "final_rows_block_their_day",
        "final_rows_without_a_deadline",
        "final_rows_with_deadline_today",
    ],
)
async def test_reminders_follow_the_deadline(
    test_database_session: AsyncSession,
    rows: dict[int, str],
    deadline: date | None,
    expected_rows: dict[int, str],
) -> None:
    allure.dynamic.story(RESCHEDULE_STORY)
    letter = await _add_letter_with_reminders(test_database_session, _december(rows))

    reminders = await _update_one(test_database_session, letter, deadline)

    assert reminders == _december(expected_rows)


async def test_going_back_to_the_old_deadline_plans_its_days_again(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RESCHEDULE_STORY)
    letter = await _add_letter_with_reminders(test_database_session, {})
    first_reminders = await _update_one(test_database_session, letter, DEADLINE)

    # Act: another date and back again. A canceled row would block the day.
    await _update_one(test_database_session, letter, date(2026, 12, 30))
    last_reminders = await _update_one(test_database_session, letter, DEADLINE)

    assert last_reminders == first_reminders
    assert set(last_reminders.values()) == {SCHEDULED}


@pytest.mark.parametrize(
    ("deadline", "days", "is_kept"),
    [
        (date(2026, 12, 12), DAYS, True),
        (date(2026, 12, 8), DAYS, True),
        (date(2026, 12, 13), DAYS, False),
        (date(2026, 12, 12), (3, 1), False),
        (None, DAYS, False),
    ],
    ids=["same", "other_day_count", "other_date", "other_days", "no_deadline"],
)
async def test_due_reminder_stays_only_while_it_fits(
    test_database_session: AsyncSession,
    deadline: date | None,
    days: tuple[int, ...],
    is_kept: bool,
) -> None:
    allure.dynamic.story(RESCHEDULE_STORY)

    # Arrange: the reminder of today, before the daily job has run.
    letter = await _add_letter_with_reminders(test_database_session, {TODAY: SCHEDULED})

    # Act
    reminders = await _update_one(test_database_session, letter, deadline, days)

    # Assert
    assert (TODAY in reminders) is is_kept


async def test_only_the_named_letters_of_the_user_change(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")

    # Arrange: two letters of one user, and a letter of another user.
    old_rows = _december({10: SCHEDULED})
    letter = await _add_letter_with_reminders(test_database_session, old_rows)
    second_letter = build_letter(letter.user_id)
    await add_and_flush(test_database_session, second_letter)
    await add_and_flush(
        test_database_session,
        build_reminder(second_letter.id, letter.user_id, remind_on=date(2026, 12, 10)),
    )
    foreign_letter = await _add_letter_with_reminders(test_database_session, old_rows)

    # Act: the foreign letter is named, but it has no wanted day.
    await service.update_reminders(
        test_database_session,
        user_id=letter.user_id,
        deadlines={letter.id: DEADLINE, foreign_letter.id: None},
        days_before_deadline=(1,),
        today=TODAY,
    )

    # Assert
    rows_by_letter = {
        letter_id: await read_reminders_in_session(test_database_session, letter_id)
        for letter_id in (letter.id, second_letter.id, foreign_letter.id)
    }
    assert rows_by_letter == {
        letter.id: _december({19: SCHEDULED}),
        second_letter.id: old_rows,
        foreign_letter.id: old_rows,
    }


async def test_new_reminder_for_a_foreign_letter_is_refused(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")
    letter = await add_new_letter(test_database_session)
    other_user = await add_new_user(test_database_session)

    # The pair of letter and owner stops the row, also with a mistake in our code.
    with pytest.raises(IntegrityError, match="fk_reminders_letter_id_letters"):
        await service.update_reminders(
            test_database_session,
            user_id=other_user.id,
            deadlines={letter.id: DEADLINE},
            days_before_deadline=DAYS,
            today=TODAY,
        )


async def test_delete_takes_only_the_scheduled_reminders_of_one_letter(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("E-09")
    rows = _december({5: SCHEDULED, 10: SENT, 11: CANCELED, 12: SCHEDULED})
    letter = await _add_letter_with_reminders(test_database_session, rows)
    other_letter = await _add_letter_with_reminders(test_database_session, rows)

    # Act: the second call finds nothing, and the third has the wrong owner.
    for user_id, letter_id in (
        (letter.user_id, letter.id),
        (letter.user_id, letter.id),
        (letter.user_id, other_letter.id),
    ):
        await service.delete_scheduled_reminders(
            test_database_session, user_id=user_id, letter_id=letter_id
        )

    # Assert
    assert await read_reminders_in_session(
        test_database_session, letter.id
    ) == _december({10: SENT, 11: CANCELED})
    assert (
        await read_reminders_in_session(test_database_session, other_letter.id) == rows
    )


async def _finish_random_reminders(
    session: AsyncSession, generator: random.Random, letter_id: UUID, today: date
) -> None:
    # The daily job: some due reminders become final, some are left behind.
    for remind_on, reminder_status in (
        await read_reminders_in_session(session, letter_id)
    ).items():
        is_due = reminder_status == SCHEDULED and remind_on <= today
        if is_due and generator.random() < 0.7:
            is_sent = generator.random() < 0.6
            await session.execute(
                update(Reminder)
                .where(Reminder.letter_id == letter_id, Reminder.remind_on == remind_on)
                .values(
                    reminder_status=SENT if is_sent else CANCELED,
                    sent_at=INVENTED_SENT_TIME if is_sent else None,
                )
            )


async def test_random_changes_give_the_same_as_a_simple_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RESCHEDULE_STORY)
    generator = random.Random(316)  # noqa: S311  (test data, no secret)
    counts: Counter[str] = Counter()
    user = await add_new_user(test_database_session)

    for letter_position in range(120):
        letter = build_letter(user.id)
        await add_and_flush(test_database_session, letter)
        today = TODAY
        deadline: date | None = None
        days: list[int] = []

        # The first step is the empty case: no rows, no deadline, no days.
        for step in range(8):
            if step > 0:
                # Also back in time, so a final row can block a wanted day.
                today = TODAY + timedelta(days=generator.randint(0, 10))
                if step == 1 or generator.random() < 0.5:
                    days = generator.sample(range(1, 13), generator.randint(2, 8))
                if step == 1 or generator.random() < 0.6:
                    deadline = generator.choice(
                        (None, *[today + timedelta(days=n) for n in range(-3, 15)])
                    )
            await _finish_random_reminders(
                test_database_session, generator, letter.id, today
            )
            rows = await read_reminders_in_session(test_database_session, letter.id)
            expected_rows = expect_reminders(rows, deadline, days, today)

            reminders = await _update_one(
                test_database_session, letter, deadline, days, today
            )

            assert reminders == expected_rows, (letter_position, step)
            wanted_days = service.get_wanted_reminder_days(deadline, days, today)
            counts["nothing before and after"] += not rows and not reminders
            counts["no deadline"] += deadline is None
            counts["deadline today or over"] += (
                deadline is not None and deadline <= today
            )
            counts["day blocked by a final row"] += any(
                rows.get(day, SCHEDULED) != SCHEDULED for day in wanted_days
            )
            counts["due row stays"] += any(
                status == SCHEDULED and day <= today
                for day, status in reminders.items()
            )
            counts["row deleted"] += bool(rows.keys() - reminders.keys())
            counts["nothing changes"] += bool(rows) and rows == reminders

    # Every rare case really occurred, so the test is not empty.
    assert len(counts) == 7
    assert min(counts.values()) >= 10, counts
