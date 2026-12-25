"""API tests: an authenticated request records the last activity (T-078).

The fixtures in `tests/api/conftest.py` give the real app with all its error
handlers, a fake key server, the TestDB and a test clock that stands at
`NOW`. The routes under `/test-only` exist only in the fixture
`access_level_client` (API_DESIGN §2.5).

The tests never trust an object that the app loaded: they read the row again
with a new session (`read_last_activity`).
"""

from datetime import datetime, timedelta
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.billing.constants import SubscriptionStatus
from app.features.users.constants import AccountStatus
from tests.support.access_tokens import sign_access_token
from tests.support.authenticated_requests import (
    ACTIVE_USER_ROUTE_PATH,
    CURRENT_USER_ROUTE_PATH,
    NOW,
    PLAN_USER_ROUTE_PATH,
    build_bearer_header,
    build_claims,
    read_last_activity,
    save_user,
)
from tests.support.database_rows import save_subscription_of_user
from tests.support.mfa_factors import save_mfa_factor
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("server")]

# The start of every statement that changes an account.
USERS_UPDATE = "UPDATE users "

# The rules these tests check (RULES §10.3, MEMORY D-119).
LAST_ACTIVITY_STORY = "API_DESIGN §2.5"
TRANSACTION_STORY = "RULES §4.2"

# Stored values around the one-day limit. They are written out here and do
# not use `LAST_ACTIVITY_UPDATE_INTERVAL`, so a wrong value in the code
# cannot move the test values with it.
ONE_DAY = timedelta(days=1)
ONE_SECOND = timedelta(seconds=1)
EXACTLY_ONE_DAY_OLD = NOW - ONE_DAY
OLDER_THAN_ONE_DAY = NOW - ONE_DAY - ONE_SECOND
NEWER_THAN_ONE_DAY = NOW - ONE_DAY + ONE_SECOND

# Every access level runs `get_current_user`, so each one records the
# activity (API_DESIGN §2.2, §2.5).
parametrize_access_level_routes = pytest.mark.parametrize(
    "route_path",
    [CURRENT_USER_ROUTE_PATH, ACTIVE_USER_ROUTE_PATH, PLAN_USER_ROUTE_PATH],
    ids=["current_user", "active_user", "plan_user"],
)

# A value exactly one day old is still fresh, like a newer one (MEMORY D-179).
parametrize_fresh_values = pytest.mark.parametrize(
    "stored_last_login_at",
    [EXACTLY_ONE_DAY_OLD, NEWER_THAN_ONE_DAY],
    ids=["exactly_one_day_old", "newer_than_one_day"],
)


async def _send_request(
    client: httpx.AsyncClient,
    route_path: str,
    user_id: UUID,
    signing_key: ec.EllipticCurvePrivateKey,
) -> httpx.Response:
    # One request with a valid token for this user.
    access_token = sign_access_token(build_claims(user_id), signing_key)
    return await client.get(route_path, headers=build_bearer_header(access_token))


# --- The value is outdated: the request writes it ---------------------------


@parametrize_access_level_routes
async def test_request_sets_last_login_at_when_value_is_empty(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    route_path: str,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: an active account without any recorded activity. Plan user also
    # needs a subscription.
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)
    await save_subscription_of_user(
        test_database_engine, user_id, SubscriptionStatus.ACTIVE
    )

    # Act
    response = await _send_request(
        access_level_client, route_path, user_id, signing_key
    )

    # Assert: the value is the time of the test clock.
    assert response.status_code == 200
    last_login_at, _ = await read_last_activity(test_database_engine, user_id)
    assert last_login_at == NOW


