"""The transactions of a user for the data export (PRD H-06, MEMORY D-371).

Tokens, costs and tool calls are internal, so they stay out (SECURITY §16.3).
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import service as authorities_service
from app.features.transactions import export_repository


async def read_transactions_for_export(
    database_session: AsyncSession, user_id: UUID
) -> list[dict[str, object]]:
    """List all transactions of a user, the oldest first.

    A transaction stays when its letter was deleted, so the list can be longer
    than the list of letters.

    Args:
        database_session: The session of the caller. It is only read.
        user_id: The account.

    Returns:
        The values of each transaction. The authority is `None` until the AI has
        recognised it.
    """
    transactions = await export_repository.list_transactions_of_user(
        database_session, user_id
    )
    authorities = await authorities_service.get_authority_summaries(
        database_session,
        {
            transaction.authority_id
            for transaction in transactions
            if transaction.authority_id is not None
        },
    )
    return [
        {
            "transaction_number": transaction.transaction_number,
            "transaction_kind": transaction.transaction_kind,
            "transaction_status": transaction.transaction_status,
            "authority": (
                None
                if transaction.authority_id is None
                else authorities[transaction.authority_id].display_name
            ),
            "started_at": transaction.started_at,
            "completed_at": transaction.completed_at,
        }
        for transaction in transactions
    ]
