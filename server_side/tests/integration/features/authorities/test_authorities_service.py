"""Integration tests for the `authorities` service on the TestDB."""

from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.features.admin import repository as admin_repository
from app.features.authorities import service
from app.features.authorities.exceptions import AuthorityNotFoundError
from app.features.authorities.service import AuthorityChange, AuthoritySummary
from tests.factories.authorities import build_authority
from tests.factories.knowledge import build_knowledge_source
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_user,
)
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("authorities")]

ACTIVE_LOOKUP_STORY = "API_DESIGN §4.3"
ADMIN_AUTHORITIES_STORY = "API_DESIGN §5.2"


async def test_require_active_authority_by_id_returns_active_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ACTIVE_LOOKUP_STORY)

    # Arrange: two authorities, so the query must pick the right one.
    wanted_authority = build_authority(display_name="Test Authority Wanted")
    test_database_session.add_all([wanted_authority, build_authority()])
    await test_database_session.commit()
    wanted_authority_id = wanted_authority.id
    test_database_session.expunge_all()

    # Act
    summary = await service.require_active_authority_by_id(
        test_database_session, wanted_authority_id
    )

    # Assert
    assert summary == AuthoritySummary(
        id=wanted_authority_id, display_name="Test Authority Wanted"
    )


async def test_require_active_authority_by_id_raises_for_inactive_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ACTIVE_LOOKUP_STORY)

    # Arrange
    inactive_authority = build_authority(
        display_name="Test Authority Inactive", is_active=False
    )
    test_database_session.add(inactive_authority)
    await test_database_session.commit()
    inactive_authority_id = inactive_authority.id
    test_database_session.expunge_all()

    # Act and assert
    with pytest.raises(AuthorityNotFoundError):
        await service.require_active_authority_by_id(
            test_database_session, inactive_authority_id
        )


async def test_require_active_authority_by_id_raises_for_unknown_id(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ACTIVE_LOOKUP_STORY)

    # Act and assert
    with pytest.raises(AuthorityNotFoundError):
        await service.require_active_authority_by_id(test_database_session, uuid4())


async def _save_authority_with_sources(
    session: AsyncSession, *indexing_statuses: str
) -> UUID:
    # One source for each status, all of the same new authority.
    authority = await add_new_authority(session)
    for indexing_status in indexing_statuses:
        await add_and_flush(
            session,
            build_knowledge_source(authority.id, indexing_status=indexing_status),
        )
    return authority.id


async def _read_source_counts(session: AsyncSession) -> dict[UUID, tuple[int, int]]:
    # All sources and the indexed ones, per authority of the admin list.
    return {
        admin_authority.id: (
            admin_authority.knowledge_source_count,
            admin_authority.indexed_knowledge_source_count,
        )
        for admin_authority in await service.list_all_authorities(session)
    }


async def test_list_all_authorities_counts_the_sources_of_each_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: different numbers, so a mixed-up authority is found. Only
    # `indexed` counts in the second number.
    without_source_id = await _save_authority_with_sources(test_database_session)
    with_one_source_id = await _save_authority_with_sources(
        test_database_session, "indexed"
    )
    with_many_sources_id = await _save_authority_with_sources(
        test_database_session,
        *("indexed", "indexed", "pending", "processing", "failed"),
    )
    without_indexed_source_id = await _save_authority_with_sources(
        test_database_session, "pending", "processing", "failed"
    )

    # Act
    source_counts = await _read_source_counts(test_database_session)

    # Assert
    assert source_counts == {
        without_source_id: (0, 0),
        with_one_source_id: (1, 1),
        with_many_sources_id: (5, 2),
        without_indexed_source_id: (3, 0),
    }


async def test_list_all_authorities_sends_the_same_queries_for_more_rows(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange
    engine = test_database_session.bind
    assert isinstance(engine, AsyncEngine)
    await _save_authority_with_sources(test_database_session, "indexed")

    # Act
    with record_sql_statements(engine, "SELECT") as statements_for_one:
        await _read_source_counts(test_database_session)
    for _ in range(4):
        await _save_authority_with_sources(test_database_session, "indexed", "failed")
    with record_sql_statements(engine, "SELECT") as statements_for_five:
        source_counts = await _read_source_counts(test_database_session)

    # Assert: one query for the authorities and one for all counts.
    assert len(source_counts) == 5
    assert len(statements_for_one) == 2
    assert len(statements_for_five) == 2


@pytest.mark.parametrize(
    "authority_change",
    [AuthorityChange(is_active=False), AuthorityChange()],
    ids=["one_change", "no_change"],
)
async def test_update_authority_returns_the_counts_of_its_sources(
    test_database_session: AsyncSession, authority_change: AuthorityChange
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: a second authority, whose sources must not count here.
    admin_user = await add_new_user(test_database_session)
    authority_id = await _save_authority_with_sources(
        test_database_session, "indexed", "pending", "pending"
    )
    await _save_authority_with_sources(test_database_session, "indexed", "indexed")

    # Act
    admin_authority = await service.update_authority(
        test_database_session,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.id,
        authority_id=authority_id,
        authority_change=authority_change,
    )

    # Assert
    assert admin_authority.knowledge_source_count == 3
    assert admin_authority.indexed_knowledge_source_count == 1
