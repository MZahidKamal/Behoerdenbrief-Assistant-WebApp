"""Unit tests: creating the account at registration (T-396).

The service gets the fake repository and the fake authentication adapter
(RULES §4.1, ARCHITECTURE §8), so these tests need no database and no
Supabase. Every name, date, email and password is invented.
"""

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from uuid import uuid4

import allure
import pytest
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys, build_identity_hash
from app.core.exceptions import AppException
from app.features.users.constants import AccountStatus
from app.features.users.exceptions import (
    PasswordRejectedError,
    RegistrationServiceUnavailableError,
)
from app.features.users.identity_normalisation import (
    normalise_date_of_birth,
    normalise_name,
)
from app.features.users.models import User
from app.features.users.repository import UserIdentity
from app.features.users.service import register_user
from app.integrations.authentication.fake import (
    FakeAuthenticationAdapter,
    FakeAuthenticationUser,
)
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from tests.support.fake_users_repository import FakeUsersRepository
from tests.support.fixed_clock import FixedClock

pytestmark = [allure.feature("users")]

ACCOUNT_CREATION_STORY = "ARCHITECTURE §7.8"
PURGE_STORY = "DATA_MODEL §5"
ERROR_CODES_STORY = "API_DESIGN §4.2"
LOGGING_STORY = "RULES §8"

# 32 bytes, like the real keys; only for these tests. The fake repository
# never encrypts, so the encryption keys only fill the parameter.
IDENTITY_HASH_KEY = SecretBytes(bytes([9]) * 32)
ENCRYPTION_KEYS = EncryptionKeys(
    keys_by_version={1: bytes(range(32))}, current_version=1
)
# With microseconds, so a change of any part of the time is seen.
NOW = datetime(2026, 12, 11, 9, 30, 15, 123456, tzinfo=UTC)

# The person who registers in every test.
REGISTRATION_EMAIL = "rahim@example.com"
REGISTRATION_PASSWORD = SecretStr("an-invented-long-passphrase-2026")
REGISTRATION_IDENTITY = UserIdentity(
    first_name="Rahim", last_name="Uddin", date_of_birth=date(1990, 5, 14)
)
REGISTRATION_IDENTITY_HASH = build_identity_hash(
    normalise_name(REGISTRATION_IDENTITY.first_name),
    normalise_name(REGISTRATION_IDENTITY.last_name),
    normalise_date_of_birth(REGISTRATION_IDENTITY.date_of_birth),
    IDENTITY_HASH_KEY.get_secret_value(),
)
SERVICE_LOGGER_NAME = "app.features.users.service"


def _build_purged_user() -> User:
    # The purged account of the same person: no email, the hash is kept
    # (DATA_MODEL §5). Transient: never added to a database session.
    return User(
        id=uuid4(),
        email=None,
        identity_hash=REGISTRATION_IDENTITY_HASH,
        account_status=AccountStatus.PURGED,
    )


def _add_existing_login(authentication_adapter: FakeAuthenticationAdapter) -> None:
    # Supabase Auth already has a login with this email (D-183).
    authentication_adapter.users[uuid4()] = FakeAuthenticationUser(
        email=REGISTRATION_EMAIL,
        password=SecretStr("an-earlier-invented-passphrase-2026"),
        is_email_confirmed=True,
        is_enabled=True,
    )


def _reject_password(authentication_adapter: FakeAuthenticationAdapter) -> None:
    authentication_adapter.rejected_passwords.add(
        REGISTRATION_PASSWORD.get_secret_value()
    )


def _make_unavailable(authentication_adapter: FakeAuthenticationAdapter) -> None:
    authentication_adapter.is_unavailable = True


def _build_leaking_checker() -> FakeLeakedPasswordChecker:
    # The password of every test is on the leaked list.
    return FakeLeakedPasswordChecker({REGISTRATION_PASSWORD.get_secret_value()})


async def _register(
    users_repository: FakeUsersRepository,
    authentication_adapter: FakeAuthenticationAdapter,
    email: str = REGISTRATION_EMAIL,
    leaked_password_checker: FakeLeakedPasswordChecker | None = None,
) -> None:
    # The session is never used: the fakes need no database. Without a
    # checker, a new empty fake allows every password.
    if leaked_password_checker is None:
        leaked_password_checker = FakeLeakedPasswordChecker()
    await register_user(
        AsyncSession(),
        email,
        REGISTRATION_PASSWORD,
        REGISTRATION_IDENTITY,
        users_repository=users_repository,
        authentication_adapter=authentication_adapter,
        leaked_password_checker=leaked_password_checker,
        identity_hash_key=IDENTITY_HASH_KEY,
        encryption_keys=ENCRYPTION_KEYS,
        clock=FixedClock(NOW),
    )


async def test_register_user_stores_supabase_user_id_when_account_is_new() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange
    users_repository = FakeUsersRepository([])
    authentication_adapter = FakeAuthenticationAdapter()

    # Act
    await _register(users_repository, authentication_adapter)

    # Assert: the row gets the id of the new Supabase user (MEMORY D-185).
    created_ids = [new_user.id for new_user in users_repository.created_users]
    assert created_ids == list(authentication_adapter.users)


