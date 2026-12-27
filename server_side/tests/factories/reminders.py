"""Factories for rows of the `notifications` feature with invented data."""

from datetime import UTC, date, datetime
from uuid import UUID

from app.features.notifications.constants import ReminderStatus
from app.features.notifications.models import Reminder

INVENTED_REMINDER_DAY = date(2026, 12, 20)
INVENTED_SENT_TIME = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)


def build_reminder_column_values(
    letter_id: UUID,
    user_id: UUID,
    reminder_status: str = ReminderStatus.SCHEDULED,
    **column_values: object,
) -> dict[str, object]:
    """Build the column values of a reminder with invented data.

    Args:
        letter_id: The id of a saved letter.
        user_id: The owner of this letter.
        reminder_status: The state. A sent reminder also has its time.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that this status needs.
    """
    is_sent = reminder_status == ReminderStatus.SENT
    invented_column_values: dict[str, object] = {
        "letter_id": letter_id,
        "user_id": user_id,
        "remind_on": INVENTED_REMINDER_DAY,
        "reminder_status": reminder_status,
        "sent_at": INVENTED_SENT_TIME if is_sent else None,
    }
    return invented_column_values | column_values


def build_reminder(
    letter_id: UUID,
    user_id: UUID,
    reminder_status: str = ReminderStatus.SCHEDULED,
    **column_values: object,
) -> Reminder:
    """Build a new, unsaved `Reminder` with invented data.

    Args:
        letter_id: The id of a saved letter.
        user_id: The owner of this letter.
        reminder_status: The state. A sent reminder also has its time.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The reminder. Add it to a session to save it.
    """
    return Reminder(
        **build_reminder_column_values(
            letter_id, user_id, reminder_status, **column_values
        )
    )
