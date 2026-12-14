"""Integration tests: the developer command `promote_user_to_admin` on the TestDB."""

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

import app.features.users.repository
from app.command_line import (
    _promote_user_to_admin_with_new_engine,
    promote_user_to_admin_by_email,
)
from app.features.users.constants import AccountStatus, UserRole
from tests.factories.users import build_user

pytestmark = [allure.feature("users")]

ADMIN_ROLE_STORY = "ARCHITECTURE §7.7"
ACTIVE_USER_EMAIL = "active.user@example.test"
INACTIVE_USER_EMAIL = "inactive.user@example.test"
UNKNOWN_EMAIL = "nobody@example.test"


async def test_promote_user_to_admin_by_email_sets_admin_when_account_is_active(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an active account with the default role `user`.
    user = build_user(
        email=ACTIVE_USER_EMAIL, account_status=AccountStatus.ACTIVE.value
    )
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    exit_code = await promote_user_to_admin_by_email(
        test_database_session, ACTIVE_USER_EMAIL
    )

    # Assert: the role is stored; a rollback first proves the commit.
    await test_database_session.rollback()
    await test_database_session.refresh(user)
    captured_output = capsys.readouterr()
    assert exit_code == 0
    assert user.role == UserRole.ADMIN
    assert captured_output.out == (
        "The account is now an admin. "
        "It must set up 2FA before it can open the admin panel.\n"
    )
    assert ACTIVE_USER_EMAIL not in captured_output.out + captured_output.err


async def test_promote_user_to_admin_by_email_finds_user_when_email_has_capitals(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: the stored email is lowercase, the typed one is not.
    user = build_user(
        email=ACTIVE_USER_EMAIL, account_status=AccountStatus.ACTIVE.value
    )
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    exit_code = await promote_user_to_admin_by_email(
        test_database_session, ACTIVE_USER_EMAIL.upper()
    )

    # Assert
    await test_database_session.rollback()
    await test_database_session.refresh(user)
    assert exit_code == 0
    assert user.role == UserRole.ADMIN


async def test_promote_user_to_admin_by_email_returns_1_when_email_is_unknown(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: the tables are empty, so no account has this email.

    # Act
    exit_code = await promote_user_to_admin_by_email(
        test_database_session, UNKNOWN_EMAIL
    )

    # Assert: a short message without the email.
    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert captured_output.err == "No account with this email.\n"
    assert UNKNOWN_EMAIL not in captured_output.out + captured_output.err


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.REGISTERED, AccountStatus.VERIFIED, AccountStatus.DELETED],
)
async def test_promote_user_to_admin_by_email_returns_1_when_status_is_not_active(
    test_database_session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an account that is not active.
    user = build_user(email=INACTIVE_USER_EMAIL, account_status=account_status.value)
    test_database_session.add(user)
    await test_database_session.commit()

    # Act
    exit_code = await promote_user_to_admin_by_email(
        test_database_session, INACTIVE_USER_EMAIL
    )

    # Assert: the status is named, the email is not; the role stays `user`.
    await test_database_session.rollback()
    await test_database_session.refresh(user)
    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert captured_output.err == (
        "Only an active account can become an admin. "
        f"This account is {account_status}.\n"
    )
    assert INACTIVE_USER_EMAIL not in captured_output.out + captured_output.err
    assert user.role == UserRole.USER


async def test_promote_user_to_admin_by_email_returns_0_when_user_is_admin(
    test_database_session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an active admin, and a role update that must not run.
    user = build_user(
        email=ACTIVE_USER_EMAIL,
        account_status=AccountStatus.ACTIVE.value,
        role=UserRole.ADMIN.value,
    )
    test_database_session.add(user)
    await test_database_session.commit()

    async def fail_when_called(*arguments: object) -> bool:
        pytest.fail("The role update must not run for an admin.")

    monkeypatch.setattr(
        app.features.users.repository, "update_role_of_active_user", fail_when_called
    )

    # Act
    exit_code = await promote_user_to_admin_by_email(
        test_database_session, ACTIVE_USER_EMAIL
    )

    # Assert
    captured_output = capsys.readouterr()
    assert exit_code == 0
    assert captured_output.out == "The account is already an admin.\n"
    assert ACTIVE_USER_EMAIL not in captured_output.out + captured_output.err


async def test_promote_user_to_admin_by_email_returns_1_when_role_update_fails(
    test_database_session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an active account, and a role update that finds no row, as
    # when the account changes while the command runs.
    user = build_user(
        email=ACTIVE_USER_EMAIL, account_status=AccountStatus.ACTIVE.value
    )
    test_database_session.add(user)
    await test_database_session.commit()

    async def report_no_changed_row(*arguments: object) -> bool:
        return False

    monkeypatch.setattr(
        app.features.users.repository,
        "update_role_of_active_user",
        report_no_changed_row,
    )

    # Act
    exit_code = await promote_user_to_admin_by_email(
        test_database_session, ACTIVE_USER_EMAIL
    )

    # Assert: nothing is stored.
    await test_database_session.rollback()
    await test_database_session.refresh(user)
    captured_output = capsys.readouterr()
    assert exit_code == 1
    assert captured_output.err == (
        "The account changed while the command ran. Run it again.\n"
    )
    assert ACTIVE_USER_EMAIL not in captured_output.out + captured_output.err
    assert user.role == UserRole.USER


async def test_promote_user_with_new_engine_promotes_account_on_given_database(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(ADMIN_ROLE_STORY)

    # Arrange: an active account, committed, so a new engine can see it.
    user = build_user(
        email=ACTIVE_USER_EMAIL, account_status=AccountStatus.ACTIVE.value
    )
    test_database_session.add(user)
    await test_database_session.commit()

    # Act: the runner opens its own engine and session.
    exit_code = await _promote_user_to_admin_with_new_engine(
        migrated_test_database_url, ACTIVE_USER_EMAIL
    )

    # Assert
    await test_database_session.rollback()
    await test_database_session.refresh(user)
    assert exit_code == 0
    assert user.role == UserRole.ADMIN
