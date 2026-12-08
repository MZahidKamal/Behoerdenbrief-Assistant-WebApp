"""Fixed values of the `users` feature (DATA_MODEL §3.1, §10).

The values match the CHECK constraints of the table `users`. A test compares
them with the database (`tests/integration/features/users/test_users_table.py`).

`LAST_ACTIVITY_UPDATE_INTERVAL` is a rule of the API, not a database value
(API_DESIGN §2.5).
"""

from datetime import timedelta
from enum import StrEnum
from typing import Final


class AccountStatus(StrEnum):
    """The stage of an account (DATA_MODEL §3.1, §11)."""

    REGISTERED = "registered"
    VERIFIED = "verified"
    ACTIVE = "active"
    DELETED = "deleted"
    PURGED = "purged"


class UserRole(StrEnum):
    """What an account may do.

    Only the developer command gives the role `admin` (PRD AD-12).
    """

    USER = "user"
    ADMIN = "admin"


# A request writes `last_login_at` only when the stored value is older than
# this. So there is at most one write per user per day (API_DESIGN §2.5,
# MEMORY D-179). The inactivity deletion uses this column (PRD H-07).
LAST_ACTIVITY_UPDATE_INTERVAL: Final = timedelta(days=1)
