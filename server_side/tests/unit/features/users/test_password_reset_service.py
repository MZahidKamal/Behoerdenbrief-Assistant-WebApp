"""Unit tests: requesting a password reset email (T-088).

The service gets the fake repository and the fake authentication adapter, so
these tests need no database and no Supabase. Every email and password is
invented.
"""

import logging

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import (
    RateLimit,
    RateLimiter,
    RateLimitExceededError,
    RateLimitServiceUnavailableError,
)
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.service import request_password_reset
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.account_rows import LOGIN_PASSWORD
from tests.support.authenticated_requests import NOW
from tests.support.email_rate_limit_counter_keys import build_expected_email_counter_key
from tests.support.fake_users_repository import FakeUsersRepository
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("users")]

RESET_STORY = "API_DESIGN §4.2"
RATE_LIMIT_STORY = "SECURITY §11"
LOGGING_STORY = "RULES §8"

RESET_EMAIL = "rahim@example.com"
SERVICE_LOGGER_NAME = "app.features.users.service"

# Invented, only for these tests. The test's own copy of the group, so a wrong
# name or window in the app fails these tests (MEMORY D-193).
RATE_LIMIT_HASH_KEY = bytes(range(32))
PASSWORD_RESET_RATE_LIMIT = RateLimit(
    name="password_reset_email",
    limit=3,
    window_seconds=900,
    allow_requests_when_store_unavailable=False,
)


async def _request_password_reset(
    users_repository: FakeUsersRepository,
    authentication_adapter: FakeAuthenticationAdapter,
    counter_store: InMemoryRateLimitCounterStore | None = None,
    email: str = RESET_EMAIL,
) -> None:
    # The session is never used: the fakes need no database.
    if counter_store is None:
        counter_store = InMemoryRateLimitCounterStore()
    await request_password_reset(
        AsyncSession(),
        email,
        users_repository=users_repository,
        authentication_adapter=authentication_adapter,
        rate_limiter=RateLimiter(counter_store, ManualClock(NOW)),
        password_reset_rate_limit=PASSWORD_RESET_RATE_LIMIT,
        rate_limit_hash_key=RATE_LIMIT_HASH_KEY,
    )


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.VERIFIED, AccountStatus.ACTIVE],
    ids=["verified", "active"],
)
async def test_request_password_reset_sends_email_when_account_can_log_in(
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=account_status)]
    )

    # Act
    await _request_password_reset(users_repository, authentication_adapter)

    # Assert: one reset email; nothing was written.
    assert authentication_adapter.sent_password_reset_emails == [RESET_EMAIL]
    assert users_repository.recorded_operations == []


async def test_request_password_reset_sends_nothing_when_no_account() -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange: a login without a row (MEMORY D-187), so only the missing row
    # can stop the email.
    authentication_adapter = FakeAuthenticationAdapter()
    await authentication_adapter.create_unconfirmed_user(RESET_EMAIL, LOGIN_PASSWORD)

    # Act
    await _request_password_reset(FakeUsersRepository([]), authentication_adapter)

    # Assert
    assert authentication_adapter.sent_password_reset_emails == []


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.REGISTERED, AccountStatus.DELETED, AccountStatus.PURGED],
    ids=["registered", "deleted", "purged"],
)
async def test_request_password_reset_sends_nothing_when_account_cannot_log_in(
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange: the fake sends to every login, so only the status can stop it.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=account_status)]
    )

    # Act
    await _request_password_reset(users_repository, authentication_adapter)

    # Assert
    assert authentication_adapter.sent_password_reset_emails == []


async def test_request_password_reset_sends_lowercase_email() -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=AccountStatus.VERIFIED)]
    )

    # Act
    await _request_password_reset(
        users_repository, authentication_adapter, email="Rahim@Example.COM"
    )

    # Assert: the account is found, and the email goes to the lowercase login
    # (the `users` table keeps emails lowercase: check `email_lowercase`).
    assert authentication_adapter.sent_password_reset_emails == [RESET_EMAIL]


async def test_request_password_reset_returns_when_authentication_is_down() -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=AccountStatus.VERIFIED)]
    )
    authentication_adapter.is_unavailable = True

    # Act: no error reaches the caller, so the answer stays 202 (MEMORY D-193).
    await _request_password_reset(users_repository, authentication_adapter)

    # Assert
    assert authentication_adapter.sent_password_reset_emails == []


