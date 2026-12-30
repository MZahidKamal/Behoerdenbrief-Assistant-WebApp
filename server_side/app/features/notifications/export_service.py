"""What the data export says about the push messages (PRD H-06, MEMORY D-377)."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.notifications import push_subscription_repository


async def read_push_devices_for_export(
    database_session: AsyncSession, user_id: UUID
) -> list[dict[str, object]]:
    """Read the browsers of a user that get push messages.

    Args:
        database_session: A session that only reads.
        user_id: The owner.

    Returns:
        The browsers, the newest first.
    """
    # Named one by one. The address and the keys stay out: whoever finds the
    # file could take over the subscription with them.
    return [
        {
            "device_description": row.device_description,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
            "last_successful_push_at": row.last_successful_push_at,
        }
        for row in await push_subscription_repository.list_push_subscriptions(
            database_session, user_id
        )
    ]
