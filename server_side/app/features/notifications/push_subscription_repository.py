"""Database queries of the push subscriptions (DATA_MODEL §3.1, MEMORY D-377).

A repository only reads and writes rows. It never commits (RULES §4.2). Every
statement that locks several rows takes them in the order of their id.
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.notifications.models import PushSubscription


@dataclass(frozen=True)
class NewPushSubscription:
    """The checked values of one browser.

    Attributes:
        endpoint_url: The address at the push service. As good as a secret.
        public_key: The public key of the browser as base64url.
        authentication_secret: The secret of the browser as base64url.
        device_description: The browser and the device, or `None`.
    """

    endpoint_url: str = field(repr=False)
    public_key: str = field(repr=False)
    authentication_secret: str = field(repr=False)
    device_description: str | None = field(repr=False)


async def lock_push_address(database_session: AsyncSession, endpoint_url: str) -> None:
    """Let only one transaction at a time save this address.

    A lock of a row cannot do this, because the row may not exist yet.

    Args:
        database_session: The session of the current transaction.
        endpoint_url: The address at the push service.
    """
    await database_session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(endpoint_url, 0)))
    )


async def lock_push_subscriptions(
    database_session: AsyncSession, user_id: UUID, endpoint_url: str
) -> list[PushSubscription]:
    """Lock all subscriptions of a user and the one with this address.

    Args:
        database_session: The session of the current transaction.
        user_id: The account id.
        endpoint_url: The address. Its row can belong to another account.

    Returns:
        The rows, the one saved or used longest ago first.
    """
    result = await database_session.scalars(
        select(PushSubscription)
        .where(
            or_(
                PushSubscription.user_id == user_id,
                PushSubscription.endpoint_url == endpoint_url,
            )
        )
        .order_by(PushSubscription.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    # The lock needs the order of the ids, so the order by time comes after it.
    return sorted(result, key=lambda row: (row.updated_at, row.id))


async def create_push_subscription(
    database_session: AsyncSession, user_id: UUID, values: NewPushSubscription
) -> PushSubscription:
    """Save a new subscription.

    Args:
        database_session: The session that holds the lock of `lock_push_address`.
        user_id: The account id.
        values: The checked values of the browser.

    Returns:
        The new row with the values of the database.
    """
    push_subscription = PushSubscription(
        user_id=user_id,
        endpoint_url=values.endpoint_url,
        public_key=values.public_key,
        authentication_secret=values.authentication_secret,
        device_description=values.device_description,
    )
    database_session.add(push_subscription)
    await database_session.flush()
    return push_subscription


async def update_push_subscription(
    database_session: AsyncSession,
    push_subscription_id: UUID,
    values: NewPushSubscription,
) -> None:
    """Save the values of a browser again.

    A direct statement: it also runs when no value is new. So the trigger always
    sets `updated_at`, and the device counts as just used.

    Args:
        database_session: The session that holds the lock of the row.
        push_subscription_id: The row of the same address.
        values: The checked values of the browser.
    """
    await database_session.execute(
        update(PushSubscription)
        .where(PushSubscription.id == push_subscription_id)
        .values(
            public_key=values.public_key,
            authentication_secret=values.authentication_secret,
            device_description=values.device_description,
        )
        .execution_options(synchronize_session=False)
    )


async def delete_push_subscriptions(
    database_session: AsyncSession, push_subscription_ids: Collection[UUID]
) -> None:
    """Delete subscriptions whose rows are already locked.

    Args:
        database_session: The session that holds the locks.
        push_subscription_ids: The rows, at most a few.
    """
    if push_subscription_ids:
        await database_session.execute(
            delete(PushSubscription)
            .where(PushSubscription.id.in_(push_subscription_ids))
            .execution_options(synchronize_session=False)
        )


async def delete_push_subscription_of_user(
    database_session: AsyncSession, user_id: UUID, push_subscription_id: UUID
) -> bool:
    """Delete one subscription, but only of this user.

    Args:
        database_session: The session of the current transaction.
        user_id: The account id.
        push_subscription_id: The subscription.

    Returns:
        `False` when this user has no such subscription.
    """
    deleted_id = await database_session.scalar(
        delete(PushSubscription)
        .where(
            PushSubscription.id == push_subscription_id,
            PushSubscription.user_id == user_id,
        )
        .returning(PushSubscription.id)
        .execution_options(synchronize_session=False)
    )
    return deleted_id is not None


async def delete_all_push_subscriptions_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete every subscription of a user.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account id.
    """
    # The same order as in `lock_push_subscriptions`, so two transactions never
    # wait for each other in a circle.
    locked_ids = (
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user_id)
        .order_by(PushSubscription.id)
        .with_for_update()
    )
    await delete_push_subscriptions(
        database_session, (await database_session.scalars(locked_ids)).all()
    )


async def list_push_subscriptions(
    database_session: AsyncSession, user_id: UUID
) -> list[PushSubscription]:
    """List the subscriptions of a user, the newest first.

    Args:
        database_session: The session of the caller.
        user_id: The account id.

    Returns:
        The rows. Never give the address or a key of them to anybody.
    """
    result = await database_session.scalars(
        select(PushSubscription)
        .where(PushSubscription.user_id == user_id)
        .order_by(PushSubscription.created_at.desc(), PushSubscription.id.desc())
    )
    return list(result)
