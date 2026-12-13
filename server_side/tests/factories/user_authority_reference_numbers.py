"""Factories for `user_authority_reference_numbers` rows.

The values are invented (RULES §10.2).
"""

from uuid import UUID

from app.features.users.models import UserAuthorityReferenceNumber

# Invented values. The bytes only stand in for a value from
# `core/encryption.py`; the table does not check them (MEMORY D-200).
INVENTED_REFERENCE_LABEL = "Versichertennummer"
INVENTED_REFERENCE_NUMBER_ENCRYPTED = b"invented encrypted reference number"


def build_user_authority_reference_number_column_values(
    user_id: UUID, authority_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of a new reference number with invented data.

    Args:
        user_id: The account that owns the number. The row must exist.
        authority_id: The authority of the number. The row must exist.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that have no database default.
    """
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "authority_id": authority_id,
        "reference_label": INVENTED_REFERENCE_LABEL,
        "reference_number_encrypted": INVENTED_REFERENCE_NUMBER_ENCRYPTED,
    }
    return invented_column_values | column_values


def build_user_authority_reference_number(
    user_id: UUID, authority_id: UUID, **column_values: object
) -> UserAuthorityReferenceNumber:
    """Build a new, unsaved `UserAuthorityReferenceNumber` with invented data.

    Args:
        user_id: The account that owns the number. The row must exist.
        authority_id: The authority of the number. The row must exist.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The reference number. Add it to a session to save it.
    """
    return UserAuthorityReferenceNumber(
        **build_user_authority_reference_number_column_values(
            user_id, authority_id, **column_values
        )
    )
