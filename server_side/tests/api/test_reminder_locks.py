"""API tests: new days and a new deadline at the same moment (MEMORY D-228).

The tests call the services of both routes, so they decide when each session
saves. The first session has done its change, but not saved it yet, when the
second one starts.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date
from uuid import UUID

import allure
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.features.letters import service as letters_service
from app.features.notifications.constants import ReminderStatus
from app.features.notifications.models import Reminder
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.notification_settings_service import (
    NotificationSettingsChange,
    change_notification_settings,
)
from tests.support.authenticated_requests import NOW, save_user
from tests.support.manual_clock import ManualClock
from tests.support.reminder_rows import read_reminders, save_letter_with_reminders

pytestmark = [allure.feature("notifications")]

LOCK_STORY = "MEMORY D-228"
CLOCK = ManualClock(NOW)

type Change = Callable[[AsyncSession, UUID, UUID], Awaitable[object]]


async def _set_days(session: AsyncSession, user_id: UUID, _: UUID) -> None:
    await change_notification_settings(
        session,
        user_id,
        NotificationSettingsChange(
            reminder_email_enabled=None,
            reminder_push_enabled=None,
            reminder_days_before_deadline=[10, 2],
        ),
        CLOCK,
    )


async def _set_deadline(session: AsyncSession, user_id: UUID, letter_id: UUID) -> None:
    await letters_service.update_letter(
        session,
        user_id=user_id,
        letter_id=letter_id,
        is_deadline_sent=True,
        user_deadline=date(2026, 12, 30),
        clock=CLOCK,
    )


async def _run_in_own_session(
    engine: AsyncEngine, change: Change, user_id: UUID, letter_id: UUID
) -> None:
    async with create_session_factory(engine).begin() as session:
        await change(session, user_id, letter_id)


@pytest.mark.parametrize(
    ("first_change", "second_change"),
    [(_set_days, _set_deadline), (_set_deadline, _set_days)],
    ids=["days_first", "deadline_first"],
)
async def test_days_and_deadline_at_the_same_moment_give_the_final_state(
    test_database_engine: AsyncEngine, first_change: Change, second_change: Change
) -> None:
    allure.dynamic.story(LOCK_STORY)
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    letter_id = await save_letter_with_reminders(
        test_database_engine,
        user_id,
        {
            date(2026, 12, 13): "scheduled",
            date(2026, 12, 17): "scheduled",
            date(2026, 12, 19): "scheduled",
        },
        extracted_deadline=date(2026, 12, 20),
    )

    # Act: the second change gets time to run into the first one.
    async with create_session_factory(test_database_engine)() as session:
        await first_change(session, user_id, letter_id)
        second = asyncio.create_task(
            _run_in_own_session(test_database_engine, second_change, user_id, letter_id)
        )
        await asyncio.wait({second}, timeout=0.5)
        is_second_waiting = not second.done()
        await session.commit()
    await second

    # Assert: the new days with the new deadline, in both orders.
    assert await read_reminders(test_database_engine, letter_id) == {
        date(2026, 12, 20): "scheduled",
        date(2026, 12, 28): "scheduled",
    }
    assert is_second_waiting


async def test_two_changes_of_the_settings_at_once_are_both_saved(
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story(LOCK_STORY)
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)

    async def turn_email_off(session: AsyncSession, user_id: UUID, _: UUID) -> None:
        await change_notification_settings(
            session,
            user_id,
            NotificationSettingsChange(
                reminder_email_enabled=False,
                reminder_push_enabled=None,
                reminder_days_before_deadline=None,
            ),
            CLOCK,
        )

    # Act: the second change would write the old switch back without the lock.
    async with create_session_factory(test_database_engine)() as session:
        await turn_email_off(session, user_id, user_id)
        second = asyncio.create_task(
            _run_in_own_session(test_database_engine, _set_days, user_id, user_id)
        )
        await asyncio.wait({second}, timeout=0.5)
        await session.commit()
    await second

    # Assert
    async with create_session_factory(test_database_engine)() as session:
        user = await session.get_one(User, user_id)
        assert user.reminder_days_before_deadline == [10, 2]
        assert user.reminder_email_enabled is False


async def test_reminder_that_is_sent_during_a_new_deadline_stays(
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story(LOCK_STORY)
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    letter_id = await save_letter_with_reminders(
        test_database_engine,
        user_id,
        {date(2026, 12, 13): "scheduled", date(2026, 12, 17): "scheduled"},
        extracted_deadline=date(2026, 12, 20),
    )

    # Act: the daily job has sent one reminder, but not saved it yet. The new
    # deadline wants to delete the same row, so it waits.
    async with create_session_factory(test_database_engine)() as session:
        await session.execute(
            update(Reminder)
            .where(
                Reminder.letter_id == letter_id,
                Reminder.remind_on == date(2026, 12, 13),
            )
            .values(reminder_status=ReminderStatus.SENT, sent_at=NOW)
        )
        second = asyncio.create_task(
            _run_in_own_session(test_database_engine, _set_deadline, user_id, letter_id)
        )
        await asyncio.wait({second}, timeout=0.5)
        is_second_waiting = not second.done()
        await session.commit()
    await second

    # Assert: the user got this reminder, so its row is no longer deleted.
    assert await read_reminders(test_database_engine, letter_id) == {
        date(2026, 12, 13): "sent",
        date(2026, 12, 23): "scheduled",
        date(2026, 12, 27): "scheduled",
        date(2026, 12, 29): "scheduled",
    }
    assert is_second_waiting
