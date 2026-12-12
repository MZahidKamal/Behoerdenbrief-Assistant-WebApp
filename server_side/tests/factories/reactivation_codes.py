"""Factories for `reactivation_codes` rows with invented data (RULES §10.2)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.features.users.models import ReactivationCode

# An invented code hash: 64 lowercase hexadecimal characters, as the check
# `ck_reactivation_codes_code_hash_format` asks.
INVENTED_CODE_HASH = "0" * 64


def build_reactivation_code_column_values(
    user_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of a new reactivation code with invented data.

    Args:
        user_id: The account that owns the code. The row must exist.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that have no database default.
    """
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "code_hash": INVENTED_CODE_HASH,
        "expires_at": datetime.now(UTC) + timedelta(minutes=15),
    }
    return invented_column_values | column_values


def build_reactivation_code(user_id: UUID, **column_values: object) -> ReactivationCode:
    """Build a new, unsaved `ReactivationCode` with invented data.

    Args:
        user_id: The account that owns the code. The row must exist.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The reactivation code. Add it to a session to save it.
    """
    return ReactivationCode(
        **build_reactivation_code_column_values(user_id, **column_values)
    )
