"""API tests: `POST /api/v1/registrations/verify` (API_DESIGN §4.2; T-086).

The real app runs with all its error handlers and the TestDB. Supabase Auth
and Redis are fakes, so no network is used. These tests prove the rollback:
a refused code leaves the stored status `registered`. Every name, email,
password and code is invented.
"""

import hashlib
import hmac
import logging
import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from uuid import UUID

import allure
import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.encryption import EncryptionKeys
from app.features.users import repository
from app.features.users.constants import AccountStatus
from app.features.users.repository import NewUser, UserIdentity
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.authenticated_requests import NOW
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.problem_details import read_field_errors, read_problem_code

pytestmark = [allure.feature("users")]

VERIFICATION_STORY = "API_DESIGN §4.2"
RATE_LIMIT_STORY = "SECURITY §11"
LOGGING_STORY = "RULES §8"

VERIFY_PATH = "/api/v1/registrations/verify"
REGISTRATION_EMAIL = "rahim@example.com"
LOGIN_PASSWORD = SecretStr("an-invented-long-passphrase-2026")
ACCOUNT_IDENTITY = UserIdentity(
    first_name="Rahim", last_name="Uddin", date_of_birth=date(1990, 5, 14)
)
# Never a code of the fake, which counts up from 000001.
WRONG_CODE = "482913"


async def _create_account(
    application: FastAPI,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    account_status: AccountStatus = AccountStatus.REGISTERED,
) -> UUID:
    # The login first, as at registration; its id becomes the row id. The
    # row is written by the repository, not by POST /registrations.
    user_id = await fake_authentication_adapter.create_unconfirmed_user(
        REGISTRATION_EMAIL, LOGIN_PASSWORD
    )
    encryption_keys: EncryptionKeys = application.state.encryption_keys
    new_user = NewUser(
        id=user_id,
        email=REGISTRATION_EMAIL,
        identity=ACCOUNT_IDENTITY,
        identity_hash=user_id.hex * 2,
        previous_user_id=None,
        account_status=account_status,
        disclaimer_accepted_at=NOW,
        privacy_terms_accepted_at=NOW,
    )
    session_factory = create_session_factory(test_database_engine)
    async with session_factory() as database_session:
        await repository.create_user(database_session, new_user, encryption_keys)
        await database_session.commit()
    return user_id


async def _read_account_status(
    test_database_engine: AsyncEngine, user_id: UUID
) -> str | None:
    session_factory = create_session_factory(test_database_engine)
    async with session_factory() as database_session:
        user = await repository.get_user_by_id(database_session, user_id)
    return None if user is None else user.account_status


def _read_valid_code(fake_authentication_adapter: FakeAuthenticationAdapter) -> str:
    return fake_authentication_adapter.sent_signup_codes[REGISTRATION_EMAIL]


def _build_body(code: object) -> dict[str, object]:
    return {"email": REGISTRATION_EMAIL, "code": code}


# The per-email group: 5 checks in 15 minutes (SECURITY §11, MEMORY D-191).
EMAIL_LIMIT = 5
EMAIL_WINDOW_SECONDS = 900
EMAIL_COUNTER_KEY_START = "rate_limit:verification_code_email:"
# Invented, never an account in these tests.
OTHER_EMAIL = "karim@example.com"


@asynccontextmanager
async def _open_client_from_address(
    application: FastAPI, client_address: str
) -> AsyncIterator[httpx.AsyncClient]:
    # The test app counts the direct connection (TRUSTED_PROXY_COUNT 0), so
    # each client here is one IP address (SECURITY §11).
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application, client=(client_address, 50000)),
        base_url="http://test",
    ) as client:
        yield client


