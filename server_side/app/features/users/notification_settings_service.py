"""Change the reminder settings of an account (T-318, API_DESIGN §4.3).

This is a module of its own, because it needs `letters`, and `letters.service`
needs `users.service`. So `users.service` must never import this module.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import Clock
from app.features.letters import service as letters_service
from app.features.users import repository
from app.features.users.service import NotificationSettings, lock_notification_settings


@dataclass(frozen=True, kw_only=True)
class NotificationSettingsChange:
    """The sent settings. `None` means that the field was not sent."""

    reminder_email_enabled: bool | None
    reminder_push_enabled: bool | None
    reminder_days_before_deadline: Sequence[int] | None


async def change_notification_settings(
    database_session: AsyncSession,
    user_id: UUID,
    change: NotificationSettingsChange,
    clock: Clock,
) -> NotificationSettings:
    """Save the sent settings and bring the reminders into the new state.

    The switches for email and push change no reminder: the daily job looks at
    them when it sends (MEMORY D-228). So a user can turn a switch off and on
    again without losing a reminder.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        change: The sent settings.
        clock: Gives the current time.

    Returns:
        All settings after the change.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
    """
    # The lock comes first. So two changes at the same moment run one after the
    # other, and none of them works with old values (MEMORY D-228).
    old_settings = await lock_notification_settings(
        database_session, user_id, is_shared=False
    )
    new_settings = _apply_change(old_settings, change)
    if new_settings == old_settings:
        return old_settings

    await repository.update_notification_settings(
        database_session,
        user_id,
        reminder_email_enabled=new_settings.reminder_email_enabled,
        reminder_push_enabled=new_settings.reminder_push_enabled,
        reminder_days_before_deadline=new_settings.reminder_days_before_deadline,
    )
    old_days = old_settings.reminder_days_before_deadline
    if new_settings.reminder_days_before_deadline != old_days:
        await letters_service.update_reminders_of_user(
            database_session,
            user_id=user_id,
            days_before_deadline=new_settings.reminder_days_before_deadline,
            clock=clock,
        )
    return new_settings


def _apply_change(
    settings: NotificationSettings, change: NotificationSettingsChange
) -> NotificationSettings:
    email_enabled = change.reminder_email_enabled
    push_enabled = change.reminder_push_enabled
    days = change.reminder_days_before_deadline
    return NotificationSettings(
        reminder_email_enabled=(
            settings.reminder_email_enabled if email_enabled is None else email_enabled
        ),
        reminder_push_enabled=(
            settings.reminder_push_enabled if push_enabled is None else push_enabled
        ),
        # Always from the largest to the smallest, so equal settings look equal.
        reminder_days_before_deadline=(
            settings.reminder_days_before_deadline
            if days is None
            else tuple(sorted(days, reverse=True))
        ),
    )
