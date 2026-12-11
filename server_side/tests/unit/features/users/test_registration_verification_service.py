"""Unit tests: the code check of the registration (T-086).

The service gets the fake repository and the fake authentication adapter, so
these tests need no database and no Supabase. The fake repository has no
transaction: the API tests prove the rollback after a refused code. Every
email, password and code is invented.
"""

import hashlib
import hmac
import logging
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.rate_limit import (
    RateLimit,
    RateLimiter,
    RateLimitExceededError,
    RateLimitServiceUnavailableError,
)
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.service import verify_registration
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.authenticated_requests import NOW
from tests.support.fake_users_repository import FakeUsersRepository
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("users")]

VERIFICATION_STORY = "API_DESIGN §4.2"
LOGGING_STORY = "RULES §8"

VERIFICATION_EMAIL = "rahim@example.com"
LOGIN_PASSWORD = SecretStr("an-invented-long-passphrase-2026")
# Never a code of the fake, which counts up from 000001.
WRONG_CODE = "482913"
SERVICE_LOGGER_NAME = "app.features.users.service"
RATE_LIMIT_STORY = "SECURITY §11"

# Invented, only for these tests.
RATE_LIMIT_HASH_KEY = bytes(range(32))
VERIFICATION_CODE_RATE_LIMIT = RateLimit(
    name="verification_code_email",
    limit=5,
    window_seconds=900,
    allow_requests_when_store_unavailable=False,
)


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


def _build_expected_counter_key(lowercase_email: str) -> str:
    # Built here without the app helper, so a wrong prefix, key or hash in
    # the app fails on this test's own assertion (MEMORY D-180, D-191).
    identifier = hmac.new(
        RATE_LIMIT_HASH_KEY, f"email:{lowercase_email}".encode(), hashlib.sha256
    ).hexdigest()
    window_number = int(NOW.timestamp() // VERIFICATION_CODE_RATE_LIMIT.window_seconds)
    return f"rate_limit:verification_code_email:{window_number}:{identifier}"


async def _verify(
    users_repository: FakeUsersRepository,
    authentication_adapter: FakeAuthenticationAdapter,
    code: str,
    counter_store: InMemoryRateLimitCounterStore | None = None,
    email: str = VERIFICATION_EMAIL,
) -> None:
    # The session is never used: the fakes need no database.
    if counter_store is None:
        counter_store = InMemoryRateLimitCounterStore()
    await verify_registration(
        AsyncSession(),
        email,
        code,
        users_repository=users_repository,
        authentication_adapter=authentication_adapter,
        rate_limiter=RateLimiter(counter_store, ManualClock(NOW)),
        verification_code_rate_limit=VERIFICATION_CODE_RATE_LIMIT,
        rate_limit_hash_key=RATE_LIMIT_HASH_KEY,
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


async def test_verify_registration_counts_email_counter_key_when_code_is_checked() -> (
    None
):
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    account = _build_account(user_id, AccountStatus.REGISTERED)
    users_repository = FakeUsersRepository([account])
    counter_store = InMemoryRateLimitCounterStore()
    valid_code = _read_valid_code(authentication_adapter)

    # Act
    await _verify(users_repository, authentication_adapter, valid_code, counter_store)

    # Assert: one count with the exact key, and the window as expiry. The key
    # never holds the email (MEMORY D-191).
    expected_key = _build_expected_counter_key(VERIFICATION_EMAIL)
    assert counter_store.calls == [(expected_key, 900)]
    assert VERIFICATION_EMAIL not in counter_store.calls[0][0]


async def test_verify_registration_counts_lowercase_email_when_email_has_capitals() -> (
    None
):
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    account = _build_account(user_id, AccountStatus.REGISTERED)
    users_repository = FakeUsersRepository([account])
    counter_store = InMemoryRateLimitCounterStore()
    valid_code = _read_valid_code(authentication_adapter)

    # Act
    await _verify(
        users_repository,
        authentication_adapter,
        valid_code,
        counter_store,
        email="Rahim@Example.COM",
    )

    # Assert: the same counter as the lowercase email (MEMORY D-174).
    expected_key = _build_expected_counter_key(VERIFICATION_EMAIL)
    assert counter_store.calls == [(expected_key, 900)]


async def test_verify_registration_counts_request_when_no_account_exists() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    users_repository = FakeUsersRepository([])
    counter_store = InMemoryRateLimitCounterStore()

    # Act
    with pytest.raises(AppException) as raised_error:
        await _verify(
            users_repository, authentication_adapter, WRONG_CODE, counter_store
        )

    # Assert: counted like an email with an account, so a later `429` tells
    # nothing about the account (MEMORY D-191).
    assert raised_error.value.code == "invalid_verification_code"
    expected_key = _build_expected_counter_key(VERIFICATION_EMAIL)
    assert counter_store.calls == [(expected_key, 900)]


async def test_verify_registration_raises_rate_limited_when_email_limit_reached() -> (
    None
):
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 5 checks of this email in this window already.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    account = _build_account(user_id, AccountStatus.REGISTERED)
    users_repository = FakeUsersRepository([account])
    counter_store = InMemoryRateLimitCounterStore()
    counter_store.counters[_build_expected_counter_key(VERIFICATION_EMAIL)] = 5
    valid_code = _read_valid_code(authentication_adapter)

    # Act
    with pytest.raises(RateLimitExceededError):
        await _verify(
            users_repository, authentication_adapter, valid_code, counter_store
        )

    # Assert: even the right code is not checked; nothing changed.
    assert account.account_status == "registered"
    assert users_repository.recorded_operations == []
    assert authentication_adapter.users[user_id].is_email_confirmed is False


async def test_verify_registration_raises_unavailable_when_counter_store_is_down() -> (
    None
):
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    account = _build_account(user_id, AccountStatus.REGISTERED)
    users_repository = FakeUsersRepository([account])
    counter_store = InMemoryRateLimitCounterStore()
    counter_store.is_unavailable = True
    valid_code = _read_valid_code(authentication_adapter)

    # Act
    with pytest.raises(RateLimitServiceUnavailableError):
        await _verify(
            users_repository, authentication_adapter, valid_code, counter_store
        )

    # Assert: the limit fails closed (SECURITY §11); nothing changed.
    assert account.account_status == "registered"
    assert users_repository.recorded_operations == []
    assert authentication_adapter.users[user_id].is_email_confirmed is False
