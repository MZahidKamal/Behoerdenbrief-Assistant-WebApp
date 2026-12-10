"""API tests: a login session of 30 days or more is refused (T-393).

The fixtures in `tests/api/conftest.py` give the real app with all its error
handlers, a fake key server, the TestDB and a fake authentication adapter. The
test clock stands at `NOW`. The routes under `/test-only` exist only in the
fixture `access_level_client` (SECURITY §4.2, API_DESIGN §2.2).

The session start is the smallest `amr` time of the token (MEMORY D-172). The
tests write the limits out and do not use `USER_SESSION_LIFETIME`, so a wrong
value in the code cannot move the test values with it.
"""

import logging
from datetime import datetime, timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import AccountStatus
from app.integrations.authentication.base import SessionRevocationScope
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    CURRENT_USER_ROUTE_PATH,
    NOW,
    TEST_SESSION_ID,
    assert_problem,
    build_bearer_header,
    build_claims,
    save_user,
)
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3, MEMORY D-119).
SESSION_LIMIT_STORY = "SECURITY §4.2"
LOGGING_STORY = "SECURITY §15"
RATE_LIMIT_STORY = "SECURITY §11"

DEPENDENCIES_LOGGER_NAME = "app.core.dependencies"

# The limit and the times around it, written out here.
THIRTY_DAYS = timedelta(days=30)
ONE_HOUR = timedelta(hours=1)
ONE_MINUTE = timedelta(minutes=1)
ONE_SECOND = timedelta(seconds=1)


def _sign_token(
    user_id: UUID,
    signing_key: ec.EllipticCurvePrivateKey,
    authentications: list[tuple[str, datetime]],
) -> str:
    # A valid token whose `amr` entries are exactly these (method, time) pairs.
    claims = build_claims(user_id)
    claims["amr"] = [
        {"method": method, "timestamp": int(authenticated_at.timestamp())}
        for method, authenticated_at in authentications
    ]
    return sign_access_token(claims, signing_key)


def _sign_token_for_session_age(
    user_id: UUID,
    signing_key: ec.EllipticCurvePrivateKey,
    session_age: timedelta,
) -> str:
    # A valid token of a session that started `session_age` before `NOW`.
    return _sign_token(user_id, signing_key, [("password", NOW - session_age)])


# --- The limit: one second before, at and after 30 days ----------------------


async def test_request_passes_when_session_started_one_second_before_thirty_days(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(SESSION_LIMIT_STORY)

    # Arrange: the session is one second younger than 30 days.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = _sign_token_for_session_age(
        user_id, signing_key, THIRTY_DAYS - ONE_SECOND
    )

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: the request passes and no session is ended.
    assert response.status_code == 200
    assert fake_authentication_adapter.revoked_sessions == []


@pytest.mark.parametrize(
    "session_age",
    [THIRTY_DAYS, THIRTY_DAYS + ONE_SECOND],
    ids=["exactly_thirty_days", "older_than_thirty_days"],
)
async def test_request_gets_session_expired_when_session_is_thirty_days_old_or_more(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    session_age: timedelta,
) -> None:
    allure.dynamic.story(SESSION_LIMIT_STORY)

    # Arrange: an active account, so a missing check would answer 200.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = _sign_token_for_session_age(user_id, signing_key, session_age)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: `401 session_expired` with the login challenge (MEMORY D-177).
    assert_problem(response, 401, "session_expired", "Session expired")
    assert response.headers.get("www-authenticate") == "Bearer"


async def test_request_gets_session_expired_when_oldest_amr_entry_is_thirty_days_old(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SESSION_LIMIT_STORY)

    # Arrange: the password login is older than 30 days, and a newer TOTP step
    # came a minute ago. The smallest time is the session start (MEMORY D-172).
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = _sign_token(
        user_id,
        signing_key,
        [
            ("password", NOW - THIRTY_DAYS - ONE_HOUR),
            ("totp", NOW - ONE_MINUTE),
        ],
    )

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert
    assert_problem(response, 401, "session_expired", "Session expired")


# --- The Supabase session is ended -------------------------------------------


async def test_request_revokes_current_session_when_session_is_expired(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
) -> None:
    allure.dynamic.story(SESSION_LIMIT_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = _sign_token_for_session_age(
        user_id, signing_key, THIRTY_DAYS + ONE_SECOND
    )

    # Act
    await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: only this session ends, with the token of the request.
    assert fake_authentication_adapter.revoked_sessions == [
        (access_token, SessionRevocationScope.CURRENT_SESSION)
    ]


async def test_request_gets_session_expired_when_revoking_session_fails(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    fake_authentication_adapter: FakeAuthenticationAdapter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SESSION_LIMIT_STORY)

    # Arrange: Supabase cannot be reached.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = _sign_token_for_session_age(
        user_id, signing_key, THIRTY_DAYS + ONE_SECOND
    )
    fake_authentication_adapter.is_unavailable = True
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: the request is still refused, with one WARNING that has only
    # the error type (MEMORY D-184).
    assert_problem(response, 401, "session_expired", "Session expired")
    warning_messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == DEPENDENCIES_LOGGER_NAME and record.levelno == logging.WARNING
    ]
    assert warning_messages == [
        "The expired session could not be revoked "
        "(AuthenticationServiceUnavailableError)"
    ]
    assert access_token not in caplog.text


# --- The order of the checks -------------------------------------------------


async def test_request_gets_session_expired_when_expired_session_has_deleted_account(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SESSION_LIMIT_STORY)

    # Arrange: the account is deleted, and the session is also too old.
    user_id = await save_user(test_database_engine, AccountStatus.DELETED)
    access_token = _sign_token_for_session_age(
        user_id, signing_key, THIRTY_DAYS + ONE_SECOND
    )

    # Act
    response = await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: the session check runs first, before the account is loaded
    # (MEMORY D-184).
    assert_problem(response, 401, "session_expired", "Session expired")


async def test_request_counts_user_limit_before_session_check_when_session_expired(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    rate_limit_counter_store: InMemoryRateLimitCounterStore,
) -> None:
    allure.dynamic.story(RATE_LIMIT_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = _sign_token_for_session_age(
        user_id, signing_key, THIRTY_DAYS + ONE_SECOND
    )

    # Act
    await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: the refused request is counted for the user, so one user cannot
    # call Supabase without limit with old tokens (SECURITY §11).
    window_number = int(NOW.timestamp() // 60)
    expected_key = f"rate_limit:general_user:{window_number}:{user_id}"
    assert rate_limit_counter_store.counters.get(expected_key) == 1


# --- Logging -----------------------------------------------------------------


async def test_request_logs_reason_without_ids_when_session_is_expired(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    access_token = _sign_token_for_session_age(
        user_id, signing_key, THIRTY_DAYS + ONE_SECOND
    )
    caplog.set_level(logging.INFO, logger=DEPENDENCIES_LOGGER_NAME)

    # Act
    await access_level_client.get(
        CURRENT_USER_ROUTE_PATH, headers=build_bearer_header(access_token)
    )

    # Assert: exactly one INFO line with the fixed reason (MEMORY D-184).
    refused_records = [
        record for record in caplog.records if record.name == DEPENDENCIES_LOGGER_NAME
    ]
    assert [(record.levelno, record.getMessage()) for record in refused_records] == [
        (logging.INFO, "The request was refused (The session is older than 30 days.)")
    ]
    # No user id, no session id and no token in any log line (RULES §8).
    assert str(user_id) not in caplog.text
    assert TEST_SESSION_ID not in caplog.text
    assert access_token not in caplog.text
