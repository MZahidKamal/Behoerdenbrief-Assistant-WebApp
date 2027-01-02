"""Integration tests: the columns of the end of payments and their migration (T-338)."""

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

from app.features.users.constants import AccountStatus
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush
from tests.support.worker_runtime import use_own_connection, use_own_session

pytestmark = [allure.feature("users")]

RULE_STORY = "DATA_MODEL §3.1"
MIGRATION_STORY = "RULES §9"

PREVIOUS_REVISION_ID = "c4b7e2f91a58"
REVISION_ID = "e7a2c9d4b615"
INVENTED_TIME = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
ENDED_ERROR = '"ck_users_payments_ended_only_when_deleted"'
NEXT_LOOK_ERROR = '"ck_users_payment_end_next_attempt_only_while_open"'

type Rows = list[dict[str, object]]


@pytest.mark.parametrize(
    "column_name", ["payments_ended_at", "payment_end_next_attempt_at"]
)
async def test_deleted_account_can_have_one_of_the_times(
    column_name: str, test_database_session: AsyncSession
) -> None:
    allure.dynamic.story(RULE_STORY)
    user = build_user(
        account_status=AccountStatus.DELETED, **{column_name: INVENTED_TIME}
    )

    await add_and_flush(test_database_session, user)

    await test_database_session.refresh(user)
    assert getattr(user, column_name) == INVENTED_TIME


@pytest.mark.parametrize(
    ("column_name", "error"),
    [
        ("payments_ended_at", ENDED_ERROR),
        ("payment_end_next_attempt_at", NEXT_LOOK_ERROR),
    ],
)
@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.REGISTERED, AccountStatus.VERIFIED, AccountStatus.ACTIVE],
)
async def test_open_account_has_none_of_the_times(
    account_status: AccountStatus,
    column_name: str,
    error: str,
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RULE_STORY)

    # A reactivation must empty both columns (T-090).
    with pytest.raises(IntegrityError, match=error):
        await add_and_flush(
            test_database_session,
            build_user(account_status=account_status, **{column_name: INVENTED_TIME}),
        )


async def test_closed_account_has_no_next_look(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RULE_STORY)

    with pytest.raises(IntegrityError, match=NEXT_LOOK_ERROR):
        await add_and_flush(
            test_database_session,
            build_user(
                account_status=AccountStatus.DELETED,
                payments_ended_at=INVENTED_TIME,
                payment_end_next_attempt_at=INVENTED_TIME,
            ),
        )


def _read_users(database_url: SecretStr) -> Rows:
    async def read(connection: AsyncConnection) -> Rows:
        users = await connection.execute(text("SELECT * FROM users"))
        return [dict(row) for row in users.mappings()]

    return asyncio.run(use_own_connection(database_url, read))


def test_migration_adds_two_empty_columns_to_a_deleted_account(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    async def save(session: AsyncSession) -> None:
        await add_and_flush(
            session,
            build_user(
                account_status=AccountStatus.DELETED,
                deleted_at=INVENTED_TIME,
                stripe_customer_id="cus_invented1",
            ),
        )

    asyncio.run(use_own_session(emptied_database_url, save))
    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    [old_user] = _read_users(emptied_database_url)
    assert "payments_ended_at" not in old_user

    command.upgrade(alembic_configuration_at_head, REVISION_ID)

    # Empty, so the job also handles an account from before. Nothing else changes.
    assert _read_users(emptied_database_url) == [
        old_user | {"payments_ended_at": None, "payment_end_next_attempt_at": None}
    ]

    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    assert _read_users(emptied_database_url) == [old_user]
