"""Save and read letters with reminders, for tests with commits (MEMORY D-178).

All letters and dates are invented.
"""

from collections.abc import Collection, Mapping
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.features.letters.constants import LetterProcessingStatus
from app.features.notifications.constants import ReminderStatus
from app.features.notifications.models import Reminder
from tests.factories.authorities import build_authority
from tests.factories.reminders import build_reminder
from tests.support.database_rows import save_and_commit_rows
from tests.support.letter_requests import save_letter


async def save_letter_with_reminders(
    engine: AsyncEngine,
    user_id: UUID,
    reminders: Mapping[date, str],
    processing_status: str = LetterProcessingStatus.READY,
    *,
    extracted_deadline: date | None = None,
    user_deadline: date | None = None,
) -> UUID:
    """Save a letter of this user with a new authority and its reminders.

    Args:
        engine: The engine for the TestDB.
        user_id: The owner.
        reminders: The status of each reminder, by its day.
        processing_status: The state of the letter.
        extracted_deadline: The date of the AI.
        user_deadline: The date of the user.

    Returns:
        The letter id.
    """
    authority_id = uuid4()
    await save_and_commit_rows(engine, build_authority(id=authority_id))
    letter_id, _ = await save_letter(
        engine,
        user_id,
        processing_status,
        authority_id=authority_id,
        extracted_deadline=extracted_deadline,
        user_deadline=user_deadline,
    )
    await save_and_commit_rows(
        engine,
        *(
            build_reminder(letter_id, user_id, reminder_status, remind_on=remind_on)
            for remind_on, reminder_status in reminders.items()
        ),
    )
    return letter_id


async def read_reminders_in_session(
    session: AsyncSession, letter_id: UUID
) -> dict[date, str]:
    """Read the reminders of one letter in a session of the test.

    Args:
        session: The session.
        letter_id: The letter.

    Returns:
        The status of each reminder, by its day, sorted by the day.
    """
    result = await session.execute(
        select(Reminder.remind_on, Reminder.reminder_status)
        .where(Reminder.letter_id == letter_id)
        .order_by(Reminder.remind_on)
    )
    return {remind_on: reminder_status for remind_on, reminder_status in result}


async def read_reminders(engine: AsyncEngine, letter_id: UUID) -> dict[date, str]:
    """Read the saved reminders of one letter with a new session.

    Args:
        engine: The engine for the TestDB.
        letter_id: The letter.

    Returns:
        The status of each reminder, by its day, sorted by the day.
    """
    async with create_session_factory(engine)() as session:
        return await read_reminders_in_session(session, letter_id)


async def read_reminder_versions(
    engine: AsyncEngine, letter_id: UUID
) -> set[tuple[UUID, datetime]]:
    """Read id and change time of every reminder of a letter.

    So a test sees whether a row was written again with the same values.

    Args:
        engine: The engine for the TestDB.
        letter_id: The letter.

    Returns:
        The id and `updated_at` of each row.
    """
    async with create_session_factory(engine)() as session:
        result = await session.execute(
            select(Reminder.id, Reminder.updated_at).where(
                Reminder.letter_id == letter_id
            )
        )
        return {(reminder_id, updated_at) for reminder_id, updated_at in result}


def expect_reminders(
    rows: Mapping[date, str],
    deadline: date | None,
    days_before_deadline: Collection[int],
    today: date,
) -> dict[date, str]:
    """Say which reminders a letter must have, in plain Python.

    It is written in another way than the app: it tries every number of days
    from 1 to 60.

    Args:
        rows: The status of each reminder before the change, by its day.
        deadline: The valid deadline.
        days_before_deadline: The setting of the user.
        today: The day of the change.

    Returns:
        The status of each reminder after the change, sorted by the day.
    """
    expected: dict[date, str] = {}
    for remind_on, reminder_status in rows.items():
        is_final = reminder_status != ReminderStatus.SCHEDULED
        still_fits = (
            deadline is not None and (deadline - remind_on).days in days_before_deadline
        )
        if is_final or still_fits:
            expected[remind_on] = reminder_status
    for days in range(1, 61):
        if deadline is not None and days in days_before_deadline:
            remind_on = deadline - timedelta(days=days)
            if remind_on > today:
                expected.setdefault(remind_on, ReminderStatus.SCHEDULED)
    return dict(sorted(expected.items()))
