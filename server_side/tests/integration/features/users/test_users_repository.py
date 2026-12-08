"""Integration tests: the queries of the users repository on the TestDB."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import allure
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.repository import get_user_by_id, update_last_login_at
from tests.factories.users import build_user

pytestmark = [allure.feature("users")]

# The rules these tests check (RULES §10.3, MEMORY D-119).
REPOSITORY_STORY = "RULES §4.1"
LAST_ACTIVITY_STORY = "API_DESIGN §2.5"

# An invented "now" and the limit one day before it. A stored value older
# than the limit is replaced; a value equal to it or newer is kept.
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
OUTDATED_BEFORE = NOW - timedelta(days=1)


async def _update_and_commit(database_session: AsyncSession, user_id: UUID) -> None:
    # Run the update and commit, like a request does at its end (RULES §4.2).
    await update_last_login_at(
        database_session,
        user_id,
        last_login_at=NOW,
        outdated_before=OUTDATED_BEFORE,
    )
    await database_session.commit()


async def _read_stored_last_login_at(
    database_session: AsyncSession, user_id: UUID
) -> datetime | None:
    # Forget the loaded objects, so the query really reads the row.
    database_session.expunge_all()
    user = await get_user_by_id(database_session, user_id)
    assert user is not None
    return user.last_login_at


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


async def test_update_last_login_at_sets_value_when_value_is_empty(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: an account without any recorded activity.
    user = build_user(last_login_at=None)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, user_id)

    # Assert
    assert await _read_stored_last_login_at(test_database_session, user_id) == NOW


async def test_update_last_login_at_sets_value_when_value_is_older_than_limit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the stored value is one second older than the limit.
    user = build_user(last_login_at=OUTDATED_BEFORE - timedelta(seconds=1))
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, user_id)

    # Assert
    assert await _read_stored_last_login_at(test_database_session, user_id) == NOW


async def test_update_last_login_at_keeps_value_when_value_equals_limit(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the stored value is exactly one day old, so it is still fresh.
    user = build_user(last_login_at=OUTDATED_BEFORE)
    user_id = user.id
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, user_id)

    # Assert
    stored_last_login_at = await _read_stored_last_login_at(
        test_database_session, user_id
    )
    assert stored_last_login_at == OUTDATED_BEFORE


async def test_update_last_login_at_changes_only_given_user(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: two accounts without any recorded activity.
    wanted_user = build_user(last_login_at=None)
    wanted_user_id = wanted_user.id
    other_user = build_user(last_login_at=None)
    other_user_id = other_user.id
    test_database_session.add_all([wanted_user, other_user])
    await test_database_session.commit()

    # Act
    await _update_and_commit(test_database_session, wanted_user_id)

    # Assert
    wanted_last_login_at = await _read_stored_last_login_at(
        test_database_session, wanted_user_id
    )
    other_last_login_at = await _read_stored_last_login_at(
        test_database_session, other_user_id
    )
    assert wanted_last_login_at == NOW
    assert other_last_login_at is None
