"""Fixed values of the `notifications` feature (DATA_MODEL §3.7, §10).

The values match the CHECK constraints of the tables. A test compares them with
the database (`tests/integration/features/notifications/`).
"""

from enum import StrEnum


class ReminderStatus(StrEnum):
    """The state of one reminder (DATA_MODEL §11).

    `SENT` and `CANCELED` are final. Only the daily job sets them (T-321). A
    reminder that is no longer wanted is deleted, never canceled (MEMORY D-228).
    """

    SCHEDULED = "scheduled"
    SENT = "sent"
    CANCELED = "canceled"