def _build_expected_retry_after() -> str:
    # The seconds until the 15-minute window of NOW ends, rounded up.
    timestamp = NOW.timestamp()
    window_end = (int(timestamp // EMAIL_WINDOW_SECONDS) + 1) * EMAIL_WINDOW_SECONDS
    return str(math.ceil(window_end - timestamp))


async def test_post_registrations_verify_returns_200_when_code_is_right(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange
    user_id = await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    valid_code = _read_valid_code(fake_authentication_adapter)

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body(valid_code))

    # Assert: the answer holds no token; the row and the ended session.
    assert response.status_code == 200
    assert response.json() == {"account_status": "verified"}
    assert await _read_account_status(test_database_engine, user_id) == "verified"
    ended_sessions = fake_authentication_adapter.ended_signup_code_sessions
    assert ended_sessions == [REGISTRATION_EMAIL]


@pytest.mark.parametrize(
    ("invalid_code_case", "expected_stored_status"),
    [
        pytest.param("wrong", "registered", id="wrong"),
        pytest.param("expired", "registered", id="expired"),
        pytest.param("used", "verified", id="used"),
    ],
)
async def test_post_registrations_verify_returns_400_when_code_is_invalid(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    invalid_code_case: str,
    expected_stored_status: str,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: "used" means the right code was entered once already. The
    # second call is then refused by the status check (the row is already
    # `verified`), not by Supabase Auth.
    user_id = await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    code = _read_valid_code(fake_authentication_adapter)
    if invalid_code_case == "wrong":
        code = WRONG_CODE
    elif invalid_code_case == "expired":
        fake_authentication_adapter.expire_signup_code(REGISTRATION_EMAIL)
    else:
        first_response = await registration_client.post(
            VERIFY_PATH, json=_build_body(code)
        )
        assert first_response.status_code == 200

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body(code))

    # Assert: one code for every case; the rollback keeps the stored status.
    assert response.status_code == 400
    assert read_problem_code(response) == "invalid_verification_code"
    assert "rahim" not in response.text.lower()
    stored_status = await _read_account_status(test_database_engine, user_id)
    assert stored_status == expected_stored_status


async def test_post_registrations_verify_returns_400_when_row_is_missing(
    registration_client: httpx.AsyncClient,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: a login without a row (MEMORY K-55).
    user_id = await fake_authentication_adapter.create_unconfirmed_user(
        REGISTRATION_EMAIL, LOGIN_PASSWORD
    )
    valid_code = _read_valid_code(fake_authentication_adapter)

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body(valid_code))

    # Assert: Supabase Auth never confirmed the login.
    assert response.status_code == 400
    assert read_problem_code(response) == "invalid_verification_code"
    assert fake_authentication_adapter.users[user_id].is_email_confirmed is False


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.VERIFIED, AccountStatus.ACTIVE, AccountStatus.DELETED],
)
async def test_post_registrations_verify_returns_400_when_status_is_not_registered(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    account_status: AccountStatus,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange: the code is valid, so only the status can refuse it.
    user_id = await _create_account(
        registration_application,
        test_database_engine,
        fake_authentication_adapter,
        account_status,
    )
    valid_code = _read_valid_code(fake_authentication_adapter)

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body(valid_code))

    # Assert: the status is kept, and Supabase Auth was never asked.
    assert response.status_code == 400
    assert read_problem_code(response) == "invalid_verification_code"
    stored_status = await _read_account_status(test_database_engine, user_id)
    assert stored_status == account_status.value
    assert fake_authentication_adapter.users[user_id].is_email_confirmed is False


async def test_post_registrations_verify_returns_503_when_authentication_is_down(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange
    user_id = await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    valid_code = _read_valid_code(fake_authentication_adapter)
    fake_authentication_adapter.is_unavailable = True

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body(valid_code))

    # Assert: the update ran first, and the rollback undid it (RULES §4.2).
    assert response.status_code == 503
    assert read_problem_code(response) == "service_unavailable"
    assert await _read_account_status(test_database_engine, user_id) == "registered"


