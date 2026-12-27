"""Database queries of the `notifications` feature (RULES §4.1).

A repository only reads and writes rows. It never commits (RULES §4.2). Every
query takes many letters at once, so the number of statements stays the same.
The values go to the database as arrays: a list of single parameters ends at
32,767, and one user can have more reminders.
"""

from collections.abc import Collection, Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import (
    Date,
    Uuid,
    any_,
    bindparam,
    column,
    delete,
    func,
    literal,
    select,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.notifications.constants import ReminderStatus
from app.features.notifications.models import Reminder

# The letter and the day of one reminder. Both together are unique.
type ReminderDay = tuple[UUID, date]


async def get_scheduled_reminder_ids(
    database_session: AsyncSession, user_id: UUID, letter_ids: Collection[UUID]
) -> dict[ReminderDay, UUID]:
    """Read the scheduled reminders of some letters of one user.

    Args:
        database_session: The session of the current transaction.
        user_id: The owner of the letters.
        letter_ids: The letters. A letter of another user gives nothing.

    Returns:
        The id of each scheduled reminder, by its letter and day.
    """
    result = await database_session.execute(
        select(Reminder.letter_id, Reminder.remind_on, Reminder.id).where(
            Reminder.letter_id
            == any_(bindparam("letter_ids", list(letter_ids), ARRAY(Uuid))),
            Reminder.user_id == user_id,
            Reminder.reminder_status == ReminderStatus.SCHEDULED,
        )
    )
    return {
        (letter_id, remind_on): reminder_id
        for letter_id, remind_on, reminder_id in result
    }


async def delete_scheduled_reminders(
    database_session: AsyncSession, reminder_ids: Collection[UUID]
) -> None:
    """Delete reminders that are still scheduled.

    Args:
        database_session: The session of the current transaction.
        reminder_ids: The ids from `get_scheduled_reminder_ids`.
    """
    # The status is checked again: the daily job can send a reminder between
    # the read and this statement. Then its row must stay.
    await database_session.execute(
        delete(Reminder).where(
            Reminder.id
            == any_(bindparam("reminder_ids", list(reminder_ids), ARRAY(Uuid))),
            Reminder.reminder_status == ReminderStatus.SCHEDULED,
        ),
        execution_options={"synchronize_session": False},
    )


async def add_scheduled_reminders(
    database_session: AsyncSession, user_id: UUID, reminder_days: Sequence[ReminderDay]
) -> None:
    """Add scheduled reminders, except on days that a letter already uses.

    Args:
        database_session: The session of the current transaction.
        user_id: The owner of all these letters.
        reminder_days: The letter and the day of each new reminder.
    """
    new_days = (
        func.unnest(
            bindparam("letter_ids", [day[0] for day in reminder_days], ARRAY(Uuid)),
            bindparam("days", [day[1] for day in reminder_days], ARRAY(Date)),
        )
        .table_valued(column("letter_id", Uuid), column("remind_on", Date))
        .render_derived(name="new_days")
    )
    # A sent or canceled reminder keeps its day, so the user never gets a second
    # message on it (MEMORY D-228).
    await database_session.execute(
        postgresql_insert(Reminder)
        .from_select(
            ["letter_id", "user_id", "remind_on", "reminder_status"],
            select(
                new_days.c.letter_id,
                literal(user_id, Uuid),
                new_days.c.remind_on,
                literal(ReminderStatus.SCHEDULED.value),
            ),
        )
        .on_conflict_do_nothing(index_elements=["letter_id", "remind_on"])
    )
