"""Integration tests: the read-only snapshot of `app/core/database.py`."""

import allure
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import open_read_only_snapshot
from app.features.authorities.models import Authority
from tests.factories.authorities import build_authority
from tests.support.database_rows import add_new_authority, count_rows
from tests.support.knowledge_search import get_session_factory

pytestmark = [allure.feature("core")]

SNAPSHOT_STORY = "RULES §4.2"


async def test_snapshot_does_not_see_a_later_commit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SNAPSHOT_STORY)

    # Arrange
    session_factory = get_session_factory(test_database_session)
    async with open_read_only_snapshot(session_factory) as snapshot_session:
        count_before = await count_rows(snapshot_session, Authority)

        # Act: another transaction commits between two statements.
        await add_new_authority(test_database_session)
        await test_database_session.commit()

        # Assert
        assert await count_rows(snapshot_session, Authority) == count_before == 0
    async with open_read_only_snapshot(session_factory) as later_session:
        assert await count_rows(later_session, Authority) == 1


async def test_snapshot_refuses_to_write(test_database_session: AsyncSession) -> None:
    allure.dynamic.story(SNAPSHOT_STORY)

    session_factory = get_session_factory(test_database_session)
    async with open_read_only_snapshot(session_factory) as snapshot_session:
        snapshot_session.add(build_authority())

        with pytest.raises(DBAPIError, match="read-only transaction"):
            await snapshot_session.flush()


async def test_connection_of_a_snapshot_is_normal_again_afterwards(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SNAPSHOT_STORY)

    # Arrange: the pool gives the same connection to the next session.
    session_factory = get_session_factory(test_database_session)
    process_id_query = text("SELECT pg_backend_pid()")
    async with open_read_only_snapshot(session_factory) as snapshot_session:
        snapshot_process_id = await snapshot_session.scalar(process_id_query)

    # Act
    async with session_factory() as next_session:
        next_process_id = await next_session.scalar(process_id_query)
        isolation_level = await next_session.scalar(text("SHOW transaction_isolation"))
        is_read_only = await next_session.scalar(text("SHOW transaction_read_only"))

    # Assert
    assert next_process_id == snapshot_process_id
    assert (isolation_level, is_read_only) == ("read committed", "off")
