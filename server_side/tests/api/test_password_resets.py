"""API tests: `POST /api/v1/password-resets` (T-088).

The real app runs with all its error handlers and the TestDB. Supabase Auth
and Redis are fakes, so no network is used. Every answer that passes the
limits is the same empty `202`, so it never shows whether an account exists
(API_DESIGN §4.2). Every email and password is invented.
"""

import logging

import allure
import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.rate_limit import RateLimit
from app.features.users.constants import AccountStatus
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.account_rows import LOGIN_PASSWORD, create_login_and_account_row
from tests.support.authenticated_requests import NOW
from tests.support.client_addresses import (
    build_expected_retry_after,
    open_client_from_address,
)
from tests.support.email_rate_limit_counter_keys import build_expected_email_counter_key
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.problem_details import read_field_errors, read_problem_code

pytestmark = [allure.feature("users")]

RESET_STORY = "API_DESIGN §4.2"
RATE_LIMIT_STORY = "SECURITY §11"
LOGGING_STORY = "RULES §8"

RESET_PATH = "/api/v1/password-resets"
RESET_EMAIL = "rahim@example.com"
RESET_BODY = {"email": RESET_EMAIL}
# Invented, never an account in these tests.
OTHER_EMAIL = "karim@example.com"

# The limit per IP address of the authentication endpoints (SECURITY §11).
ADDRESS_LIMIT = 10
ADDRESS_WINDOW_SECONDS = 900
# The per-email group: 3 requests in 15 minutes (SECURITY §11, MEMORY D-193).
EMAIL_LIMIT = 3
EMAIL_WINDOW_SECONDS = 900
EMAIL_COUNTER_KEY_START = "rate_limit:password_reset_email:"
# The test's own copy of the group, never the one in `app.state`, so a wrong
# name or window in the app fails these tests (MEMORY D-193).
PASSWORD_RESET_EMAIL_RATE_LIMIT = RateLimit(
    name="password_reset_email",
    limit=EMAIL_LIMIT,
    window_seconds=EMAIL_WINDOW_SECONDS,
    allow_requests_when_store_unavailable=False,
)


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.VERIFIED, AccountStatus.ACTIVE],
    ids=["verified", "active"],
)
async def test_post_password_resets_returns_202_and_sends_email_when_can_log_in(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange
    await create_login_and_account_row(
        fake_authentication_adapter, test_database_engine, RESET_EMAIL, account_status
    )

    # Act
    response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert: an empty `202`, and one reset email.
    assert response.status_code == 202
    assert response.content == b""
    assert fake_authentication_adapter.sent_password_reset_emails == [RESET_EMAIL]


async def test_post_password_resets_returns_202_and_sends_nothing_when_no_account(
    registration_client: httpx.AsyncClient,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange: a login without a row (MEMORY D-187), so only the missing row
    # can stop the email.
    await fake_authentication_adapter.create_unconfirmed_user(
        RESET_EMAIL, LOGIN_PASSWORD
    )

    # Act
    response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert: the same empty `202` as with an account; no email.
    assert response.status_code == 202
    assert response.content == b""
    assert fake_authentication_adapter.sent_password_reset_emails == []


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.REGISTERED, AccountStatus.DELETED, AccountStatus.PURGED],
    ids=["registered", "deleted", "purged"],
)
async def test_post_password_resets_returns_202_and_sends_nothing_when_cannot_log_in(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange: the fake sends to every login, so only the status can stop it.
    await create_login_and_account_row(
        fake_authentication_adapter, test_database_engine, RESET_EMAIL, account_status
    )

    # Act
    response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert
    assert response.status_code == 202
    assert response.content == b""
    assert fake_authentication_adapter.sent_password_reset_emails == []


async def test_post_password_resets_returns_202_when_authentication_is_down(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RESET_STORY)

    # Arrange
    await create_login_and_account_row(
        fake_authentication_adapter,
        test_database_engine,
        RESET_EMAIL,
        AccountStatus.VERIFIED,
    )
    fake_authentication_adapter.is_unavailable = True

    # Act
    response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert: the same empty `202`, so an outage shows nothing (MEMORY D-193).
    assert response.status_code == 202
    assert response.content == b""
    assert fake_authentication_adapter.sent_password_reset_emails == []


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        pytest.param(
            {"email": "rahim"}, [("/email", "invalid_format")], id="email_invalid"
        ),
        pytest.param(
            {**RESET_BODY, "referral_code": "ABC123"},
            [("/referral_code", "invalid_format")],
            id="unknown_field",
        ),
        pytest.param(
            {**RESET_BODY, "new_password": "an-invented-new-passphrase-2026"},
            [("/new_password", "invalid_format")],
            id="password_field",
        ),
        pytest.param({}, [("/email", "required")], id="email_missing"),
    ],
)
async def test_post_password_resets_returns_422_when_body_is_invalid(
    registration_client: httpx.AsyncClient,
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
) -> None:
    allure.dynamic.story(RESET_STORY)

    # Act
    response = await registration_client.post(RESET_PATH, json=body)

    # Assert: also a new password is refused; this route sets none (MEMORY D-170).
    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == expected_field_errors