async def test_request_password_reset_logs_warning_when_authentication_is_down(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=AccountStatus.VERIFIED)]
    )
    authentication_adapter.is_unavailable = True

    # Act: only the loggers of the app.
    with caplog.at_level(logging.INFO, logger="app"):
        await _request_password_reset(users_repository, authentication_adapter)

    # Assert: one WARNING line with the error type only (RULES §8).
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.WARNING
    assert service_records[0].getMessage() == (
        "A password reset email could not be sent "
        "(AuthenticationServiceUnavailableError)"
    )
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)


async def test_request_password_reset_logs_skip_reason_when_no_account(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Act: only the loggers of the app.
    with caplog.at_level(logging.INFO, logger="app"):
        await _request_password_reset(
            FakeUsersRepository([]), FakeAuthenticationAdapter()
        )

    # Assert: one INFO line with the reason only (RULES §8).
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert vars(service_records[0]).get("skip_reason") == "no_account"
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.REGISTERED, AccountStatus.DELETED, AccountStatus.PURGED],
    ids=["registered", "deleted", "purged"],
)
async def test_request_password_reset_logs_skip_reason_when_account_cannot_log_in(
    account_status: AccountStatus,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=account_status)]
    )

    # Act: only the loggers of the app.
    with caplog.at_level(logging.INFO, logger="app"):
        await _request_password_reset(users_repository, authentication_adapter)

    # Assert: one INFO line with the reason only (RULES §8).
    service_records = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert vars(service_records[0]).get("skip_reason") == "account_cannot_log_in"
    record_texts = [str(value) for value in vars(service_records[0]).values()]
    assert not any("rahim" in record_text.lower() for record_text in record_texts)


async def test_request_password_reset_raises_when_email_limit_is_exceeded() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 3 requests for this email in this window already.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=AccountStatus.VERIFIED)]
    )
    counter_store = InMemoryRateLimitCounterStore()
    counter_key = build_expected_email_counter_key(
        PASSWORD_RESET_RATE_LIMIT, RESET_EMAIL, RATE_LIMIT_HASH_KEY, NOW
    )
    counter_store.counters[counter_key] = 3

    # Act
    with pytest.raises(RateLimitExceededError):
        await _request_password_reset(
            users_repository, authentication_adapter, counter_store
        )

    # Assert: refused before Supabase Auth, so no email.
    assert authentication_adapter.sent_password_reset_emails == []


async def test_request_password_reset_counts_email_without_account() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    counter_store = InMemoryRateLimitCounterStore()

    # Act
    await _request_password_reset(
        FakeUsersRepository([]), FakeAuthenticationAdapter(), counter_store
    )

    # Assert: counted like an email with an account, so a later `429` tells
    # nothing about the account (MEMORY D-193).
    expected_key = build_expected_email_counter_key(
        PASSWORD_RESET_RATE_LIMIT, RESET_EMAIL, RATE_LIMIT_HASH_KEY, NOW
    )
    assert counter_store.calls == [(expected_key, 900)]


async def test_request_password_reset_raises_when_limit_store_is_down() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: no account, so only the limit can raise.
    counter_store = InMemoryRateLimitCounterStore()
    counter_store.is_unavailable = True

    # Act and assert: the limit fails closed (SECURITY §11).
    with pytest.raises(RateLimitServiceUnavailableError):
        await _request_password_reset(
            FakeUsersRepository([]), FakeAuthenticationAdapter(), counter_store
        )


async def test_request_password_reset_stores_hashed_email_counter_key() -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )
    users_repository = FakeUsersRepository(
        [User(id=user_id, email=RESET_EMAIL, account_status=AccountStatus.VERIFIED)]
    )
    counter_store = InMemoryRateLimitCounterStore()

    # Act: the email with capitals.
    await _request_password_reset(
        users_repository,
        authentication_adapter,
        counter_store,
        email="Rahim@Example.COM",
    )

    # Assert: one count with the key of the lowercase email and the window as
    # expiry; the key never holds the email (MEMORY D-191).
    expected_key = build_expected_email_counter_key(
        PASSWORD_RESET_RATE_LIMIT, RESET_EMAIL, RATE_LIMIT_HASH_KEY, NOW
    )
    assert counter_store.calls == [(expected_key, 900)]
    assert RESET_EMAIL not in counter_store.calls[0][0]
