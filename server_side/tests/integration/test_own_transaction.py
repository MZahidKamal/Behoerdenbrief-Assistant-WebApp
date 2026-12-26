"""Integration tests: the own transaction of `app/core/database.py`."""

import asyncio
from datetime import timedelta

import allure
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import open_own_transaction
from app.features.authorities.models import Authority
from tests.factories.authorities import build_authority
from tests.support.database_rows import add_new_authority, count_rows
from tests.support.knowledge_search import get_session_factory

pytestmark = [allure.feature("core")]

TRANSACTION_STORY = "RULES §4.2"

LONG_LIMIT = timedelta(seconds=5)
SHORT_LIMIT = timedelta(milliseconds=100)


async def test_own_transaction_keeps_its_row_when_the_caller_rolls_back(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRANSACTION_STORY)

    # Arrange: the caller has a transaction with a row of its own.
    await add_new_authority(test_database_session)

    # Act
    async with open_own_transaction(
        get_session_factory(test_database_session), lock_timeout=LONG_LIMIT
    ) as own_session:
        own_authority = build_authority()
        own_session.add(own_authority)
    await test_database_session.rollback()

    # Assert
    saved_ids = await test_database_session.scalars(select(Authority.id))
    assert list(saved_ids) == [own_authority.id]


async def test_own_transaction_saves_nothing_after_an_error(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRANSACTION_STORY)

    with pytest.raises(RuntimeError, match="invented problem"):
        async with open_own_transaction(
            get_session_factory(test_database_session), lock_timeout=LONG_LIMIT
        ) as own_session:
            await add_new_authority(own_session)
            raise RuntimeError("invented problem")

    assert await count_rows(test_database_session, Authority) == 0


async def test_own_transaction_ends_with_an_error_when_a_lock_is_held(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRANSACTION_STORY)

    # Arrange: the caller holds the lock and waits for the own transaction.
    authority = await add_new_authority(test_database_session)
    await test_database_session.commit()
    lock_statement = (
        select(Authority).where(Authority.id == authority.id).with_for_update()
    )
    await test_database_session.execute(lock_statement)

    async def wait_for_the_lock() -> None:
        async with open_own_transaction(
            get_session_factory(test_database_session), lock_timeout=SHORT_LIMIT
        ) as own_session:
            await own_session.execute(lock_statement)

    # Act: without the limit, this would wait for ever, so the test stops it.
    [error] = await asyncio.gather(
        asyncio.wait_for(wait_for_the_lock(), timeout=5), return_exceptions=True
    )

    # Assert
    assert isinstance(error, DBAPIError)
    assert "lock timeout" in str(error)


async def test_lock_limit_ends_with_the_own_transaction(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TRANSACTION_STORY)

    # Arrange: the pool gives the same connection to the next session.
    session_factory = get_session_factory(test_database_session)
    process_id_query = text("SELECT pg_backend_pid()")
    limit_query = text("SHOW lock_timeout")
    async with open_own_transaction(
        session_factory, lock_timeout=SHORT_LIMIT
    ) as own_session:
        own_process_id = await own_session.scalar(process_id_query)
        own_limit = await own_session.scalar(limit_query)

    # Act
    async with session_factory() as next_session:
        next_process_id = await next_session.scalar(process_id_query)
        next_limit = await next_session.scalar(limit_query)

    # Assert
    assert next_process_id == own_process_id
    assert (own_limit, next_limit) == ("100ms", "0")
