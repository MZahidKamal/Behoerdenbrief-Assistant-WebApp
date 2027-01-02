"""Integration tests: the columns of the payment state and their migration (T-308)."""

import asyncio
from datetime import UTC, datetime

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush, add_subscription_of_user
from tests.support.worker_runtime import use_own_connection, use_own_session

pytestmark = [allure.feature("billing")]

RULE_STORY = "DATA_MODEL §3.1"
MIGRATION_STORY = "RULES §9"

PREVIOUS_REVISION_ID = "d5e8a1c72f36"
REVISION_ID = "c4b7e2f91a58"
INVENTED_TIME = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
CHECK_ERROR = '"ck_users_payment_state_saved_at_only_with_customer"'

type Rows = list[dict[str, object]]


async def test_user_with_a_customer_number_can_have_a_save_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RULE_STORY)
    user = build_user(
        stripe_customer_id="cus_invented1", payment_state_saved_at=INVENTED_TIME
    )

    await add_and_flush(test_database_session, user)

    await test_database_session.refresh(user)
    assert user.payment_state_saved_at == INVENTED_TIME


async def test_user_without_a_customer_number_has_no_save_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RULE_STORY)

    with pytest.raises(IntegrityError, match=CHECK_ERROR):
        await add_and_flush(
            test_database_session, build_user(payment_state_saved_at=INVENTED_TIME)
        )


def _read_rows(database_url: SecretStr) -> tuple[Rows, Rows]:
    async def read(connection: AsyncConnection) -> tuple[Rows, Rows]:
        users = await connection.execute(text("SELECT * FROM users"))
        subscriptions = await connection.execute(text("SELECT * FROM subscriptions"))
        return (
            [dict(row) for row in users.mappings()],
            [dict(row) for row in subscriptions.mappings()],
        )

    return asyncio.run(use_own_connection(database_url, read))


def test_migration_adds_two_empty_columns_and_takes_them_away(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange: a user whose payment failed before the migration.
    async def save(session: AsyncSession) -> None:
        user = build_user(stripe_customer_id="cus_invented1")
        await add_and_flush(session, user)
        await add_subscription_of_user(session, user.id, "past_due")

    asyncio.run(use_own_session(emptied_database_url, save))
    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    [old_user], [old_subscription] = _read_rows(emptied_database_url)
    assert "payment_state_saved_at" not in old_user
    assert "past_due_since" not in old_subscription

    # Act
    command.upgrade(alembic_configuration_at_head, REVISION_ID)

    # Assert: nothing else changes, also not `updated_at`.
    [user], [subscription] = _read_rows(emptied_database_url)
    assert user == old_user | {"payment_state_saved_at": None}
    assert subscription == old_subscription | {"past_due_since": None}

    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    assert _read_rows(emptied_database_url) == ([old_user], [old_subscription])
