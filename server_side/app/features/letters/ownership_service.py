"""The one check that a letter belongs to a user, for tables without a user id.

The rows of a reply know only their letter. A feature with such a table puts
this check into its own query, so one statement asks for the letter and for its
owner (API_DESIGN §2.3).

This module must never import another feature: `letters/service.py` calls
`replies/service.py`, so an import from there would be a circle.
"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import ScalarSelect, Subquery, select

from app.features.letters.models import Letter


def select_own_letter_id(letter_id: UUID, user_id: UUID) -> ScalarSelect[UUID]:
    """Build the part of a query that gives a letter id only to its owner.

    Args:
        letter_id: The letter.
        user_id: The user who asks.

    Returns:
        A subquery for a comparison with a column `letter_id`. For a letter of
        another user it is empty, so the comparison finds no row.
    """
    return (
        select(Letter.id)
        .where(Letter.id == letter_id, Letter.user_id == user_id)
        .scalar_subquery()
    )


def select_letters_of_users(user_ids: Collection[UUID]) -> Subquery:
    """Build the part of a query that gives the letters of several users.

    Args:
        user_ids: The accounts.

    Returns:
        A subquery with the columns `letter_id` and `user_id`, to count the
        rows of another table for each user with one query.
    """
    return (
        select(Letter.id.label("letter_id"), Letter.user_id)
        .where(Letter.user_id.in_(user_ids))
        .subquery()
    )
