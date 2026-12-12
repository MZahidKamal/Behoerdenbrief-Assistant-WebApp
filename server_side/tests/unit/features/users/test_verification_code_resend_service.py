"""Unit tests: sending a new signup code (T-087).

The service gets the fake repository and the fake authentication adapter, so
these tests need no database and no Supabase. Every email and password is
invented.
"""

import logging
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import (
    RateLimit,
    RateLimiter,
    RateLimitExceededError,
    RateLimitServiceUnavailableError,
)
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.service import resend_registration_verification_code
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.authenticated_requests import NOW
from tests.support.email_rate_limit_counter_keys import build_expected_email_counter_key
from tests.support.fake_users_repository import FakeUsersRepository
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("users")]

RESEND_STORY = "API_DESIGN §4.2"
RATE_LIMIT_STORY = "SECURITY §11"
LOGGING_STORY = "RULES §8"

RESEND_EMAIL = "rahim@example.com"
LOGIN_PASSWORD = SecretStr("an-invented-long-passphrase-2026")
SERVICE_LOGGER_NAME = "app.features.users.service"

# Invented, only for these tests. The test's own copy of the group.
RATE_LIMIT_HASH_KEY = bytes(range(32))
VERIFICATION_CODE_RESEND_RATE_LIMIT = RateLimit(
    name="verification_code_resend_email",
    limit=3,
    window_seconds=900,
    allow_requests_when_store_unavailable=False,
)


async def _create_unconfirmed_login(
    authentication_adapter: FakeAuthenticationAdapter, email: str
) -> UUID:
    # An unconfirmed login with its first code, as after the registration.
    return await authentication_adapter.create_unconfirmed_user(email, LOGIN_PASSWORD)


def _build_stored_account(
    user_id: UUID, email: str, account_status: AccountStatus
) -> User:
    # Transient: never added to a database session.
    return User(id=user_id, email=email, account_status=account_status)


def _read_current_code(
    authentication_adapter: FakeAuthenticationAdapter, email: str
) -> str | None:
    # The one valid code of this email, or `None` when it has none.
    return authentication_adapter.sent_signup_codes.get(email)


async def _resend(
    users_repository: FakeUsersRepository,
    authentication_adapter: FakeAuthenticationAdapter,
    counter_store: InMemoryRateLimitCounterStore | None = None,
    email: str = RESEND_EMAIL,
) -> None:
    # The session is never used: the fakes need no database.
    if counter_store is None:
        counter_store = InMemoryRateLimitCounterStore()
    await resend_registration_verification_code(
        AsyncSession(),
        email,
        users_repository=users_repository,
        authentication_adapter=authentication_adapter,
        rate_limiter=RateLimiter(counter_store, ManualClock(NOW)),
        verification_code_resend_rate_limit=VERIFICATION_CODE_RESEND_RATE_LIMIT,
        rate_limit_hash_key=RATE_LIMIT_HASH_KEY,
    )


async def test_resend_verification_code_sends_new_code_when_registered() -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    users_repository = FakeUsersRepository(
        [_build_stored_account(user_id, RESEND_EMAIL, AccountStatus.REGISTERED)]
    )
    first_code = _read_current_code(authentication_adapter, RESEND_EMAIL)

    # Act
    await _resend(users_repository, authentication_adapter)

    # Assert: a new code replaced the first one; nothing was written.
    current_code = _read_current_code(authentication_adapter, RESEND_EMAIL)
    assert first_code is not None
    assert current_code is not None
    assert current_code != first_code
    assert users_repository.recorded_operations == []


async def test_resend_verification_code_sends_nothing_when_no_account() -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange: a login without a row (MEMORY K-55), so only the missing row
    # can stop the resend.
    authentication_adapter = FakeAuthenticationAdapter()
    await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    first_code = _read_current_code(authentication_adapter, RESEND_EMAIL)

    # Act
    await _resend(FakeUsersRepository([]), authentication_adapter)

    # Assert: no error, and the first code is still the valid one.
    assert first_code is not None
    assert _read_current_code(authentication_adapter, RESEND_EMAIL) == first_code