async def test_register_user_stores_registered_status_when_account_is_new() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange
    users_repository = FakeUsersRepository([])

    # Act
    await _register(users_repository, FakeAuthenticationAdapter())

    # Assert: written out as text, as in DATA_MODEL §3.1.
    assert users_repository.created_users[0].account_status == "registered"


async def test_register_user_sends_lowercase_email_when_email_has_capitals() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()

    # Act
    await _register(
        FakeUsersRepository([]), authentication_adapter, email="Rahim@Example.com"
    )

    # Assert: Supabase Auth gets the same form as our table (MEMORY D-174).
    login_emails = [user.email for user in authentication_adapter.users.values()]
    assert login_emails == [REGISTRATION_EMAIL]


async def test_register_user_stores_decided_hash_and_email_when_allowed() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange
    users_repository = FakeUsersRepository([])

    # Act
    await _register(
        users_repository, FakeAuthenticationAdapter(), email="Rahim@Example.com"
    )

    # Assert
    created_user = users_repository.created_users[0]
    assert (created_user.email, created_user.identity_hash) == (
        REGISTRATION_EMAIL,
        REGISTRATION_IDENTITY_HASH,
    )


async def test_register_user_sets_consent_times_to_now_when_account_is_new() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange
    users_repository = FakeUsersRepository([])

    # Act
    await _register(users_repository, FakeAuthenticationAdapter())

    # Assert
    created_user = users_repository.created_users[0]
    assert (
        created_user.disclaimer_accepted_at,
        created_user.privacy_terms_accepted_at,
    ) == (NOW, NOW)


async def test_register_user_clears_no_hash_when_no_account_was_purged() -> None:
    allure.dynamic.story(PURGE_STORY)

    # Arrange
    users_repository = FakeUsersRepository([])

    # Act
    await _register(users_repository, FakeAuthenticationAdapter())

    # Assert: only the insert, no clear.
    assert users_repository.recorded_operations == ["create_user"]


async def test_register_user_clears_old_hash_first_when_account_was_purged() -> None:
    allure.dynamic.story(PURGE_STORY)

    # Arrange
    purged_user = _build_purged_user()
    users_repository = FakeUsersRepository([purged_user])

    # Act
    await _register(users_repository, FakeAuthenticationAdapter())

    # Assert: the old row gives up the hash before the insert (DATA_MODEL §5).
    assert users_repository.recorded_operations == [
        "clear_identity_hash_of_purged_user",
        "create_user",
    ]
    assert purged_user.identity_hash is None


async def test_register_user_stores_previous_user_id_when_account_was_purged() -> None:
    allure.dynamic.story(PURGE_STORY)

    # Arrange
    purged_user = _build_purged_user()
    users_repository = FakeUsersRepository([purged_user])

    # Act
    await _register(users_repository, FakeAuthenticationAdapter())

    # Assert: the link means "no trial" later (DATA_MODEL §5).
    assert users_repository.created_users[0].previous_user_id == purged_user.id


