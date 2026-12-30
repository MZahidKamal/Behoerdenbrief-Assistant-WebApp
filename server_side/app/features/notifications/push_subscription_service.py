"""Business rules of the push subscriptions (API_DESIGN §4.3, MEMORY D-377).

A push subscription is one browser that gets push messages. Its address and its
secret come from the browser and are as good as passwords.

Lock order: first the row of the user (MEMORY D-228), then the address, then the
rows of the subscriptions by their id. The new row comes last.

This module imports `users.service`, so `users.service` must never import it.
"""

import hmac
from collections.abc import Sequence
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.notifications import push_subscription_repository as repository
from app.features.notifications.exceptions import (
    PushAddressTakenError,
    PushSubscriptionNotFoundError,
)
from app.features.notifications.models import PushSubscription
from app.features.notifications.push_subscription_repository import (
    NewPushSubscription,
)
from app.features.users import service as users_service

# A person has a few devices. Every reminder is sent to each of them.
MAXIMUM_PUSH_SUBSCRIPTIONS_PER_USER: Final = 10


async def save_push_subscription(
    database_session: AsyncSession, user_id: UUID, values: NewPushSubscription
) -> tuple[PushSubscription, bool]:
    """Save the browser of a user, or save its values again.

    On a shared device the browser gives the same address to the next user. Then
    the subscription moves: the old row goes, so the user before gets nothing
    on this device any more. Only somebody who also knows both keys can move
    it.

    Args:
        database_session: The session of the request. It has no lock yet.
        user_id: The account id.
        values: The checked values of the browser.

    Returns:
        The saved row, and `True` when it is a new one for this user.

    Raises:
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
        PushAddressTakenError: The address belongs to another account, and the
            keys are not the same.
    """
    await users_service.keep_account_open(database_session, user_id, is_shared=False)
    await repository.lock_push_address(database_session, values.endpoint_url)
    locked_rows = await repository.lock_push_subscriptions(
        database_session, user_id, values.endpoint_url
    )
    same_address = next(
        (row for row in locked_rows if row.endpoint_url == values.endpoint_url), None
    )

    if same_address is not None and same_address.user_id == user_id:
        await repository.update_push_subscription(
            database_session, same_address.id, values
        )
        await database_session.refresh(same_address)
        return same_address, False

    if same_address is not None and not _has_same_keys(same_address, values):
        raise PushAddressTakenError

    own_ids = [row.id for row in locked_rows if row.user_id == user_id]
    # The oldest ones go, so that the new one still fits.
    surplus_count = max(0, len(own_ids) + 1 - MAXIMUM_PUSH_SUBSCRIPTIONS_PER_USER)
    ids_to_delete = own_ids[:surplus_count]
    if same_address is not None:
        ids_to_delete.append(same_address.id)
    await repository.delete_push_subscriptions(database_session, ids_to_delete)
    new_row = await repository.create_push_subscription(
        database_session, user_id, values
    )
    return new_row, True


async def list_push_subscriptions(
    database_session: AsyncSession, user_id: UUID
) -> Sequence[PushSubscription]:
    """List the browsers of a user, the newest first.

    Args:
        database_session: The session of the caller.
        user_id: The account id.

    Returns:
        The rows. Never give the address or a key of them to anybody.
    """
    return await repository.list_push_subscriptions(database_session, user_id)


async def delete_push_subscription(
    database_session: AsyncSession, user_id: UUID, push_subscription_id: UUID
) -> None:
    """Delete one browser of a user.

    Args:
        database_session: The session of the request.
        user_id: The account id.
        push_subscription_id: The subscription.

    Raises:
        PushSubscriptionNotFoundError: This user has no such subscription.
    """
    if not await repository.delete_push_subscription_of_user(
        database_session, user_id, push_subscription_id
    ):
        raise PushSubscriptionNotFoundError


async def delete_all_push_subscriptions_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete every browser of a user, when the account is deleted.

    Args:
        database_session: The session that holds the lock of the account.
        user_id: The account id.
    """
    await repository.delete_all_push_subscriptions_of_user(database_session, user_id)


def _has_same_keys(row: PushSubscription, values: NewPushSubscription) -> bool:
    # Both comparisons always run and take the same time for every value.
    is_same_public_key = hmac.compare_digest(row.public_key, values.public_key)
    is_same_secret = hmac.compare_digest(
        row.authentication_secret, values.authentication_secret
    )
    return is_same_public_key and is_same_secret
