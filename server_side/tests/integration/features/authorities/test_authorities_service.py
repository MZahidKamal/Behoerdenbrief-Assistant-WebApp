"""Integration tests for the `authorities` service on the TestDB."""

from uuid import uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import service
from app.features.authorities.exceptions import AuthorityNotFoundError
from app.features.authorities.service import AuthoritySummary
from tests.factories.authorities import build_authority

pytestmark = [allure.feature("authorities")]

ACTIVE_LOOKUP_STORY = "API_DESIGN §4.3"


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
