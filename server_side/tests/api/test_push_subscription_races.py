"""API tests: push subscriptions in two transactions with a fixed order.

The first transaction stays open until the second one waits or has ended. So
each test needs its lock every time, and not only by chance (MEMORY D-377).
"""

from datetime import timedelta
from typing import Final
from uuid import UUID

import allure
import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.core.security import AccountDeletedError
from app.features.notifications.models import PushSubscription
from app.features.notifications.push_subscription_repository import (
    NewPushSubscription,
)
from app.features.notifications.push_subscription_service import (
    delete_all_push_subscriptions_of_user,
    save_push_subscription,
)
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.repository import lock_account
from app.integrations.web_push.base import PushSubscriptionTarget
from tests.support.authenticated_requests import NOW
from tests.support.own_account_requests import save_encrypted_user
from tests.support.push_subscription_rows import (
    build_browser_target,
    build_push_subscription,
)
from tests.support.sessions_at_once import run_second_while_first_is_open

pytestmark = [allure.feature("notifications"), allure.story("MEMORY D-377")]

SAVED: Final = "saved"


@pytest.fixture
async def user_ids(test_database_engine: AsyncEngine) -> tuple[UUID, UUID]:
    """Save two active users."""
    first, second = [
        await save_encrypted_user(
            test_database_engine,
            AccountStatus.ACTIVE,
            f"{name}@example.test",
            with_address=False,
        )
        for name in ("first", "second")
    ]
    return first, second


async def _save(
    session: AsyncSession, user_id: UUID, target: PushSubscriptionTarget
) -> None:
    await save_push_subscription(
        session,
        user_id,
        NewPushSubscription(
            endpoint_url=target.endpoint_url,
            public_key=target.public_key,
            authentication_secret=target.authentication_secret,
            device_description=None,
        ),
    )


async def _save_in_own_session(
    engine: AsyncEngine, user_id: UUID, target: PushSubscriptionTarget
) -> str:
    """Save and commit. Give the kind of the error, so an assert can show it."""
    async with create_session_factory(engine)() as session:
        try:
            await _save(session, user_id, target)
            await session.commit()
        except (DBAPIError, AccountDeletedError) as error:
            return type(error).__name__
    return SAVED


async def _read_owners(engine: AsyncEngine) -> dict[str, UUID]:
    async with create_session_factory(engine)() as session:
        rows = await session.execute(
            select(PushSubscription.endpoint_url, PushSubscription.user_id)
        )
        return {url.rpartition("/")[2]: user_id for url, user_id in rows}


@pytest.mark.parametrize("first_commits", [True, False])
async def test_the_same_new_address_waits_for_the_first_user(
    test_database_engine: AsyncEngine,
    user_ids: tuple[UUID, UUID],
    *,
    first_commits: bool,
) -> None:
    first_user_id, second_user_id = user_ids
    target = build_browser_target("shared")

    async with create_session_factory(test_database_engine)() as first_session:
        await _save(first_session, first_user_id, target)
        outcome, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            first_session,
            _save_in_own_session(test_database_engine, second_user_id, target),
            first_commits=first_commits,
        )

    assert (outcome, has_waited) == (SAVED, True)
    assert await _read_owners(test_database_engine) == {"shared": second_user_id}


async def test_two_new_browsers_of_one_user_keep_the_limit(
    test_database_engine: AsyncEngine, user_ids: tuple[UUID, UUID]
) -> None:
    user_id, _ = user_ids
    names = [f"b{number:02d}" for number in range(10)]
    async with create_session_factory(test_database_engine)() as session:
        session.add_all(
            build_push_subscription(
                user_id,
                build_browser_target(name),
                updated_at=NOW - timedelta(days=100 - position),
            )
            for position, name in enumerate(names)
        )
        await session.commit()

    async with create_session_factory(test_database_engine)() as first_session:
        await _save(first_session, user_id, build_browser_target("c1"))
        outcome, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            first_session,
            _save_in_own_session(
                test_database_engine, user_id, build_browser_target("c2")
            ),
            first_commits=True,
        )

    assert (outcome, has_waited) == (SAVED, True)
    owners = await _read_owners(test_database_engine)
    assert sorted(owners) == [*names[2:], "c1", "c2"]


async def test_nothing_is_saved_after_the_deletion_of_the_account(
    test_database_engine: AsyncEngine, user_ids: tuple[UUID, UUID]
) -> None:
    user_id, _ = user_ids

    async with create_session_factory(test_database_engine)() as first_session:
        # What `delete_account` does with the row and the browsers.
        await lock_account(first_session, user_id, is_shared=False)
        await first_session.execute(
            update(User)
            .where(User.id == user_id)
            .values(account_status=AccountStatus.DELETED, deleted_at=NOW)
        )
        await delete_all_push_subscriptions_of_user(first_session, user_id)
        outcome, has_waited = await run_second_while_first_is_open(
            test_database_engine,
            first_session,
            _save_in_own_session(
                test_database_engine, user_id, build_browser_target("phone")
            ),
            first_commits=True,
        )

    assert (outcome, has_waited) == ("AccountDeletedError", True)
    assert await _read_owners(test_database_engine) == {}
