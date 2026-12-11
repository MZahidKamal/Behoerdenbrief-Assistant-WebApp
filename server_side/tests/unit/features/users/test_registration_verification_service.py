"""Unit tests: the code check of the registration (T-086).

The service gets the fake repository and the fake authentication adapter, so
these tests need no database and no Supabase. The fake repository has no
transaction: the API tests prove the rollback after a refused code. Every
email, password and code is invented.
"""

import logging
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.service import verify_registration
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.fake_users_repository import FakeUsersRepository

pytestmark = [allure.feature("users")]

VERIFICATION_STORY = "API_DESIGN §4.2"
LOGGING_STORY = "RULES §8"

VERIFICATION_EMAIL = "rahim@example.com"
LOGIN_PASSWORD = SecretStr("an-invented-long-passphrase-2026")
# Never a code of the fake, which counts up from 000001.
WRONG_CODE = "482913"
SERVICE_LOGGER_NAME = "app.features.users.service"


async def _create_login(authentication_adapter: FakeAuthenticationAdapter) -> UUID:
    # An unconfirmed login with one valid code, as after the registration.
    return await authentication_adapter.create_unconfirmed_user(
        VERIFICATION_EMAIL, LOGIN_PASSWORD
    )


def _build_account(user_id: UUID, account_status: AccountStatus) -> User:
    # Transient: never added to a database session.
    return User(id=user_id, email=VERIFICATION_EMAIL, account_status=account_status)


def _read_valid_code(authentication_adapter: FakeAuthenticationAdapter) -> str:
    return authentication_adapter.sent_signup_codes[VERIFICATION_EMAIL]


async def _verify(
    users_repository: FakeUsersRepository,
    authentication_adapter: FakeAuthenticationAdapter,
    code: str,
) -> None:
    # The session is never used: the fakes need no database.
    await verify_registration(
        AsyncSession(),
        VERIFICATION_EMAIL,
        code,
        users_repository=users_repository,
        authentication_adapter=authentication_adapter,
    )


async def test_verify_registration_sets_status_verified_when_code_is_right() -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    account = _build_account(user_id, AccountStatus.REGISTERED)
    users_repository = FakeUsersRepository([account])
    valid_code = _read_valid_code(authentication_adapter)

    # Act
    await _verify(users_repository, authentication_adapter, valid_code)

    # Assert: the status, the one write and the confirmed login.
    assert account.account_status == "verified"
    assert users_repository.recorded_operations == ["update_account_status"]
    assert authentication_adapter.users[user_id].is_email_confirmed is True


@pytest.mark.parametrize("code_is_expired", [False, True], ids=["wrong", "expired"])
async def test_verify_registration_raises_invalid_code_when_adapter_refuses_code(
    code_is_expired: bool,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    account = _build_account(user_id, AccountStatus.REGISTERED)
    users_repository = FakeUsersRepository([account])
    code = WRONG_CODE
    if code_is_expired:
        code = _read_valid_code(authentication_adapter)
        authentication_adapter.expire_signup_code(VERIFICATION_EMAIL)

    # Act
    with pytest.raises(AppException) as error_information:
        await _verify(users_repository, authentication_adapter, code)

    # Assert: the update was tried first; the request's rollback undoes it.
    assert (error_information.value.status, error_information.value.code) == (
        400,
        "invalid_verification_code",
    )
    assert users_repository.recorded_operations == ["update_account_status"]


async def test_verify_registration_raises_invalid_code_when_no_account_has_email() -> (
    None
):
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: a login without a row (MEMORY K-55).
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    users_repository = FakeUsersRepository([])
    valid_code = _read_valid_code(authentication_adapter)

    # Act
    with pytest.raises(AppException) as error_information:
        await _verify(users_repository, authentication_adapter, valid_code)

    # Assert: no write, and Supabase Auth was never asked.
    assert (error_information.value.status, error_information.value.code) == (
        400,
        "invalid_verification_code",
    )
    assert users_repository.recorded_operations == []
    assert authentication_adapter.users[user_id].is_email_confirmed is False


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.VERIFIED, AccountStatus.ACTIVE, AccountStatus.DELETED],
)
async def test_verify_registration_raises_invalid_code_when_status_is_not_registered(
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: the code is valid, so only the status can refuse it.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    account = _build_account(user_id, account_status)
    users_repository = FakeUsersRepository([account])
    valid_code = _read_valid_code(authentication_adapter)

    # Act
    with pytest.raises(AppException) as error_information:
        await _verify(users_repository, authentication_adapter, valid_code)

    # Assert: the status is kept, and Supabase Auth was never asked.
    assert (error_information.value.status, error_information.value.code) == (
        400,
        "invalid_verification_code",
    )
    assert account.account_status == account_status
    assert authentication_adapter.users[user_id].is_email_confirmed is False


async def test_verify_registration_raises_unavailable_when_authentication_is_down() -> (
    None
):
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    users_repository = FakeUsersRepository(
        [_build_account(user_id, AccountStatus.REGISTERED)]
    )
    valid_code = _read_valid_code(authentication_adapter)
    authentication_adapter.is_unavailable = True

    # Act
    with pytest.raises(AppException) as error_information:
        await _verify(users_repository, authentication_adapter, valid_code)

    # Assert
    assert (error_information.value.status, error_information.value.code) == (
        503,
        "service_unavailable",
    )


@pytest.mark.parametrize(
    ("account_status", "use_valid_code", "expected_reason"),
    [
        pytest.param(None, True, "no_account", id="no_account"),
        pytest.param(
            AccountStatus.ACTIVE,
            True,
            "account_not_awaiting_verification",
            id="status_not_registered",
        ),
        pytest.param(
            AccountStatus.REGISTERED,
            False,
            "verification_code_invalid",
            id="code_invalid",
        ),
    ],
)
async def test_verify_registration_logs_reason_without_email_when_refused(
    account_status: AccountStatus | None,
    use_valid_code: bool,
    expected_reason: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    accounts = (
        [] if account_status is None else [_build_account(user_id, account_status)]
    )
    code = _read_valid_code(authentication_adapter) if use_valid_code else WRONG_CODE

    # Act
    with caplog.at_level(logging.INFO), pytest.raises(AppException):
        await _verify(FakeUsersRepository(accounts), authentication_adapter, code)

    # Assert: one INFO line with the reason only (RULES §8).
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert vars(service_records[0]).get("refusal_reason") == expected_reason
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)
    assert not any(WRONG_CODE in record_text for record_text in record_texts)
