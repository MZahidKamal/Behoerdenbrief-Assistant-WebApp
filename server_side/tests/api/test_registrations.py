"""API tests: `POST /api/v1/registrations` (API_DESIGN §1.12, §4.2; T-085).

The real app runs with all its error handlers and the TestDB. Supabase Auth,
the leaked-password check and Redis are fakes, so no network is used.
Every name, date, email and password is invented.
"""

import logging
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from uuid import uuid4

import allure
import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.core.encryption import EncryptionKeys, build_identity_hash
from app.core.rate_limit import RateLimiter
from app.features.users import repository
from app.features.users.constants import AccountStatus
from app.features.users.identity_normalisation import (
    normalise_date_of_birth,
    normalise_name,
)
from app.features.users.models import User
from app.features.users.repository import NewUser, UserIdentity
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from app.main import create_app
from tests.support.authenticated_requests import NOW
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("users")]

REGISTRATION_STORY = "API_DESIGN §4.2"
FIELD_LIMITS_STORY = "API_DESIGN §1.12"
RATE_LIMIT_STORY = "SECURITY §11"

REGISTRATIONS_PATH = "/api/v1/registrations"
REGISTRATION_PASSWORD = SecretStr("an-invented-long-passphrase-2026")
LEAKED_PASSWORD = SecretStr("an-invented-leaked-passphrase-2026")

# NOW is 2026-12-05 12:00 UTC (13:00 in Berlin), so a person born on
# 2008-12-05 turns 18 today and one born on 2008-12-06 turns 18 tomorrow.
VALID_REGISTRATION_BODY: dict[str, object] = {
    "email": "rahim@example.com",
    "password": REGISTRATION_PASSWORD.get_secret_value(),
    "first_name": "Rahim",
    "last_name": "Uddin",
    "date_of_birth": "1990-05-14",
    "disclaimer_accepted": True,
    "privacy_terms_accepted": True,
}


@pytest.fixture
def fake_leaked_password_checker() -> FakeLeakedPasswordChecker:
    """Give a fake checker that knows one leaked password.

    Returns:
        The fake. A test can read `checked_password_count`.
    """
    return FakeLeakedPasswordChecker({LEAKED_PASSWORD.get_secret_value()})


@pytest.fixture
def registration_application(
    test_database_engine: AsyncEngine,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    fake_leaked_password_checker: FakeLeakedPasswordChecker,
) -> FastAPI:
    """Give the real app with the TestDB, a test clock and the fakes.

    Args:
        test_database_engine: The engine for the TestDB, with empty tables.
        rate_limit_counter_store: The counter store of the rate limiter.
        fake_authentication_adapter: Replaces Supabase Auth.
        fake_leaked_password_checker: Replaces Have I Been Pwned.

    Returns:
        The app. The keys stay the test keys from `tests/conftest.py`.
    """
    application = create_app()
    clock = ManualClock(NOW)
    application.state.clock = clock
    application.state.rate_limiter = RateLimiter(rate_limit_counter_store, clock)
    application.state.database_session_factory = create_session_factory(
        test_database_engine
    )
    application.state.authentication_adapter = fake_authentication_adapter
    application.state.leaked_password_checker = fake_leaked_password_checker
    return application