@pytest.mark.parametrize(
    "account_status",
    [
        AccountStatus.VERIFIED,
        AccountStatus.ACTIVE,
        AccountStatus.DELETED,
        AccountStatus.PURGED,
    ],
)
async def test_resend_verification_code_sends_nothing_when_not_registered(
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange: the login is unconfirmed, so only the status can stop it.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    users_repository = FakeUsersRepository(
        [_build_stored_account(user_id, RESEND_EMAIL, account_status)]
    )
    first_code = _read_current_code(authentication_adapter, RESEND_EMAIL)

    # Act
    await _resend(users_repository, authentication_adapter)

    # Assert
    assert first_code is not None
    assert _read_current_code(authentication_adapter, RESEND_EMAIL) == first_code


@pytest.mark.parametrize(
    ("account_status", "expected_reason"),
    [
        pytest.param(None, "no_account", id="no_account"),
        pytest.param(
            AccountStatus.ACTIVE,
            "account_not_awaiting_verification",
            id="status_not_registered",
        ),
    ],
)
async def test_resend_verification_code_logs_reason_without_email_when_skipped(
    account_status: AccountStatus | None,
    expected_reason: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    accounts = (
        []
        if account_status is None
        else [_build_stored_account(user_id, RESEND_EMAIL, account_status)]
    )

    # Act: only the loggers of the app (CLAUDE.md §8, T-086).
    with caplog.at_level(logging.INFO, logger="app"):
        await _resend(FakeUsersRepository(accounts), authentication_adapter)

    # Assert: one INFO line with the reason only (RULES §8).
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert vars(service_records[0]).get("skip_reason") == expected_reason
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)


async def test_resend_verification_code_logs_warning_when_authentication_is_down(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    users_repository = FakeUsersRepository(
        [_build_stored_account(user_id, RESEND_EMAIL, AccountStatus.REGISTERED)]
    )
    first_code = _read_current_code(authentication_adapter, RESEND_EMAIL)
    authentication_adapter.is_unavailable = True

    # Act: no error reaches the caller, so the answer stays 202 (Q2 A).
    with caplog.at_level(logging.INFO, logger="app"):
        await _resend(users_repository, authentication_adapter)

    # Assert: one WARNING line without the email; no new code.
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.WARNING
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)
    assert _read_current_code(authentication_adapter, RESEND_EMAIL) == first_code


async def test_resend_verification_code_counts_email_counter_key_when_resent() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    users_repository = FakeUsersRepository(
        [_build_stored_account(user_id, RESEND_EMAIL, AccountStatus.REGISTERED)]
    )
    counter_store = InMemoryRateLimitCounterStore()

    # Act
    await _resend(users_repository, authentication_adapter, counter_store)

    # Assert: one count with the exact key and the window as expiry; the key
    # never holds the email (MEMORY D-192).
    expected_key = build_expected_email_counter_key(
        VERIFICATION_CODE_RESEND_RATE_LIMIT, RESEND_EMAIL, RATE_LIMIT_HASH_KEY, NOW
    )
    assert counter_store.calls == [(expected_key, 900)]
    assert RESEND_EMAIL not in counter_store.calls[0][0]


async def test_resend_verification_code_counts_lowercase_email_when_capitals() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    users_repository = FakeUsersRepository(
        [_build_stored_account(user_id, RESEND_EMAIL, AccountStatus.REGISTERED)]
    )
    counter_store = InMemoryRateLimitCounterStore()
    first_code = _read_current_code(authentication_adapter, RESEND_EMAIL)

    # Act
    await _resend(
        users_repository,
        authentication_adapter,
        counter_store,
        email="Rahim@Example.COM",
    )

    # Assert: the lowercase counter, and the code goes to the lowercase login
    # (MEMORY D-174).
    expected_key = build_expected_email_counter_key(
        VERIFICATION_CODE_RESEND_RATE_LIMIT, RESEND_EMAIL, RATE_LIMIT_HASH_KEY, NOW
    )
    assert counter_store.calls == [(expected_key, 900)]
    assert first_code is not None
    assert _read_current_code(authentication_adapter, RESEND_EMAIL) != first_code


async def test_resend_verification_code_counts_request_when_no_account_exists() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    counter_store = InMemoryRateLimitCounterStore()

    # Act
    await _resend(FakeUsersRepository([]), FakeAuthenticationAdapter(), counter_store)

    # Assert: counted like an email with an account, so a later `429` tells
    # nothing about the account (MEMORY D-192).
    expected_key = build_expected_email_counter_key(
        VERIFICATION_CODE_RESEND_RATE_LIMIT, RESEND_EMAIL, RATE_LIMIT_HASH_KEY, NOW
    )
    assert counter_store.calls == [(expected_key, 900)]


async def test_resend_verification_code_raises_rate_limited_when_limit_reached() -> (
    None
):
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 3 resends of this email in this window already.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    users_repository = FakeUsersRepository(
        [_build_stored_account(user_id, RESEND_EMAIL, AccountStatus.REGISTERED)]
    )
    counter_store = InMemoryRateLimitCounterStore()
    counter_key = build_expected_email_counter_key(
        VERIFICATION_CODE_RESEND_RATE_LIMIT, RESEND_EMAIL, RATE_LIMIT_HASH_KEY, NOW
    )
    counter_store.counters[counter_key] = 3
    first_code = _read_current_code(authentication_adapter, RESEND_EMAIL)

    # Act
    with pytest.raises(RateLimitExceededError):
        await _resend(users_repository, authentication_adapter, counter_store)

    # Assert: no new code was sent.
    assert first_code is not None
    assert _read_current_code(authentication_adapter, RESEND_EMAIL) == first_code


async def test_resend_verification_code_raises_unavailable_when_store_is_down() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_unconfirmed_login(authentication_adapter, RESEND_EMAIL)
    users_repository = FakeUsersRepository(
        [_build_stored_account(user_id, RESEND_EMAIL, AccountStatus.REGISTERED)]
    )
    counter_store = InMemoryRateLimitCounterStore()
    counter_store.is_unavailable = True
    first_code = _read_current_code(authentication_adapter, RESEND_EMAIL)

    # Act
    with pytest.raises(RateLimitServiceUnavailableError):
        await _resend(users_repository, authentication_adapter, counter_store)

    # Assert: the limit fails closed (SECURITY §11); no new code was sent.
    assert first_code is not None
    assert _read_current_code(authentication_adapter, RESEND_EMAIL) == first_code
