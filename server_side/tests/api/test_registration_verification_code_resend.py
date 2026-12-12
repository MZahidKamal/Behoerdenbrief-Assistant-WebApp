"""API tests: `POST /api/v1/registrations/verification-code` (T-087).

The real app runs with all its error handlers and the TestDB. Supabase Auth
and Redis are fakes, so no network is used. Every answer that passes the
limits is the same empty `202`, so it never shows whether an account exists
(API_DESIGN §4.2). Every email and password is invented.
"""

import logging
from uuid import UUID

import allure
import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.rate_limit import RateLimit
from app.features.users.constants import AccountStatus
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.factories.users import build_user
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

RESEND_STORY = "API_DESIGN §4.2"
RATE_LIMIT_STORY = "SECURITY §11"
LOGGING_STORY = "RULES §8"

RESEND_PATH = "/api/v1/registrations/verification-code"
VERIFY_PATH = "/api/v1/registrations/verify"
RESEND_EMAIL = "rahim@example.com"
RESEND_BODY = {"email": RESEND_EMAIL}
# Invented, never an account in these tests.
OTHER_EMAIL = "karim@example.com"
LOGIN_PASSWORD = SecretStr("an-invented-long-passphrase-2026")

# The limit per IP address of the authentication endpoints (SECURITY §11).
ADDRESS_LIMIT = 10
# The per-email group: 3 requests in 15 minutes (SECURITY §11, MEMORY D-192).
EMAIL_LIMIT = 3
EMAIL_WINDOW_SECONDS = 900
EMAIL_COUNTER_KEY_START = "rate_limit:verification_code_resend_email:"
# The test's own copy of the group, never the one in `app.state`, so a wrong
# name or window in the app fails these tests (MEMORY D-192).
VERIFICATION_CODE_RESEND_EMAIL_RATE_LIMIT = RateLimit(
    name="verification_code_resend_email",
    limit=EMAIL_LIMIT,
    window_seconds=EMAIL_WINDOW_SECONDS,
    allow_requests_when_store_unavailable=False,
)


async def _create_login_and_row(
    fake_authentication_adapter: FakeAuthenticationAdapter,
    test_database_engine: AsyncEngine,
    account_status: AccountStatus,
) -> UUID:
    # The login first, as at registration; its id becomes the row id, as in
    # production (ARCHITECTURE §7.8). The encrypted columns hold invented
    # bytes: the resend never decrypts them.
    user_id = await fake_authentication_adapter.create_unconfirmed_user(
        RESEND_EMAIL, LOGIN_PASSWORD
    )
    user = build_user(
        id=user_id, email=RESEND_EMAIL, account_status=account_status.value
    )
    async with create_session_factory(test_database_engine)() as database_session:
        database_session.add(user)
        await database_session.commit()
    return user_id


async def test_post_verification_code_returns_202_and_sends_code_when_registered(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange
    await _create_login_and_row(
        fake_authentication_adapter, test_database_engine, AccountStatus.REGISTERED
    )
    first_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)

    # Act
    response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert: an empty `202`, and a new code replaced the first one.
    assert response.status_code == 202
    assert response.content == b""
    current_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)
    assert first_code is not None
    assert current_code is not None
    assert current_code != first_code


async def test_post_verification_code_returns_202_and_sends_nothing_when_no_account(
    registration_client: httpx.AsyncClient,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange: a login without a row (MEMORY K-55), so only the missing row
    # can stop the resend.
    await fake_authentication_adapter.create_unconfirmed_user(
        RESEND_EMAIL, LOGIN_PASSWORD
    )
    first_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)

    # Act
    response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert: the same empty `202` as with an account; no new code.
    assert response.status_code == 202
    assert response.content == b""
    assert first_code is not None
    assert fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL) == (
        first_code
    )


async def test_post_verification_code_returns_202_and_sends_nothing_when_verified(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange: the login is unconfirmed, so only the status can stop it.
    await _create_login_and_row(
        fake_authentication_adapter, test_database_engine, AccountStatus.VERIFIED
    )
    first_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)

    # Act
    response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert
    assert response.status_code == 202
    assert response.content == b""
    assert first_code is not None
    assert fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL) == (
        first_code
    )


