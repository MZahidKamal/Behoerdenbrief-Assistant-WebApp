"""Integration tests: the queries of the users repository on the TestDB."""

from uuid import uuid4

import allure
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.repository import get_user_by_id
from tests.factories.users import build_user

pytestmark = [allure.feature("users")]

# The rule these tests check (RULES §10.3, MEMORY D-119).
REPOSITORY_STORY = "RULES §4.1"


async def test_get_user_by_id_returns_user_when_row_exists(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: two accounts, so the query must pick the right one.
    wanted_user = build_user()
    wanted_user_id = wanted_user.id
    other_user = build_user()
    test_database_session.add_all([wanted_user, other_user])
    await test_database_session.commit()
    # Forget the saved objects, so the query really reads the row.
    test_database_session.expunge_all()

    # Act
    loaded_user = await get_user_by_id(test_database_session, wanted_user_id)

    # Assert
    assert loaded_user is not None
    assert loaded_user.id == wanted_user_id


async def test_get_user_by_id_returns_none_when_row_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(REPOSITORY_STORY)

    # Arrange: one account with another id.
    test_database_session.add(build_user())
    await test_database_session.commit()

    # Act
    loaded_user = await get_user_by_id(test_database_session, uuid4())

    # Assert
    assert loaded_user is None
