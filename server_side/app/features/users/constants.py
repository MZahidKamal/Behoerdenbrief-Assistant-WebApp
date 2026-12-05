"""Fixed values of the `users` feature (DATA_MODEL §3.1, §10).

The values match the CHECK constraints of the table `users`. A test compares
them with the database (`tests/integration/features/users/test_users_table.py`).
"""

from enum import StrEnum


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
