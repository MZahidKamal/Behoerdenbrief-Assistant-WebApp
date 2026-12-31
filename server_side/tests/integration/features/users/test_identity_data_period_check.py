"""Integration tests: only a deleted account has `identity_data_retained_until`.

They check the rule of the database and its migration (T-344). A forgotten value
on an account that is open again could delete the data of a living account.

The migration test is a normal `def` function, because our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, date, datetime

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import RowMapping, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.features.users.constants import AccountStatus
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush
from tests.support.worker_runtime import use_own_connection, use_own_session

pytestmark = [allure.feature("users")]

RULE_STORY = "DATA_MODEL §3.1"
MIGRATION_STORY = "RULES §9"

PREVIOUS_REVISION_ID = "a7c3e95d1b48"
REVISION_ID = "b3e8d15c7f42"

INVENTED_TIME = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
INVENTED_DAY = date(2027, 3, 5)
CHECK_ERROR = '"ck_users_identity_data_retained_until_only_when_deleted"'
STATUSES_WITH_PERIOD = {AccountStatus.DELETED, AccountStatus.PURGED}


@pytest.mark.parametrize("account_status", sorted(STATUSES_WITH_PERIOD))
async def test_deleted_or_purged_account_can_have_the_last_day(
    test_database_session: AsyncSession, account_status: AccountStatus
) -> None:
    allure.dynamic.story(RULE_STORY)

    user = build_user(
        account_status=account_status,
        deleted_at=INVENTED_TIME,
        identity_data_retained_until=INVENTED_DAY,
    )
    await add_and_flush(test_database_session, user)

    await test_database_session.refresh(user)
    assert user.identity_data_retained_until == INVENTED_DAY


@pytest.mark.parametrize(
    "account_status", sorted(set(AccountStatus) - STATUSES_WITH_PERIOD)
)
async def test_open_account_never_has_the_last_day(
    test_database_session: AsyncSession, account_status: AccountStatus
) -> None:
    allure.dynamic.story(RULE_STORY)

    # Act and assert: a reactivation must empty the column (T-090).
    with pytest.raises(IntegrityError, match=CHECK_ERROR):
        await add_and_flush(
            test_database_session,
            build_user(
                account_status=account_status,
                identity_data_retained_until=INVENTED_DAY,
            ),
        )


def _read_users(database_url: SecretStr) -> list[RowMapping]:
    async def read(connection: AsyncConnection) -> list[RowMapping]:
        result = await connection.execute(text("SELECT * FROM users ORDER BY id"))
        return list(result.mappings())

    return asyncio.run(use_own_connection(database_url, read))


def _set_last_day_of_open_accounts(database_url: SecretStr) -> None:
    async def change(session: AsyncSession) -> None:
        await session.execute(
            text(
                "UPDATE users SET identity_data_retained_until = :last_day "
                "WHERE account_status = 'active'"
            ),
            {"last_day": INVENTED_DAY},
        )

    asyncio.run(use_own_session(database_url, change))


def test_migration_changes_no_user_and_its_downgrade_removes_the_rule(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange: one account of each status, as before the migration.
    async def save(session: AsyncSession) -> None:
        for account_status in AccountStatus:
            is_deleted = account_status in STATUSES_WITH_PERIOD
            user = build_user(
                account_status=account_status,
                deleted_at=INVENTED_TIME if is_deleted else None,
            )
            await add_and_flush(session, user)

    asyncio.run(use_own_session(emptied_database_url, save))
    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    old_rows = _read_users(emptied_database_url)

    # Act and assert: every value stays the same, also `updated_at`.
    command.upgrade(alembic_configuration_at_head, REVISION_ID)
    assert len(old_rows) == len(AccountStatus)
    assert _read_users(emptied_database_url) == old_rows
    with pytest.raises(IntegrityError, match=CHECK_ERROR):
        _set_last_day_of_open_accounts(emptied_database_url)

    # Act and assert: without the rule the same change works.
    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    assert _read_users(emptied_database_url) == old_rows
    _set_last_day_of_open_accounts(emptied_database_url)
    days = [
        row["identity_data_retained_until"] for row in _read_users(emptied_database_url)
    ]
    assert days.count(INVENTED_DAY) == 1
