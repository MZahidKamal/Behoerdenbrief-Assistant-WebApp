"""Business rules of the reminders (PRD N-01 to N-04, DATA_MODEL §5).

This module knows no letter and no account: its callers give it the deadlines
and the days. So `letters` can use it, and no import runs in a circle.

Lock order (MEMORY D-228): first the row of the user, then the letters by their
id, then the reminders. `users.service.lock_notification_settings` takes the
first lock, and the caller holds the letters before it calls this module.
"""

from collections.abc import Collection, Mapping
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.notifications import repository


def get_wanted_reminder_days(
    deadline: date | None, days_before_deadline: Collection[int], today: date
) -> list[date]:
    """Work out the days on which a user wants a reminder of one deadline.

    Only days after today count. The daily job of today may already have run, so
    a new reminder for today could stay scheduled for ever.

    Args:
        deadline: The valid deadline of the letter, or `None`.
        days_before_deadline: The setting of the user, each at least 1.
        today: The calendar day in Berlin.

    Returns:
        The days, each once, sorted. Empty without a deadline, or when the
        deadline is today or over.
    """
    return sorted(
        day for day in _get_fitting_days(deadline, days_before_deadline) if day > today
    )


async def update_reminders(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    deadlines: Mapping[UUID, date | None],
    days_before_deadline: Collection[int],
    today: date,
) -> None:
    """Bring the reminders of some letters of one user into the wanted state.

    Missing days are added, and scheduled days that no longer fit are deleted. A
    sent or canceled reminder stays and blocks its day. The number of statements
    does not depend on the number of letters.

    A scheduled reminder for today or earlier stays while it still fits: the
    daily job has not taken it yet, and no new one could replace it.

    Args:
        database_session: The session of the current transaction. It holds the
            locks on the user and on all these letters.
        user_id: The owner of the letters.
        deadlines: The valid deadline of each letter, by the letter id.
        days_before_deadline: The setting of the user.
        today: The calendar day in Berlin.
    """
    if not deadlines:
        return
    fitting_days = {
        (letter_id, day)
        for letter_id, deadline in deadlines.items()
        for day in _get_fitting_days(deadline, days_before_deadline)
    }
    wanted_days = [
        (letter_id, day)
        for letter_id, deadline in deadlines.items()
        for day in get_wanted_reminder_days(deadline, days_before_deadline, today)
    ]

    scheduled_ids = await repository.get_scheduled_reminder_ids(
        database_session, user_id, deadlines.keys()
    )
    outdated_ids = [
        reminder_id
        for reminder_day, reminder_id in scheduled_ids.items()
        if reminder_day not in fitting_days
    ]
    if outdated_ids:
        await repository.delete_scheduled_reminders(database_session, outdated_ids)
    missing_days = [day for day in wanted_days if day not in scheduled_ids]
    if missing_days:
        await repository.add_scheduled_reminders(
            database_session, user_id, missing_days
        )


async def delete_scheduled_reminders(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> None:
    """Delete the scheduled reminders of one letter (PRD E-09).

    The change of the authority uses it: the letter then has no result until
    its new analysis is ready. Sent and canceled reminders stay.

    Args:
        database_session: The session of the current transaction.
        user_id: The owner of the letter.
        letter_id: The letter.
    """
    scheduled_ids = await repository.get_scheduled_reminder_ids(
        database_session, user_id, [letter_id]
    )
    if scheduled_ids:
        await repository.delete_scheduled_reminders(
            database_session, scheduled_ids.values()
        )


def _get_fitting_days(
    deadline: date | None, days_before_deadline: Collection[int]
) -> set[date]:
    if deadline is None:
        return set()
    return {deadline - timedelta(days=days) for days in days_before_deadline}
