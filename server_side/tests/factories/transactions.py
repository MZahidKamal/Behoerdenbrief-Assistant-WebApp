"""Factories for rows of the `transactions` feature with invented data."""

from datetime import UTC, datetime
from uuid import UUID

from app.features.transactions.constants import TransactionKind, TransactionStatus
from app.features.transactions.models import Transaction

# An invented upload time.
INVENTED_START_TIME = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def build_transaction_column_values(
    user_id: UUID, **column_values: object
) -> dict[str, object]:
    """Build the column values of a new transaction with invented data.

    Args:
        user_id: The id of a saved user, who owns the transaction.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The values of all required columns that have no database default.
    """
    invented_column_values: dict[str, object] = {
        "user_id": user_id,
        "transaction_kind": TransactionKind.UPLOADED_LETTER,
        "transaction_status": TransactionStatus.STARTED,
        "started_at": INVENTED_START_TIME,
    }
    return invented_column_values | column_values


def build_transaction(user_id: UUID, **column_values: object) -> Transaction:
    """Build a new, unsaved `Transaction` with invented data.

    Args:
        user_id: The id of a saved user, who owns the transaction.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The transaction. Add it to a session to save it.
    """
    return Transaction(**build_transaction_column_values(user_id, **column_values))
