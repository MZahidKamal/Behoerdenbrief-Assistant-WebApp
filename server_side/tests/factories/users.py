"""Factories for `users` rows with invented data (RULES §10.2, SECURITY §16a)."""

from datetime import UTC, datetime
from uuid import uuid4

from app.features.users.constants import AccountStatus
from app.features.users.models import User

# A fixed, invented time for the two consent columns.
INVENTED_ACCEPTANCE_TIME = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def build_user_column_values(**column_values: object) -> dict[str, object]:
    """Build the column values of a new account with invented data.

    Each call gives a new id, email and identity hash, so two accounts never
    clash on a unique column. The encrypted columns hold invented bytes, not
    real encrypted values: the table tests never decrypt them.

    Args:
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that have no database default.
    """
    user_id = uuid4()
    invented_column_values: dict[str, object] = {
        "id": user_id,
        "email": f"test-user-{user_id.hex}@example.test",
        "first_name_encrypted": b"invented first name",
        "last_name_encrypted": b"invented last name",
        "date_of_birth_encrypted": b"invented date of birth",
        "identity_hash": user_id.hex * 2,
        "account_status": AccountStatus.REGISTERED.value,
        "disclaimer_accepted_at": INVENTED_ACCEPTANCE_TIME,
        "privacy_terms_accepted_at": INVENTED_ACCEPTANCE_TIME,
    }
    return invented_column_values | column_values


def build_user(**column_values: object) -> User:
    """Build a new, unsaved `User` with invented data.

    Args:
        **column_values: Columns to set instead of the invented values.

    Returns:
        The user. Add it to a session to save it.
    """
    return User(**build_user_column_values(**column_values))