async def test_register_user_raises_409_when_supabase_has_the_email() -> None:
    allure.dynamic.story(ERROR_CODES_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    _add_existing_login(authentication_adapter)

    # Act
    with pytest.raises(AppException) as error_information:
        await _register(FakeUsersRepository([]), authentication_adapter)

    # Assert: the same general answer as the duplicate check (PRD A-07).
    assert (error_information.value.status, error_information.value.code) == (
        409,
        "possible_existing_account",
    )


async def test_register_user_logs_refusal_reason_when_supabase_has_the_email(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    _add_existing_login(authentication_adapter)

    # Act
    with caplog.at_level(logging.INFO), pytest.raises(AppException):
        await _register(FakeUsersRepository([]), authentication_adapter)

    # Assert: one INFO line with the reason only (RULES §8, SECURITY §15).
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    refusal_reason = service_records[0].__dict__["refusal_reason"]
    assert refusal_reason == "email_is_registered_in_authentication"
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)


async def test_register_user_raises_422_when_supabase_rejects_password() -> None:
    allure.dynamic.story(ERROR_CODES_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    _reject_password(authentication_adapter)

    # Act
    with pytest.raises(AppException) as error_information:
        await _register(FakeUsersRepository([]), authentication_adapter)

    # Assert
    assert (error_information.value.status, error_information.value.code) == (
        422,
        "password_rejected",
    )


async def test_register_user_raises_503_when_supabase_is_unavailable() -> None:
    allure.dynamic.story(ERROR_CODES_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    _make_unavailable(authentication_adapter)

    # Act
    with pytest.raises(AppException) as error_information:
        await _register(FakeUsersRepository([]), authentication_adapter)

    # Assert
    assert (error_information.value.status, error_information.value.code) == (
        503,
        "service_unavailable",
    )


@pytest.mark.parametrize(
    "prepare_refusal",
    [_add_existing_login, _reject_password, _make_unavailable],
    ids=["email_already_registered", "password_rejected", "service_unavailable"],
)
async def test_register_user_writes_no_row_when_supabase_refuses_the_user(
    prepare_refusal: Callable[[FakeAuthenticationAdapter], None],
) -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange: a purged account, so a clear would be seen too.
    purged_user = _build_purged_user()
    users_repository = FakeUsersRepository([purged_user])
    authentication_adapter = FakeAuthenticationAdapter()
    prepare_refusal(authentication_adapter)

    # Act
    with pytest.raises(AppException):
        await _register(users_repository, authentication_adapter)

    # Assert: without a login, nothing is written (ARCHITECTURE §7.8).
    assert users_repository.recorded_operations == []
    assert purged_user.identity_hash == REGISTRATION_IDENTITY_HASH


async def test_register_user_calls_no_supabase_when_decision_refuses() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange: an active account of the same person.
    active_user = User(
        id=uuid4(),
        email="other@example.com",
        identity_hash=REGISTRATION_IDENTITY_HASH,
        account_status=AccountStatus.ACTIVE,
    )
    authentication_adapter = FakeAuthenticationAdapter()

    # Act
    with pytest.raises(AppException):
        await _register(FakeUsersRepository([active_user]), authentication_adapter)

    # Assert: no login was created in Supabase Auth.
    assert authentication_adapter.users == {}


async def test_register_user_sends_the_password_when_account_is_new() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()

    # Act
    await _register(FakeUsersRepository([]), authentication_adapter)

    # Assert
    login_passwords = [
        user.password.get_secret_value()
        for user in authentication_adapter.users.values()
    ]
    assert login_passwords == [REGISTRATION_PASSWORD.get_secret_value()]


async def test_register_user_raises_password_rejected_when_password_is_leaked() -> None:
    allure.dynamic.story(ERROR_CODES_STORY)

    # Arrange
    users_repository = FakeUsersRepository([])
    authentication_adapter = FakeAuthenticationAdapter()

    # Act
    with pytest.raises(AppException) as error_information:
        await _register(
            users_repository,
            authentication_adapter,
            leaked_password_checker=_build_leaking_checker(),
        )

    # Assert: 422 before any login exists, so nothing is left in Supabase
    # Auth or in our table (SECURITY §4.1, MEMORY D-189).
    assert (error_information.value.status, error_information.value.code) == (
        422,
        "password_rejected",
    )
    assert authentication_adapter.users == {}
    assert users_repository.recorded_operations == []


async def test_register_user_skips_leak_check_when_registration_is_refused() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange: an active account of the same person.
    active_user = User(
        id=uuid4(),
        email="other@example.com",
        identity_hash=REGISTRATION_IDENTITY_HASH,
        account_status=AccountStatus.ACTIVE,
    )
    leaked_password_checker = FakeLeakedPasswordChecker()

    # Act
    with pytest.raises(AppException):
        await _register(
            FakeUsersRepository([active_user]),
            FakeAuthenticationAdapter(),
            leaked_password_checker=leaked_password_checker,
        )

    # Assert: a refused registration costs no outside call (MEMORY D-189).
    assert leaked_password_checker.checked_password_count == 0


async def test_register_user_checks_password_once_when_decision_allows_it() -> None:
    allure.dynamic.story(ACCOUNT_CREATION_STORY)

    # Arrange
    users_repository = FakeUsersRepository([])
    leaked_password_checker = FakeLeakedPasswordChecker()

    # Act
    await _register(
        users_repository,
        FakeAuthenticationAdapter(),
        leaked_password_checker=leaked_password_checker,
    )

    # Assert: one check, and the account is created.
    assert leaked_password_checker.checked_password_count == 1
    assert users_repository.recorded_operations == ["create_user"]


async def test_register_user_logs_leak_refusal_without_password_when_leaked(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Act
    with caplog.at_level(logging.INFO), pytest.raises(AppException):
        await _register(
            FakeUsersRepository([]),
            FakeAuthenticationAdapter(),
            leaked_password_checker=_build_leaking_checker(),
        )

    # Assert: one INFO line with the reason only (RULES §8, SECURITY §15).
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert vars(service_records[0]).get("refusal_reason") == "password_is_leaked"
    password_text = REGISTRATION_PASSWORD.get_secret_value()
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any(password_text in record_text for record_text in record_texts)


def test_password_rejected_error_has_422_and_code_when_raised() -> None:
    allure.dynamic.story(ERROR_CODES_STORY)

    # Act
    error = PasswordRejectedError()

    # Assert: the values of API_DESIGN §4.2, written out as text.
    assert (error.status, error.code) == (422, "password_rejected")


def test_service_unavailable_error_has_503_and_code_when_raised() -> None:
    allure.dynamic.story(ERROR_CODES_STORY)

    # Act
    error = RegistrationServiceUnavailableError()

    # Assert: the values of API_DESIGN §3.3, written out as text.
    assert (error.status, error.code) == (503, "service_unavailable")