async def test_post_verification_code_returns_202_when_authentication_is_down(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange
    await _create_login_and_row(
        fake_authentication_adapter, test_database_engine, AccountStatus.REGISTERED
    )
    fake_authentication_adapter.is_unavailable = True

    # Act
    response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert: the same empty `202`, so an outage shows nothing (Q2 A).
    assert response.status_code == 202
    assert response.content == b""


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        pytest.param(
            {"email": "rahim"}, [("/email", "invalid_format")], id="email_invalid"
        ),
        pytest.param(
            {**RESEND_BODY, "referral_code": "ABC123"},
            [("/referral_code", "invalid_format")],
            id="unknown_field",
        ),
        pytest.param({}, [("/email", "required")], id="email_missing"),
    ],
)
async def test_post_verification_code_returns_422_when_body_is_invalid(
    registration_client: httpx.AsyncClient,
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Act
    response = await registration_client.post(RESEND_PATH, json=body)

    # Assert
    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == expected_field_errors


async def test_post_verification_code_returns_429_when_address_limit_is_exceeded(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 10 requests, each with another email, so no per-email counter
    # comes near its limit of 3; only the limit per IP address can refuse.
    for request_number in range(ADDRESS_LIMIT):
        allowed_response = await registration_client.post(
            RESEND_PATH, json={"email": f"person-{request_number}@example.com"}
        )
        assert allowed_response.status_code == 202

    # Act: an eleventh email, from the same address.
    response = await registration_client.post(
        RESEND_PATH, json={"email": "person-last@example.com"}
    )

    # Assert
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    assert response.headers.get("Retry-After") is not None


async def test_post_verification_code_returns_429_when_many_addresses_use_one_email(
    registration_application: FastAPI,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 3 resends, each from another IP address (RFC 5737), so no
    # per-IP counter comes near its limit.
    await _create_login_and_row(
        fake_authentication_adapter, test_database_engine, AccountStatus.REGISTERED
    )
    for address_number in range(1, EMAIL_LIMIT + 1):
        async with open_client_from_address(
            registration_application, f"203.0.113.{address_number}"
        ) as client:
            allowed_response = await client.post(RESEND_PATH, json=RESEND_BODY)
        assert allowed_response.status_code == 202
    code_before_limit = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)

    # Act: a fourth resend, from a fourth address.
    async with open_client_from_address(
        registration_application, "203.0.113.100"
    ) as client:
        response = await client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert: refused before Supabase Auth, so no new code.
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    expected_retry_after = build_expected_retry_after(EMAIL_WINDOW_SECONDS, NOW)
    assert response.headers.get("Retry-After") == expected_retry_after
    assert fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL) == (
        code_before_limit
    )


async def test_post_verification_code_returns_429_when_email_has_no_account(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 3 requests for an email without an account.
    for _ in range(EMAIL_LIMIT):
        allowed_response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)
        assert allowed_response.status_code == 202

    # Act
    response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert: counted like an account, so the limit shows nothing (MEMORY D-192).
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"


async def test_post_verification_code_returns_202_when_other_email_reached_limit(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: another email uses up its own limit first.
    await _create_login_and_row(
        fake_authentication_adapter, test_database_engine, AccountStatus.REGISTERED
    )
    for _ in range(EMAIL_LIMIT):
        other_response = await registration_client.post(
            RESEND_PATH, json={"email": OTHER_EMAIL}
        )
        assert other_response.status_code == 202
    first_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)

    # Act
    response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert: each email has its own counter.
    assert response.status_code == 202
    current_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)
    assert first_code is not None
    assert current_code is not None
    assert current_code != first_code


async def test_post_verification_code_returns_503_when_limit_store_is_down(
    registration_client: httpx.AsyncClient,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    rate_limit_counter_store.is_unavailable = True

    # Act
    response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert: fail closed (MEMORY D-192).
    assert response.status_code == 503
    assert read_problem_code(response) == "service_unavailable"


async def test_post_verification_code_logs_no_email_when_authentication_is_down(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    await _create_login_and_row(
        fake_authentication_adapter, test_database_engine, AccountStatus.REGISTERED
    )
    fake_authentication_adapter.is_unavailable = True

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)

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


async def test_post_verification_code_stores_hashed_email_key_when_requested(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: the app's own hash key; the expected key is built without the
    # app helper (MEMORY D-192).
    rate_limit_hash_key: bytes = registration_application.state.rate_limit_ip_hash_key
    expected_key = build_expected_email_counter_key(
        VERIFICATION_CODE_RESEND_EMAIL_RATE_LIMIT,
        RESEND_EMAIL,
        rate_limit_hash_key,
        NOW,
    )

    # Act
    await registration_client.post(RESEND_PATH, json=RESEND_BODY)

    # Assert
    email_counter_keys = [
        key
        for key, _ in rate_limit_counter_store.calls
        if key.startswith(EMAIL_COUNTER_KEY_START)
    ]
    assert email_counter_keys == [expected_key]
    assert all("rahim" not in key for key, _ in rate_limit_counter_store.calls)


async def test_post_verification_code_makes_old_code_invalid_when_resent(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RESEND_STORY)

    # Arrange
    await _create_login_and_row(
        fake_authentication_adapter, test_database_engine, AccountStatus.REGISTERED
    )
    first_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)
    resend_response = await registration_client.post(RESEND_PATH, json=RESEND_BODY)
    assert resend_response.status_code == 202
    new_code = fake_authentication_adapter.sent_signup_codes.get(RESEND_EMAIL)

    # Act
    old_code_response = await registration_client.post(
        VERIFY_PATH, json={"email": RESEND_EMAIL, "code": first_code}
    )
    new_code_response = await registration_client.post(
        VERIFY_PATH, json={"email": RESEND_EMAIL, "code": new_code}
    )

    # Assert
    assert old_code_response.status_code == 400
    assert new_code_response.status_code == 200
