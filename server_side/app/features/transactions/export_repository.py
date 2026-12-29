"""Database query for the data export of the transactions (T-340)."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.transactions.models import Transaction


@dataclass(frozen=True, kw_only=True)
class OwnTransaction:
    """One transaction for the user who has started it."""

    transaction_number: str
    transaction_kind: str
    authority_id: UUID | None
    transaction_status: str
    started_at: datetime
    completed_at: datetime | None


async def list_transactions_of_user(
    database_session: AsyncSession, user_id: UUID
) -> list[OwnTransaction]:
    """Read all transactions of one user, the oldest first.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The transactions in any status.
    """
    rows = await database_session.execute(
        select(
            Transaction.transaction_number,
            Transaction.transaction_kind,
            Transaction.authority_id,
            Transaction.transaction_status,
            Transaction.started_at,
            Transaction.completed_at,
        )
        .where(Transaction.user_id == user_id)
        .order_by(Transaction.started_at, Transaction.transaction_number)
    )
    return [OwnTransaction(**row) for row in rows.mappings()]
