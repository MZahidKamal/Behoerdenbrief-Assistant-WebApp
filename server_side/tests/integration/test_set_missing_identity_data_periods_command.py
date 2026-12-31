"""Integration tests: the developer command `set_missing_identity_data_periods`.

It gives accounts that were deleted before T-344 the last day of their identity
data. The tests run on the TestDB.
"""

import asyncio
from datetime import UTC, date, datetime
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import (
    _set_missing_identity_data_periods_with_new_engine,
    set_missing_identity_data_periods_in_database,
)
from app.core.database import create_database_engine, create_session_factory
from app.core.identity_data_retention import IdentityDataRetention
from app.features.billing.constants import InvoiceStatus, SubscriptionStatus
from app.features.users import repository as users_repository
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from tests.factories.billing import build_invoice
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush, add_subscription_of_user
from tests.support.knowledge_requests import wait_until_a_statement_waits

pytestmark = [allure.feature("users"), allure.story("SECURITY §16.4")]

RETENTION = IdentityDataRetention(years_after_invoice=8, days_after_deletion=90)
# Already 2027-01-01 in Berlin.
DELETED_AT = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)
LAST_DAY_WITHOUT_INVOICE = date(2027, 4, 1)
EARLIER_DAY = date(2040, 1, 1)
# A missing lock must fail the test and never hang it.
MAXIMUM_WAIT_SECONDS = 20


async def _add_account(
    session: AsyncSession,
    account_status: AccountStatus = AccountStatus.DELETED,
    invoice_issued_at: datetime | None = None,
    **column_values: object,
) -> UUID:
    is_deleted = account_status in {AccountStatus.DELETED, AccountStatus.PURGED}
    fitting_values: dict[str, object] = {
        "account_status": account_status,
        "deleted_at": DELETED_AT if is_deleted else None,
    }
    user = build_user(**(fitting_values | column_values))
    await add_and_flush(session, user)
    if invoice_issued_at is not None:
        subscription = await add_subscription_of_user(
            session, user.id, SubscriptionStatus.ACTIVE
        )
        invoice = build_invoice(
            user.id, subscription.id, InvoiceStatus.PAID, issued_at=invoice_issued_at
        )
        await add_and_flush(session, invoice)
    return user.id


async def _read_users(session: AsyncSession) -> dict[UUID, dict[str, object]]:
    result = await session.execute(select(*User.__table__.columns))
    return {row["id"]: dict(row) for row in result.mappings()}


async def test_command_sets_the_last_day_only_where_it_is_missing(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange: two accounts fit. Every other one must stay as it is.
    session = test_database_session
    issued_at = datetime(2025, 6, 1, tzinfo=UTC)
    expected_days = {
        await _add_account(session): LAST_DAY_WITHOUT_INVOICE,
        await _add_account(session, invoice_issued_at=issued_at): date(2033, 12, 31),
    }
    await _add_account(session, identity_data_retained_until=EARLIER_DAY)
    for account_status in set(AccountStatus) - {AccountStatus.DELETED}:
        await _add_account(session, account_status, invoice_issued_at=issued_at)
    await session.commit()
    old_users = await _read_users(session)

    # Act: the rollbacks prove that the first run has committed.
    first_exit_code = await set_missing_identity_data_periods_in_database(
        session, RETENTION
    )
    await session.rollback()
    first_output = capsys.readouterr()
    users_after_first_run = await _read_users(session)
    second_exit_code = await set_missing_identity_data_periods_in_database(
        session, IdentityDataRetention(years_after_invoice=20, days_after_deletion=365)
    )
    await session.rollback()
    second_output = capsys.readouterr()

    # Assert: nothing but the day and the time of the change is new.
    for user_id, user in users_after_first_run.items():
        if user_id in expected_days:
            assert user["identity_data_retained_until"] == expected_days[user_id]
            old_users[user_id] |= {
                name: user[name]
                for name in ("identity_data_retained_until", "updated_at")
            }
    assert users_after_first_run == old_users
    assert await _read_users(session) == users_after_first_run
    assert (first_exit_code, second_exit_code) == (0, 0)
    assert first_output.out == "Deleted accounts with a new last day: 2.\n"
    assert second_output.out == "Deleted accounts with a new last day: 0.\n"
    assert first_output.err + second_output.err == ""


async def test_command_reports_an_account_without_a_day_of_deletion(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange: no rule of the database forbids such a row.
    session = test_database_session
    unclear_user_id = await _add_account(session, deleted_at=None)
    fitting_user_id = await _add_account(session)
    await session.commit()

    # Act
    exit_code = await set_missing_identity_data_periods_in_database(session, RETENTION)

    # Assert: it has no day to count from. The other account is still done.
    await session.rollback()
    users = await _read_users(session)
    assert users[unclear_user_id]["identity_data_retained_until"] is None
    assert (
        users[fitting_user_id]["identity_data_retained_until"]
        == LAST_DAY_WITHOUT_INVOICE
    )
    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert captured_output.out == "Deleted accounts with a new last day: 1.\n"
    assert captured_output.err == (
        "Deleted accounts without a day of deletion: 1. Check them by hand.\n"
    )


async def test_command_leaves_an_account_that_is_reactivated_meanwhile(
    test_database_session: AsyncSession,
    migrated_test_database_url: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange
    user_id = await _add_account(test_database_session)
    await test_database_session.commit()

    engine = create_database_engine(migrated_test_database_url)
    create_session = create_session_factory(engine)
    try:
        async with (
            asyncio.timeout(MAXIMUM_WAIT_SECONDS),
            create_session() as reactivating_session,
            create_session() as command_session,
        ):
            # Another transaction holds the account and opens it again.
            await users_repository.lock_account(
                reactivating_session, user_id, is_shared=False
            )
            await reactivating_session.execute(
                update(User)
                .where(User.id == user_id)
                .values(account_status=AccountStatus.ACTIVE, deleted_at=None)
            )

            # Act
            run = asyncio.create_task(
                set_missing_identity_data_periods_in_database(
                    command_session, RETENTION
                )
            )
            await wait_until_a_statement_waits(engine)
            await reactivating_session.commit()
            exit_code = await run
    finally:
        await engine.dispose()

    # Assert
    user = (await _read_users(test_database_session))[user_id]
    assert exit_code == 0
    assert user["account_status"] == "active"
    assert user["identity_data_retained_until"] is None
    assert capsys.readouterr().out == "Deleted accounts with a new last day: 0.\n"


async def test_command_with_new_engine_works_on_the_given_database(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    # Arrange
    session = test_database_session
    user_id = await _add_account(session)
    await session.commit()

    # Act
    exit_code = await _set_missing_identity_data_periods_with_new_engine(
        migrated_test_database_url, RETENTION
    )

    # Assert
    assert exit_code == 0
    users = await _read_users(session)
    assert users[user_id]["identity_data_retained_until"] == LAST_DAY_WITHOUT_INVOICE