async def test_request_sets_last_login_at_when_value_is_older_than_one_day(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the stored value is one second older than one day.
    user_id = await save_user(
        test_database_engine, AccountStatus.ACTIVE, last_login_at=OLDER_THAN_ONE_DAY
    )

    # Act
    response = await _send_request(
        access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
    )

    # Assert
    assert response.status_code == 200
    last_login_at, _ = await read_last_activity(test_database_engine, user_id)
    assert last_login_at == NOW


async def test_request_sets_last_login_at_when_account_is_verified(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the email is confirmed, but the profile is not complete yet.
    # The User level still allows it (API_DESIGN §2.2).
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)

    # Act
    response = await _send_request(
        access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
    )

    # Assert
    assert response.status_code == 200
    last_login_at, _ = await read_last_activity(test_database_engine, user_id)
    assert last_login_at == NOW


# --- The value is fresh: the request does not write -------------------------


@parametrize_fresh_values
async def test_request_keeps_last_login_at_when_value_is_not_older_than_one_day(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    stored_last_login_at: datetime,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange
    user_id = await save_user(
        test_database_engine, AccountStatus.ACTIVE, last_login_at=stored_last_login_at
    )
    _, updated_at_before = await read_last_activity(test_database_engine, user_id)

    # Act
    response = await _send_request(
        access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
    )

    # Assert: the trigger changes `updated_at` on every UPDATE, so an
    # unchanged `updated_at` shows that no row was written.
    assert response.status_code == 200
    last_login_at, updated_at_after = await read_last_activity(
        test_database_engine, user_id
    )
    assert last_login_at == stored_last_login_at
    assert updated_at_after == updated_at_before


@parametrize_fresh_values
async def test_request_sends_no_update_when_value_is_not_older_than_one_day(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    stored_last_login_at: datetime,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange
    user_id = await save_user(
        test_database_engine, AccountStatus.ACTIVE, last_login_at=stored_last_login_at
    )

    # Act: record the UPDATE statements only while the request runs.
    with record_sql_statements(test_database_engine, USERS_UPDATE) as update_statements:
        response = await _send_request(
            access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
        )

    # Assert: a fresh value costs no query at all (MEMORY D-179).
    assert response.status_code == 200
    assert update_statements == []


async def test_two_requests_send_one_update_when_value_is_empty(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.ACTIVE)

    # Act: two requests, one after the other, at the same clock time.
    with record_sql_statements(test_database_engine, USERS_UPDATE) as update_statements:
        first_response = await _send_request(
            access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
        )
        second_response = await _send_request(
            access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
        )

    # Assert: only the first request wrote (at most one write per day).
    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert len(update_statements) == 1


# --- The request fails: nothing is kept -------------------------------------


@pytest.mark.parametrize(
    ("account_status", "expected_status_code"),
    [
        (AccountStatus.REGISTERED, 401),
        (AccountStatus.DELETED, 403),
        (AccountStatus.PURGED, 403),
    ],
    ids=["registered", "deleted", "purged"],
)
async def test_request_keeps_last_login_at_when_account_is_refused(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_status: AccountStatus,
    expected_status_code: int,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the stored value is outdated, so only the refusal stops the
    # write.
    user_id = await save_user(
        test_database_engine, account_status, last_login_at=OLDER_THAN_ONE_DAY
    )

    # Act
    response = await _send_request(
        access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
    )

    # Assert
    assert response.status_code == expected_status_code
    last_login_at, _ = await read_last_activity(test_database_engine, user_id)
    assert last_login_at == OLDER_THAN_ONE_DAY


async def test_request_sends_no_update_when_second_factor_is_missing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LAST_ACTIVITY_STORY)

    # Arrange: the stored value is outdated, and the user has 2FA. The token
    # of `_send_request` is `aal1`, so only the refusal stops the write.
    user_id = await save_user(
        test_database_engine, AccountStatus.ACTIVE, last_login_at=OLDER_THAN_ONE_DAY
    )
    await save_mfa_factor(test_database_engine, user_id, "verified")

    # Act
    with record_sql_statements(test_database_engine, USERS_UPDATE) as update_statements:
        response = await _send_request(
            access_level_client, CURRENT_USER_ROUTE_PATH, user_id, signing_key
        )

    # Assert: the refusal rolls the transaction back, so the stored value
    # alone cannot show a write that came too early. The statements can.
    assert update_statements == []
    assert response.status_code == 403
    last_login_at, _ = await read_last_activity(test_database_engine, user_id)
    assert last_login_at == OLDER_THAN_ONE_DAY


async def test_request_keeps_last_login_at_when_later_check_refuses_request(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(TRANSACTION_STORY)

    # Arrange: a verified account on an Active user route. `get_current_user`
    # writes the value, then `get_active_user` answers `403
    # profile_incomplete`.
    user_id = await save_user(test_database_engine, AccountStatus.VERIFIED)

    # Act
    response = await _send_request(
        access_level_client, ACTIVE_USER_ROUTE_PATH, user_id, signing_key
    )

    # Assert: the error rolled the whole transaction back, the write too
    # (RULES §4.2, MEMORY D-179).
    assert response.status_code == 403
    last_login_at, _ = await read_last_activity(test_database_engine, user_id)
    assert last_login_at is None
