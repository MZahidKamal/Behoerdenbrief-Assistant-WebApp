"""Integration tests: two limit checks at the same time (T-207).

Each check runs in its own real connection to the TestDB, like two requests.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
)

from app.core.database import create_database_engine, create_session_factory
from app.features.billing.constants import LimitScope, SubscriptionStatus
from app.features.transactions.exceptions import TransactionLimitReachedError
from app.features.transactions.models import Transaction
from app.features.transactions.service import (
    check_authority_monthly_limit,
    check_total_monthly_limit,
)
from app.features.users.repository import update_last_login_at
from tests.factories.letters import build_letter
from tests.factories.transactions import build_transaction
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_user,
    add_subscription_of_user,
    count_rows,
)
from tests.support.knowledge_requests import wait_until_a_statement_waits

pytestmark = [allure.feature("transactions")]

LIMIT_AT_ONCE_STORY = "PRD B-07"

NOW = datetime(2026, 5, 15, 10, 0, tzinfo=UTC)
# No deadlock and no endless wait can stop the whole run.
MAXIMUM_WAIT_SECONDS = 20


@pytest.fixture
async def engine(migrated_test_database_url: SecretStr) -> AsyncIterator[AsyncEngine]:
    """Give an engine for the extra connections of these tests.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The engine. It is closed after the test.
    """
    engine = create_database_engine(migrated_test_database_url)
    try:
        yield engine
    finally:
        await engine.dispose()


async def _add_user_with_two_places(
    session: AsyncSession, limit_scope: LimitScope
) -> UUID:
    # The limit is 2. The caller commits.
    user_id = (await add_new_user(session)).id
    await add_subscription_of_user(
        session,
        user_id,
        SubscriptionStatus.ACTIVE,
        {"transaction_limit": 2, "limit_scope": limit_scope},
    )
    return user_id


async def _upload(session: AsyncSession, user_id: UUID) -> bool:
    # What the upload route will do: check and insert in one transaction. The
    # caller commits.
    try:
        await check_total_monthly_limit(session, user_id, NOW)
    except TransactionLimitReachedError:
        return False
    await add_and_flush(session, build_transaction(user_id, started_at=NOW))
    return True


async def _set_authority(
    session: AsyncSession, transaction_id: UUID, authority_id: UUID
) -> bool:
    # What the worker will do after the recognition. The caller commits.
    try:
        await check_authority_monthly_limit(session, transaction_id, authority_id, NOW)
    except TransactionLimitReachedError:
        return False
    await session.execute(
        update(Transaction)
        .where(Transaction.id == transaction_id)
        .values(authority_id=authority_id)
    )
    return True


async def _run_second_while_first_is_open(
    engine: AsyncEngine,
    first_session: AsyncSession,
    second: Awaitable[bool],
    *,
    first_commits: bool,
) -> tuple[bool, bool]:
    # Start the second check while the first transaction is open. Wait until it
    # is blocked or has ended, then end the first one. Give the second result
    # and whether it had to wait.
    second_task = asyncio.ensure_future(second)
    waiting_task = asyncio.create_task(wait_until_a_statement_waits(engine))
    await asyncio.wait({second_task, waiting_task}, return_when=asyncio.FIRST_COMPLETED)
    has_waited = not second_task.done()
    waiting_task.cancel()
    with suppress(asyncio.CancelledError):
        await waiting_task

    if first_commits:
        await first_session.commit()
    else:
        await first_session.rollback()
    return await second_task, has_waited


@pytest.mark.parametrize("first_commits", [True, False], ids=["commit", "rollback"])
async def test_two_uploads_never_share_the_last_free_place(
    test_database_session: AsyncSession, engine: AsyncEngine, first_commits: bool
) -> None:
    allure.dynamic.story(LIMIT_AT_ONCE_STORY)

    # Arrange
    user_id = await _add_user_with_two_places(test_database_session, LimitScope.TOTAL)
    await add_and_flush(
        test_database_session, build_transaction(user_id, started_at=NOW)
    )
    await test_database_session.commit()
    create_session = create_session_factory(engine)

    # Act: the first upload has taken the last place, but is not committed.
    async with (
        asyncio.timeout(MAXIMUM_WAIT_SECONDS),
        create_session() as first_session,
        create_session() as second_session,
    ):
        first_passed = await _upload(first_session, user_id)
        second_passed, second_has_waited = await _run_second_while_first_is_open(
            engine,
            first_session,
            _upload(second_session, user_id),
            first_commits=first_commits,
        )
        await second_session.commit()

    # Assert: the place is free again only when the first upload fails.
    assert (first_passed, second_passed) == (True, not first_commits)
    assert second_has_waited is True
    assert await count_rows(test_database_session, Transaction) == 2


async def test_two_letters_never_share_the_last_place_of_an_authority(
    test_database_session: AsyncSession, engine: AsyncEngine
) -> None:
    allure.dynamic.story(LIMIT_AT_ONCE_STORY)

    # Arrange: one letter counts for the authority. Two more are read now.
    session = test_database_session
    user_id = await _add_user_with_two_places(session, LimitScope.PER_AUTHORITY)
    authority_id = (await add_new_authority(session)).id
    await add_and_flush(
        session, build_transaction(user_id, started_at=NOW, authority_id=authority_id)
    )
    new_transactions = [build_transaction(user_id, started_at=NOW) for _ in range(2)]
    for new_transaction in new_transactions:
        await add_and_flush(session, new_transaction)
    first_id, second_id = (new_transaction.id for new_transaction in new_transactions)
    await session.commit()
    create_session = create_session_factory(engine)

    # Act
    async with (
        asyncio.timeout(MAXIMUM_WAIT_SECONDS),
        create_session() as first_session,
        create_session() as second_session,
    ):
        first_passed = await _set_authority(first_session, first_id, authority_id)
        second_passed, second_has_waited = await _run_second_while_first_is_open(
            engine,
            first_session,
            _set_authority(second_session, second_id, authority_id),
            first_commits=True,
        )

    # Assert
    assert (first_passed, second_passed) == (True, False)
    assert second_has_waited is True


async def _upload_in_own_session(
    create_session: async_sessionmaker[AsyncSession], user_id: UUID
) -> bool:
    async with create_session() as session:
        has_passed = await _upload(session, user_id)
        await session.commit()
    return has_passed


async def test_many_uploads_at_once_use_exactly_the_free_places(
    test_database_session: AsyncSession, engine: AsyncEngine
) -> None:
    allure.dynamic.story(LIMIT_AT_ONCE_STORY)

    # Arrange: two free places, six uploads without any order.
    user_id = await _add_user_with_two_places(test_database_session, LimitScope.TOTAL)
    await test_database_session.commit()
    create_session = create_session_factory(engine)

    # Act
    async with asyncio.timeout(MAXIMUM_WAIT_SECONDS):
        results = await asyncio.gather(
            *(_upload_in_own_session(create_session, user_id) for _ in range(6))
        )

    # Assert
    assert sorted(results) == [False, False, False, False, True, True]
    assert await count_rows(test_database_session, Transaction) == 2


async def test_uploads_of_two_users_do_not_wait_for_each_other(
    test_database_session: AsyncSession, engine: AsyncEngine
) -> None:
    allure.dynamic.story(LIMIT_AT_ONCE_STORY)

    # Arrange
    first_user_id, second_user_id = [
        await _add_user_with_two_places(test_database_session, LimitScope.TOTAL)
        for _ in range(2)
    ]
    await test_database_session.commit()
    create_session = create_session_factory(engine)

    # Act: the first upload is still open while the second one runs.
    async with (
        asyncio.timeout(MAXIMUM_WAIT_SECONDS),
        create_session() as first_session,
        create_session() as second_session,
    ):
        await _upload(first_session, first_user_id)
        second_passed, second_has_waited = await _run_second_while_first_is_open(
            engine,
            first_session,
            _upload(second_session, second_user_id),
            first_commits=True,
        )

    # Assert
    assert second_passed is True
    assert second_has_waited is False


async def test_open_upload_does_not_block_other_work_of_the_user(
    test_database_session: AsyncSession, engine: AsyncEngine
) -> None:
    allure.dynamic.story(LIMIT_AT_ONCE_STORY)

    # Arrange: a waiting statement ends with an error after one second.
    user_id = await _add_user_with_two_places(test_database_session, LimitScope.TOTAL)
    await test_database_session.commit()
    create_session = create_session_factory(engine)

    # Act: the upload is open. Another request of the same user saves its
    # activity and a new row that refers to the user.
    async with (
        asyncio.timeout(MAXIMUM_WAIT_SECONDS),
        create_session() as upload_session,
        create_session() as other_session,
    ):
        await _upload(upload_session, user_id)
        await other_session.execute(text("SET LOCAL lock_timeout = '1s'"))
        await update_last_login_at(other_session, user_id, NOW, NOW - timedelta(days=1))
        await add_and_flush(other_session, build_letter(user_id))
        await other_session.commit()
        is_upload_still_open = upload_session.in_transaction()

    # Assert: nothing waited, although the upload had not ended.
    assert is_upload_still_open is True