INVALID_CODE_FIELD_ERROR = [("/code", "invalid_format")]


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        pytest.param(_build_body("48291"), INVALID_CODE_FIELD_ERROR, id="five_digits"),
        pytest.param(
            _build_body("4829130"), INVALID_CODE_FIELD_ERROR, id="seven_digits"
        ),
        pytest.param(_build_body("48291a"), INVALID_CODE_FIELD_ERROR, id="letters"),
        pytest.param(
            _build_body("৪৮২৯১৩"), INVALID_CODE_FIELD_ERROR, id="bengali_digits"
        ),
        pytest.param(
            _build_body(482913), INVALID_CODE_FIELD_ERROR, id="code_as_number"
        ),
        pytest.param(
            {"email": REGISTRATION_EMAIL}, [("/code", "required")], id="missing"
        ),
    ],
)
async def test_post_registrations_verify_returns_422_when_code_is_malformed(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange
    user_id = await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    valid_code = _read_valid_code(fake_authentication_adapter)

    # Act
    response = await registration_client.post(VERIFY_PATH, json=body)

    # Assert: refused before the service, so the valid code is not used up.
    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == expected_field_errors
    assert fake_authentication_adapter.sent_signup_codes.get(REGISTRATION_EMAIL) == (
        valid_code
    )
    assert await _read_account_status(test_database_engine, user_id) == "registered"


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        pytest.param(
            {"email": "rahim", "code": "000001"},
            [("/email", "invalid_format")],
            id="email_invalid",
        ),
        pytest.param(
            {**_build_body("000001"), "referral_code": "ABC123"},
            [("/referral_code", "invalid_format")],
            id="unknown_field",
        ),
    ],
)
async def test_post_registrations_verify_returns_422_when_body_is_invalid(
    registration_client: httpx.AsyncClient,
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Act
    response = await registration_client.post(VERIFY_PATH, json=body)

    # Assert
    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == expected_field_errors


async def test_post_registrations_verify_returns_200_when_email_has_upper_case(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(VERIFICATION_STORY)

    # Arrange
    user_id = await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    body = {
        "email": "Rahim@Example.COM",
        "code": _read_valid_code(fake_authentication_adapter),
    }

    # Act
    response = await registration_client.post(VERIFY_PATH, json=body)

    # Assert: the stored email is lowercase (MEMORY D-174).
    assert response.status_code == 200
    assert await _read_account_status(test_database_engine, user_id) == "verified"


async def test_post_registrations_verify_returns_429_when_limit_is_exceeded(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 10 empty bodies; each is counted before the body check.
    for _ in range(10):
        allowed_response = await registration_client.post(VERIFY_PATH, json={})
        assert allowed_response.status_code == 422

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body("000001"))

    # Assert
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    assert response.headers.get("Retry-After") is not None


async def test_post_registrations_verify_returns_503_when_limit_store_is_down(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    user_id = await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    valid_code = _read_valid_code(fake_authentication_adapter)
    rate_limit_counter_store.is_unavailable = True

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body(valid_code))

    # Assert: the group fails closed (MEMORY D-181); nothing changed.
    assert response.status_code == 503
    assert read_problem_code(response) == "service_unavailable"
    assert await _read_account_status(test_database_engine, user_id) == "registered"
    assert fake_authentication_adapter.users[user_id].is_email_confirmed is False


async def test_post_registrations_verify_logs_no_code_or_email_when_code_is_wrong(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )

    # Act: only the loggers of the app, so library debug lines do not count.
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await registration_client.post(
            VERIFY_PATH, json=_build_body(WRONG_CODE)
        )

    # Assert: no log line of the app holds the code or the email (RULES §8).
    assert response.status_code == 400
    record_texts = [
        str(value)
        for record in caplog.records
        if record.name.startswith("app")
        for value in vars(record).values()
    ]
    assert not any(WRONG_CODE in record_text for record_text in record_texts)
    assert not any("rahim" in record_text.lower() for record_text in record_texts)


async def test_post_registrations_verify_returns_429_when_many_addresses_use_one_email(
    registration_application: FastAPI,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 5 wrong codes, each from another IP address (RFC 5737), so
    # no per-IP counter comes near its limit.
    user_id = await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    for address_number in range(1, EMAIL_LIMIT + 1):
        async with _open_client_from_address(
            registration_application, f"203.0.113.{address_number}"
        ) as client:
            refused_response = await client.post(
                VERIFY_PATH, json=_build_body(WRONG_CODE)
            )
        assert refused_response.status_code == 400
    valid_code = _read_valid_code(fake_authentication_adapter)

    # Act: the right code, from a sixth address.
    async with _open_client_from_address(
        registration_application, "203.0.113.100"
    ) as client:
        response = await client.post(VERIFY_PATH, json=_build_body(valid_code))

    # Assert: refused before Supabase Auth; the row is unchanged.
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"
    assert response.headers.get("Retry-After") == _build_expected_retry_after()
    assert await _read_account_status(test_database_engine, user_id) == "registered"
    assert fake_authentication_adapter.users[user_id].is_email_confirmed is False


async def test_post_registrations_verify_returns_429_when_email_has_no_account(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    other_body = {"email": OTHER_EMAIL, "code": WRONG_CODE}
    for _ in range(EMAIL_LIMIT):
        refused_response = await registration_client.post(VERIFY_PATH, json=other_body)
        assert refused_response.status_code == 400

    # Act
    response = await registration_client.post(VERIFY_PATH, json=other_body)

    # Assert: the same answer as for an email with an account (MEMORY D-191).
    assert response.status_code == 429
    assert read_problem_code(response) == "rate_limited"


async def test_post_registrations_verify_returns_400_when_other_email_reached_limit(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: the other email uses up its limit.
    await _create_account(
        registration_application, test_database_engine, fake_authentication_adapter
    )
    other_body = {"email": OTHER_EMAIL, "code": WRONG_CODE}
    for _ in range(EMAIL_LIMIT):
        refused_response = await registration_client.post(VERIFY_PATH, json=other_body)
        assert refused_response.status_code == 400

    # Act
    response = await registration_client.post(VERIFY_PATH, json=_build_body(WRONG_CODE))

    # Assert: this email has its own counter.
    assert response.status_code == 400
    assert read_problem_code(response) == "invalid_verification_code"


async def test_post_registrations_verify_stores_hashed_email_key_when_code_is_checked(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: the app's own key, built the same way as in the app.
    rate_limit_hash_key: bytes = registration_application.state.rate_limit_ip_hash_key
    identifier = hmac.new(
        rate_limit_hash_key, f"email:{REGISTRATION_EMAIL}".encode(), hashlib.sha256
    ).hexdigest()
    window_number = int(NOW.timestamp() // EMAIL_WINDOW_SECONDS)

    # Act
    await registration_client.post(VERIFY_PATH, json=_build_body(WRONG_CODE))

    # Assert: one email counter with the exact key; no key holds the email.
    email_counter_keys = [
        key
        for key, _ in rate_limit_counter_store.calls
        if key.startswith(EMAIL_COUNTER_KEY_START)
    ]
    assert email_counter_keys == [
        f"{EMAIL_COUNTER_KEY_START}{window_number}:{identifier}"
    ]
    assert all("rahim" not in key for key, _ in rate_limit_counter_store.calls)
