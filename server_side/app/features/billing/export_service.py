"""The subscriptions and invoices of a user for the data export (MEMORY D-371)."""

from dataclasses import asdict
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.billing import export_repository


async def read_billing_for_export(
    database_session: AsyncSession, user_id: UUID
) -> dict[str, object]:
    """Read the trial, the paid subscriptions and the invoices of a user.

    Args:
        database_session: The session of the caller. It is only read.
        user_id: The account.

    Returns:
        Two lists, each with the oldest entry first. Both can be empty.
    """
    subscriptions = await export_repository.list_subscriptions(
        database_session, user_id
    )
    invoices = await export_repository.list_invoices(database_session, user_id)
    # The two classes have exactly the fields of the export. None of them holds
    # an id or a link of Stripe.
    return {
        "subscriptions": [asdict(subscription) for subscription in subscriptions],
        "invoices": [asdict(invoice) for invoice in invoices],
    }
