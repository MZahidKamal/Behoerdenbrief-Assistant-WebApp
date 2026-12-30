"""Integration tests: the developer command `allow_shared_identity` on the TestDB."""

import logging
from datetime import UTC, datetime, timedelta

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import (
    _allow_shared_identity_with_new_engine,
    allow_shared_identity_for_email,
)
from app.features.users.constants import AccountStatus
from app.features.users.models import SharedIdentityPermission
from tests.factories.users import build_user

pytestmark = [allure.feature("users"), allure.story("MEMORY D-375")]

EMAIL = "second.person@example.com"
NOW = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
SUCCESS_MESSAGE = (
    "The permission is saved. This email can register one time in the next 14 days, "
    "also when the name and the date of birth belong to another account.\n"
)


async def _read_permissions(
    session: AsyncSession,
) -> list[tuple[str, datetime, datetime | None]]:
    # A rollback first proves the commit.
    await session.rollback()
    rows = await session.execute(
        select(
            SharedIdentityPermission.email,
            SharedIdentityPermission.expires_at,
            SharedIdentityPermission.used_at,
        )
    )
    return [(row[0], row[1], row[2]) for row in rows]


async def test_the_command_saves_a_permission_for_14_days(
    test_database_session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="app"):
        exit_code = await allow_shared_identity_for_email(
            test_database_session, "  Second.Person@Example.com ", NOW
        )

    captured_output = capsys.readouterr()
    assert exit_code == 0
    assert (captured_output.out, captured_output.err) == (SUCCESS_MESSAGE, "")
    assert not [record for record in caplog.records if record.name.startswith("app")]
    assert await _read_permissions(test_database_session) == [
        (EMAIL, NOW + timedelta(days=14), None)
    ]


async def test_a_second_call_renews_the_permission(
    test_database_session: AsyncSession,
) -> None:
    later = NOW + timedelta(days=5)
    await allow_shared_identity_for_email(test_database_session, EMAIL, NOW)

    exit_code = await allow_shared_identity_for_email(
        test_database_session, EMAIL.upper(), later
    )

    assert exit_code == 0
    assert await _read_permissions(test_database_session) == [
        (EMAIL, later + timedelta(days=14), None)
    ]


@pytest.mark.parametrize(
    "account_status", [AccountStatus.ACTIVE, AccountStatus.DELETED]
)
async def test_the_command_refuses_an_email_with_an_account(
    test_database_session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
    account_status: AccountStatus,
) -> None:
    test_database_session.add(
        build_user(email=EMAIL, account_status=account_status.value)
    )
    await test_database_session.commit()

    exit_code = await allow_shared_identity_for_email(
        test_database_session, EMAIL.upper(), NOW
    )

    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert (captured_output.out, captured_output.err) == (
        "",
        "An account with this email exists already. Nothing was changed.\n",
    )
    assert await _read_permissions(test_database_session) == []


async def test_the_command_refuses_a_wrong_email_without_showing_it(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = await allow_shared_identity_for_email(
        test_database_session, "second.person-example.com", NOW
    )

    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert (captured_output.out, captured_output.err) == (
        "",
        "The email address is not valid. Nothing was changed.\n",
    )
    assert await _read_permissions(test_database_session) == []


async def test_the_runner_uses_the_given_database_and_the_real_time(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    before = datetime.now(UTC)

    exit_code = await _allow_shared_identity_with_new_engine(
        migrated_test_database_url, EMAIL
    )

    assert exit_code == 0
    ((email, expires_at, _),) = await _read_permissions(test_database_session)
    assert email == EMAIL
    assert before <= expires_at - timedelta(days=14) <= datetime.now(UTC)