@pytest.fixture
async def registration_client(
    registration_application: FastAPI,
) -> AsyncIterator[httpx.AsyncClient]:
    """Give an HTTP client for the registration app.

    Args:
        registration_application: The app of the test.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=registration_application),
        base_url="http://test",
    ) as client:
        yield client


def _build_body(changes: dict[str, object] | None = None) -> dict[str, object]:
    return {**VALID_REGISTRATION_BODY, **(changes or {})}


def _read_problem(response: httpx.Response) -> tuple[object, object]:
    # `.get(...)`, so a missing key fails on the test's own assert.
    problem = response.json()
    return (problem.get("code"), problem.get("errors"))


async def _read_user_by_email(
    test_database_engine: AsyncEngine, email: str
) -> User | None:
    session_factory = create_session_factory(test_database_engine)
    async with session_factory() as database_session:
        return await repository.get_user_by_email(database_session, email)


async def _create_existing_account(
    application: FastAPI,
    test_database_engine: AsyncEngine,
    *,
    email: str,
    identity: UserIdentity,
    account_status: AccountStatus,
) -> None:
    # Straight through the repository, not through POST, so a fault in the
    # route cannot also build the account it is checked against (M28).
    identity_hash_key: SecretBytes = application.state.identity_hash_key
    encryption_keys: EncryptionKeys = application.state.encryption_keys
    identity_hash = build_identity_hash(
        normalise_name(identity.first_name),
        normalise_name(identity.last_name),
        normalise_date_of_birth(identity.date_of_birth),
        identity_hash_key.get_secret_value(),
    )
    new_user = NewUser(
        id=uuid4(),
        email=email,
        identity=identity,
        identity_hash=identity_hash,
        previous_user_id=None,
        account_status=account_status,
        disclaimer_accepted_at=NOW,
        privacy_terms_accepted_at=NOW,
    )
    session_factory = create_session_factory(test_database_engine)
    async with session_factory() as database_session:
        await repository.create_user(database_session, new_user, encryption_keys)
        await database_session.commit()


def _build_body_without(field_name: str) -> dict[str, object]:
    body = dict(VALID_REGISTRATION_BODY)
    del body[field_name]
    return body


def _read_field_errors(response: httpx.Response) -> list[tuple[object, object]]:
    # Each field error as (pointer, code); `.get(...)` as in `_read_problem`.
    errors = response.json().get("errors")
    assert isinstance(errors, list)
    return [(error.get("pointer"), error.get("code")) for error in errors]


async def test_post_registrations_returns_201_when_body_is_valid(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Act
    response = await registration_client.post(REGISTRATIONS_PATH, json=_build_body())

    # Assert: the answer, the row and the login (ARCHITECTURE §7.8).
    assert response.status_code == 201
    assert response.json() == {"next_step": "enter_verification_code"}
    stored_user = await _read_user_by_email(test_database_engine, "rahim@example.com")
    assert stored_user is not None
    assert stored_user.account_status == "registered"
    assert list(fake_authentication_adapter.users) == [stored_user.id]


async def test_post_registrations_stores_email_in_lowercase_when_mixed_case(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    response = await registration_client.post(
        REGISTRATIONS_PATH, json=_build_body({"email": "Rahim@Example.COM"})
    )

    # Assert: stored in lowercase (API_DESIGN §1.12, MEMORY D-174).
    assert response.status_code == 201
    stored_user = await _read_user_by_email(test_database_engine, "rahim@example.com")
    assert stored_user is not None
    assert stored_user.email == "rahim@example.com"


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        pytest.param(
            _build_body_without("email"), [("/email", "required")], id="email_missing"
        ),
        pytest.param(
            _build_body({"email": "rahim"}),
            [("/email", "invalid_format")],
            id="email_invalid",
        ),
        pytest.param(
            _build_body({"password": "a" * 11}),
            [("/password", "password_too_short")],
            id="password_too_short",
        ),
        pytest.param(
            _build_body({"privacy_terms_accepted": False}),
            [("/privacy_terms_accepted", "consent_required")],
            id="consent_missing",
        ),
        pytest.param(
            _build_body({"first_name": "Rahim2"}),
            [("/first_name", "invalid_format")],
            id="name_with_digit",
        ),
        pytest.param(
            _build_body({"referral_code": "ABC123"}),
            [("/referral_code", "invalid_format")],
            id="unknown_field",
        ),
    ],
)
async def test_post_registrations_returns_422_with_field_error_when_body_is_invalid(
    registration_client: httpx.AsyncClient,
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    response = await registration_client.post(REGISTRATIONS_PATH, json=body)

    # Assert
    assert response.status_code == 422
    assert _read_problem(response)[0] == "validation_failed"
    assert _read_field_errors(response) == expected_field_errors


async def test_post_registrations_returns_201_when_person_turns_18_today(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    response = await registration_client.post(
        REGISTRATIONS_PATH, json=_build_body({"date_of_birth": "2008-12-05"})
    )

    # Assert: the 18th birthday is today in Berlin (PRD A-01).
    assert response.status_code == 201


async def test_post_registrations_returns_422_when_person_turns_18_tomorrow(
    registration_client: httpx.AsyncClient,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    fake_leaked_password_checker: FakeLeakedPasswordChecker,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    response = await registration_client.post(
        REGISTRATIONS_PATH, json=_build_body({"date_of_birth": "2008-12-06"})
    )

    # Assert: refused before any outside call (API_DESIGN §1.12).
    assert response.status_code == 422
    assert _read_field_errors(response) == [("/date_of_birth", "minimum_age_not_met")]
    assert fake_leaked_password_checker.checked_password_count == 0
    assert fake_authentication_adapter.users == {}


async def test_post_registrations_uses_berlin_day_for_minimum_age(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: 23:30 UTC is already 00:30 on 2026-12-06 in Berlin.
    registration_application.state.clock = ManualClock(
        datetime(2026, 12, 5, 23, 30, tzinfo=UTC)
    )

    # Act
    response = await registration_client.post(
        REGISTRATIONS_PATH, json=_build_body({"date_of_birth": "2008-12-06"})
    )

    # Assert: in Berlin the person turns 18 today (MEMORY D-189).
    assert response.status_code == 201


async def test_post_registrations_returns_422_when_password_is_leaked(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Act
    response = await registration_client.post(
        REGISTRATIONS_PATH,
        json=_build_body({"password": LEAKED_PASSWORD.get_secret_value()}),
    )

    # Assert: no login and no row (SECURITY §4.1).
    assert response.status_code == 422
    assert _read_problem(response)[0] == "password_rejected"
    assert fake_authentication_adapter.users == {}
    assert await _read_user_by_email(test_database_engine, "rahim@example.com") is None


@pytest.mark.parametrize(
    ("existing_email", "existing_first_name", "existing_status", "expected_code"),
    [
        pytest.param(
            "other@example.com",
            "Rahim",
            AccountStatus.ACTIVE,
            "possible_existing_account",
            id="identity_matches",
        ),
        pytest.param(
            "other@example.com",
            "Rahim",
            AccountStatus.DELETED,
            "reactivation_available",
            id="identity_matches_deleted",
        ),
        pytest.param(
            "rahim@example.com",
            "Karim",
            AccountStatus.ACTIVE,
            "possible_existing_account",
            id="email_is_used",
        ),
    ],
)
async def test_post_registrations_returns_409_when_account_may_exist(
    registration_application: FastAPI,
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    existing_email: str,
    existing_first_name: str,
    existing_status: AccountStatus,
    expected_code: str,
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Arrange: the existing account is written by the repository (M28).
    await _create_existing_account(
        registration_application,
        test_database_engine,
        email=existing_email,
        identity=UserIdentity(
            first_name=existing_first_name,
            last_name="Uddin",
            date_of_birth=date(1990, 5, 14),
        ),
        account_status=existing_status,
    )

    # Act
    response = await registration_client.post(REGISTRATIONS_PATH, json=_build_body())

    # Assert: a general answer that shows no email (PRD A-07).
    assert response.status_code == 409
    assert _read_problem(response)[0] == expected_code
    assert "example.com" not in response.text


async def test_post_registrations_returns_409_when_name_differs_only_by_period(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Act: the same person, once with and once without the period.
    first_response = await registration_client.post(
        REGISTRATIONS_PATH, json=_build_body({"first_name": "Md. Rahim"})
    )
    second_response = await registration_client.post(
        REGISTRATIONS_PATH,
        json=_build_body({"first_name": "Md Rahim", "email": "other@example.com"}),
    )

    # Assert: one identity hash for both forms (MEMORY D-189).
    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert _read_problem(second_response)[0] == "possible_existing_account"


async def test_post_registrations_returns_503_when_authentication_is_down(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Arrange
    fake_authentication_adapter.is_unavailable = True

    # Act
    response = await registration_client.post(REGISTRATIONS_PATH, json=_build_body())

    # Assert: nothing is stored; the user can try again later (MEMORY D-187).
    assert response.status_code == 503
    assert _read_problem(response)[0] == "service_unavailable"
    assert await _read_user_by_email(test_database_engine, "rahim@example.com") is None


async def test_post_registrations_returns_429_when_limit_is_exceeded(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 10 requests with a valid body, refused by the age check, so the
    # limit is reached without writing an account (SECURITY §11).
    too_young_body = _build_body({"date_of_birth": "2008-12-06"})
    for _ in range(10):
        allowed_response = await registration_client.post(
            REGISTRATIONS_PATH, json=too_young_body
        )
        assert allowed_response.status_code == 422

    # Act
    response = await registration_client.post(REGISTRATIONS_PATH, json=_build_body())

    # Assert
    assert response.status_code == 429
    assert _read_problem(response)[0] == "rate_limited"
    assert response.headers.get("Retry-After") is not None


async def test_post_registrations_counts_request_when_body_is_invalid(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange: 10 bodies without any field.
    for _ in range(10):
        invalid_response = await registration_client.post(REGISTRATIONS_PATH, json={})
        assert invalid_response.status_code == 422

    # Act: a valid body after them.
    response = await registration_client.post(REGISTRATIONS_PATH, json=_build_body())

    # Assert: the invalid requests were counted too (SECURITY §11).
    assert response.status_code == 429


async def test_post_registrations_returns_503_when_rate_limit_store_is_down(
    registration_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    rate_limit_counter_store.is_unavailable = True

    # Act
    response = await registration_client.post(REGISTRATIONS_PATH, json=_build_body())

    # Assert: the authentication group fails closed (MEMORY D-181).
    assert response.status_code == 503
    assert _read_problem(response)[0] == "service_unavailable"
    assert await _read_user_by_email(test_database_engine, "rahim@example.com") is None


async def test_post_registrations_omits_password_when_body_is_invalid(
    registration_client: httpx.AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(REGISTRATION_STORY)

    # Arrange: a valid password next to an invalid name.
    password_text = REGISTRATION_PASSWORD.get_secret_value()

    # Act
    with caplog.at_level(logging.DEBUG):
        response = await registration_client.post(
            REGISTRATIONS_PATH, json=_build_body({"first_name": "Rahim2"})
        )

    # Assert: the 422 answer and the log lines never hold the password
    # (RULES §7, §8).
    assert response.status_code == 422
    assert password_text not in response.text
    record_texts = [
        str(value) for record in caplog.records for value in vars(record).values()
    ]
    assert not any(password_text in record_text for record_text in record_texts)


async def test_post_registrations_returns_422_when_date_of_birth_is_in_future(
    registration_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Act
    response = await registration_client.post(
        REGISTRATIONS_PATH, json=_build_body({"date_of_birth": "9999-12-31"})
    )

    # Assert: a 422 field error, never a 500 (API_DESIGN §1.12).
    assert response.status_code == 422
    assert _read_field_errors(response) == [("/date_of_birth", "minimum_age_not_met")]