async def test_post_password_resets_returns_429_when_address_limit_is_exceeded(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 10 requests, each with another email, so no per-email counter
    # comes near its limit of 3; only the limit per IP address can refuse.
    for request_number in range(ADDRESS_LIMIT):
        allowed_response = await registration_client.post(
            RESET_PATH, json={"email": f"person-{request_number}@example.com"}
        )
        assert allowed_response.status_code == 202

    # Act: an eleventh email, from the same address.
    response = await registration_client.post(
        RESET_PATH, json={"email": "person-last@example.com"}
    )

    # Assert
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    expected_retry_after = build_expected_retry_after(ADDRESS_WINDOW_SECONDS, NOW)
    assert response.headers.get("Retry-After") == expected_retry_after


async def test_post_password_resets_returns_429_when_many_addresses_use_one_email(
    registration_application: FastAPI,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 3 requests, each from another IP address (RFC 5737), so no
    # per-IP counter comes near its limit.
    await create_login_and_account_row(
        fake_authentication_adapter,
        test_database_engine,
        RESET_EMAIL,
        AccountStatus.VERIFIED,
    )
    for address_number in range(1, EMAIL_LIMIT + 1):
        async with open_client_from_address(
            registration_application, f"203.0.113.{address_number}"
        ) as client:
            allowed_response = await client.post(RESET_PATH, json=RESET_BODY)
        assert allowed_response.status_code == 202
    emails_before_limit = list(fake_authentication_adapter.sent_password_reset_emails)

    # Act: a fourth request, from a fourth address.
    async with open_client_from_address(
        registration_application, "203.0.113.100"
    ) as client:
        response = await client.post(RESET_PATH, json=RESET_BODY)

    # Assert: refused before Supabase Auth, so no new email.
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    expected_retry_after = build_expected_retry_after(EMAIL_WINDOW_SECONDS, NOW)
    assert response.headers.get("Retry-After") == expected_retry_after
    assert fake_authentication_adapter.sent_password_reset_emails == (
        emails_before_limit
    )


async def test_post_password_resets_returns_429_when_email_has_no_account(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 3 requests for an email without an account.
    for _ in range(EMAIL_LIMIT):
        allowed_response = await registration_client.post(RESET_PATH, json=RESET_BODY)
        assert allowed_response.status_code == 202

    # Act
    response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert: counted like an account, so the limit shows nothing (MEMORY D-193).
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    expected_retry_after = build_expected_retry_after(EMAIL_WINDOW_SECONDS, NOW)
    assert response.headers.get("Retry-After") == expected_retry_after


async def test_post_password_resets_returns_202_when_other_email_reached_limit(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: another email uses up its own limit first.
    await create_login_and_account_row(
        fake_authentication_adapter,
        test_database_engine,
        RESET_EMAIL,
        AccountStatus.VERIFIED,
    )
    for _ in range(EMAIL_LIMIT):
        other_response = await registration_client.post(
            RESET_PATH, json={"email": OTHER_EMAIL}
        )
        assert other_response.status_code == 202

    # Act
    response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert: each email has its own counter.
    assert response.status_code == 202
    assert fake_authentication_adapter.sent_password_reset_emails == [RESET_EMAIL]


async def test_post_password_resets_returns_503_when_limit_store_is_down(
    registration_client: httpx.AsyncClient,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    rate_limit_counter_store.is_unavailable = True

    # Act
    response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert: fail closed (MEMORY D-193).
    assert response.status_code == 503
    assert read_problem_code(response) == "service_unavailable"


async def test_post_password_resets_logs_no_email_when_authentication_is_down(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    await create_login_and_account_row(
        fake_authentication_adapter,
        test_database_engine,
        RESET_EMAIL,
        AccountStatus.VERIFIED,
    )
    fake_authentication_adapter.is_unavailable = True

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert: one WARNING, and no value of any app log record holds the email,
    # also not in its extra fields (RULES §8).
    assert response.status_code == 202
    app_records = [
        record for record in caplog.records if record.name.startswith("app.")
    ]
    assert any(record.levelno == logging.WARNING for record in app_records)
    assert not any(
        "rahim" in str(value).lower()
        for record in app_records
        for value in vars(record).values()
    )


async def test_post_password_resets_stores_hashed_email_key_when_requested(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: the app's own hash key; the expected key is built without the
    # app helper (MEMORY D-193).
    rate_limit_hash_key: bytes = registration_application.state.rate_limit_ip_hash_key
    expected_key = build_expected_email_counter_key(
        PASSWORD_RESET_EMAIL_RATE_LIMIT,
        RESET_EMAIL,
        rate_limit_hash_key,
        NOW,
    )

    # Act
    await registration_client.post(RESET_PATH, json=RESET_BODY)

    # Assert
    email_counter_keys = [
        key
        for key, _ in rate_limit_counter_store.calls
        if key.startswith(EMAIL_COUNTER_KEY_START)
    ]
    assert email_counter_keys == [expected_key]
    assert all("rahim" not in key for key, _ in rate_limit_counter_store.calls)
