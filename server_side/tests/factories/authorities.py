"""Factories for `authorities` rows with invented data (RULES §10.2)."""

from uuid import uuid4

from app.features.authorities.models import Authority


def build_authority_column_values(**column_values: object) -> dict[str, object]:
    """Build the column values of a new authority with invented data.

    Each call gives a new display name, so two authorities never clash on the
    unique index.

    Args:
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all columns that have no database default.
    """
    invented_column_values: dict[str, object] = {
        "display_name": f"Invented Authority {uuid4().hex}",
        "is_active": True,
    }
    return invented_column_values | column_values


def build_authority(**column_values: object) -> Authority:
    """Build a new, unsaved `Authority` with invented data.

    Args:
        **column_values: Columns to set instead of the invented values.

    Returns:
        The authority. Add it to a session to save it.
    """
    return Authority(**build_authority_column_values(**column_values))
