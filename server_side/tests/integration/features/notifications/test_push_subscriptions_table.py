"""Integration tests: the table `push_subscriptions` and its migration.

A refused row must name its own constraint, so a test can never pass because of
another error.

The migration tests are normal `def` functions, not `async def`, because our
`env.py` calls `asyncio.run(...)`.
"""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.notifications.models import PushSubscription
from app.features.users.models import User
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    build_alembic_configuration_for_test_database,
    open_default_rights_at_revision,
)
from tests.support.push_subscription_rows import (
    build_browser_target,
    build_push_subscription,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("notifications"), allure.story("DATA_MODEL §3.1")]

TABLE_NAME = "push_subscriptions"
# The migration just before `add_push_subscriptions`.
PREVIOUS_MIGRATION_REVISION_ID = "d4b81e6f9a37"


async def _save_user(session: AsyncSession) -> UUID:
    user = build_user()
    await add_and_flush(session, user)
    return user.id


async def test_a_subscription_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    user_id = await _save_user(test_database_session)

    row = build_push_subscription(
        user_id, build_browser_target("one"), device_description=None
    )
    await add_and_flush(test_database_session, row)

    # `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(row.id, UUID)
    assert row.device_description is None
    assert row.last_successful_push_at is None
    assert (row.created_at, row.updated_at) == (current_time, current_time)


async def test_an_update_sets_updated_at(test_database_session: AsyncSession) -> None:
    user_id = await _save_user(test_database_session)
    row = build_push_subscription(user_id, build_browser_target("one"))
    await add_and_flush(test_database_session, row)
    current_time = await test_database_session.scalar(select(func.now()))
    assert current_time is not None

    # An old value, so the value of the trigger is another one.
    row.updated_at = current_time - timedelta(days=1)
    await test_database_session.flush()
    await test_database_session.refresh(row)

    assert row.updated_at == current_time


@pytest.mark.parametrize(
    ("column_name", "value", "constraint_name"),
    [
        ("endpoint_url", "a" * 2_001, "ck_push_subscriptions_endpoint_url_length"),
        ("public_key", "a" * 86, "ck_push_subscriptions_public_key_length"),
        ("public_key", "a" * 88, "ck_push_subscriptions_public_key_length"),
        (
            "authentication_secret",
            "a" * 21,
            "ck_push_subscriptions_authentication_secret_length",
        ),
        (
            "authentication_secret",
            "a" * 23,
            "ck_push_subscriptions_authentication_secret_length",
        ),
        ("device_description", "", "ck_push_subscriptions_device_description_length"),
        (
            "device_description",
            "a" * 201,
            "ck_push_subscriptions_device_description_length",
        ),
        ("user_id", uuid4(), "fk_push_subscriptions_user_id_users"),
    ],
)
async def test_the_table_refuses_a_wrong_value(
    test_database_session: AsyncSession,
    column_name: str,
    value: object,
    constraint_name: str,
) -> None:
    user_id = await _save_user(test_database_session)
    row = build_push_subscription(user_id, build_browser_target("one"))
    setattr(row, column_name, value)

    with pytest.raises(IntegrityError, match=f'"{constraint_name}"'):
        await add_and_flush(test_database_session, row)


async def test_one_address_has_only_one_row(
    test_database_session: AsyncSession,
) -> None:
    for name in ("one", "two"):
        user_id = await _save_user(test_database_session)
        row = build_push_subscription(user_id, build_browser_target(name))
        await add_and_flush(test_database_session, row)

    with pytest.raises(IntegrityError, match='"uq_push_subscriptions_endpoint_url"'):
        await add_and_flush(
            test_database_session,
            build_push_subscription(user_id, build_browser_target("one")),
        )


async def test_a_deleted_user_row_takes_the_subscriptions_with_it(
    test_database_session: AsyncSession,
) -> None:
    kept_user_id = await _save_user(test_database_session)
    deleted_user_id = await _save_user(test_database_session)
    for user_id, name in ((kept_user_id, "one"), (deleted_user_id, "two")):
        await add_and_flush(
            test_database_session,
            build_push_subscription(user_id, build_browser_target(name)),
        )

    await test_database_session.execute(delete(User).where(User.id == deleted_user_id))

    owners = await test_database_session.scalars(select(PushSubscription.user_id))
    assert owners.all() == [kept_user_id]


async def test_the_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    assert await read_index_definitions(test_database_session, TABLE_NAME) == [
        "CREATE INDEX ix_push_subscriptions_user_id "
        "ON public.push_subscriptions USING btree (user_id)",
        "CREATE UNIQUE INDEX pk_push_subscriptions "
        "ON public.push_subscriptions USING btree (id)",
        "CREATE UNIQUE INDEX uq_push_subscriptions_endpoint_url "
        "ON public.push_subscriptions USING btree (endpoint_url)",
    ]


async def test_the_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    assert (
        await read_row_level_security(test_database_session, TABLE_NAME)
        == DENY_ALL_ROW_LEVEL_SECURITY
    )


async def test_the_check_names_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    database_check_names = await read_check_names(test_database_session, TABLE_NAME)

    assert len(database_check_names) == 4
    assert database_check_names == read_model_check_names(TABLE_NAME)


def test_upgrade_revokes_the_rights_when_default_rights_are_open(
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Without open default rights, this test would pass even if the migration
    # revoked nothing (MEMORY D-205).
    with open_default_rights_at_revision(
        emptied_database_url, PREVIOUS_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        command.upgrade(alembic_configuration, "head")

        rights_by_role = asyncio.run(
            read_table_rights(emptied_database_url, f"public.{TABLE_NAME}")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


async def _read_state(session: AsyncSession) -> tuple[bool, int]:
    """Tell if the table exists and how many users there are."""
    row = await session.execute(
        text(
            "SELECT to_regclass('public.push_subscriptions') IS NOT NULL, "
            "(SELECT count(*) FROM users)"
        )
    )
    has_table, user_count = row.one()
    return has_table, user_count


def test_down_removes_only_this_table_and_up_builds_it_again(
    emptied_database_url: SecretStr,
) -> None:
    async def save_rows(session: AsyncSession) -> None:
        user = build_user()
        await add_and_flush(session, user)
        await add_and_flush(
            session, build_push_subscription(user.id, build_browser_target("one"))
        )

    async def count_subscriptions(session: AsyncSession) -> int | None:
        return await session.scalar(select(func.count()).select_from(PushSubscription))

    asyncio.run(use_own_session(emptied_database_url, save_rows))
    configuration = build_alembic_configuration_for_test_database(emptied_database_url)

    try:
        command.downgrade(configuration, PREVIOUS_MIGRATION_REVISION_ID)
        state_below = asyncio.run(use_own_session(emptied_database_url, _read_state))
    finally:
        # The other tests need the newest version.
        command.upgrade(configuration, "head")

    assert state_below == (False, 1)
    assert asyncio.run(use_own_session(emptied_database_url, _read_state)) == (True, 1)
    count = asyncio.run(use_own_session(emptied_database_url, count_subscriptions))
    assert count == 0
