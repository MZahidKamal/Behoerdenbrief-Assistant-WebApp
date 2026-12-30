"""The one check that a letter belongs to a user, for tables without a user id.

The rows of a reply know only their letter. A feature with such a table puts
this check into its own query, so one statement asks for the letter and for its
owner (API_DESIGN §2.3).

This module must never import another feature: `letters/service.py` calls
`replies/service.py`, so an import from there would be a circle.
"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import ScalarSelect, Select, Subquery, select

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


def select_letter_against_deletion(letter_id: UUID) -> Select[UUID]:
    """Build the query that lets a deletion of a letter wait for the caller.

    Only a deletion waits. Other changes of the letter go on. There is no user
    in it: only the job for a new encryption key uses it, for all users.

    Args:
        letter_id: The letter.

    Returns:
        A query with a lock that lasts until the end of the transaction. It
        finds nothing when the letter is gone.
    """
    return (
        select(Letter.id)
        .where(Letter.id == letter_id)
        # `FOR KEY SHARE`
        .with_for_update(read=True, key_share=True)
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
