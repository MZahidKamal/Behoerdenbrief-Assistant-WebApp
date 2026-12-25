"""API tests: `GET /api/v1/me` (T-091).

The real app runs with the TestDB and a fake key server. The rows hold real
encrypted values, and the app gets the same invented keys (MEMORY D-197).
Every name, email and address is invented.
"""

import re
from datetime import datetime, timedelta
from uuid import uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.billing.constants import SubscriptionStatus
from app.features.users.constants import AccountStatus
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    save_user,
)
from tests.support.database_rows import save_subscription_of_user
from tests.support.encrypted_account_rows import (
    TEST_ENCRYPTION_KEYS,
)
from tests.support.own_account_requests import (
    DOCUMENTED_OWN_ACCOUNT_FIELDS,
    OWN_ACCOUNT_ROUTE_PATH,
    request_own_account,
    save_encrypted_user,
    save_encrypted_user_for_application,
)
from tests.support.problem_details import read_problem_code

pytestmark = [allure.feature("users")]

OWN_ACCOUNT_STORY = "API_DESIGN §4.3"
ACCESS_STORY = "API_DESIGN §2.2"

CUSTOMER_NUMBER_PATTERN = re.compile(r"C-[0-9]{6}")


async def test_get_own_account_returns_decrypted_values_of_active_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWN_ACCOUNT_STORY)

    # Arrange: an active account with identity and address; the app gets the
    # keys that encrypted them.
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    email = f"own-account-{uuid4().hex}@example.test"
    user_id = await save_encrypted_user(
        test_database_engine, AccountStatus.ACTIVE, email, with_address=True
    )

    # Act
    response = await request_own_account(access_level_client, signing_key, user_id)

    # Assert: the plain values, nested as in API_DESIGN §4.3.
    assert response.status_code == 200
    body = response.json()
    assert body.get("id") == str(user_id)
    assert CUSTOMER_NUMBER_PATTERN.fullmatch(body.get("customer_number", ""))
    assert body.get("email") == email
    assert body.get("first_name") == "Rahim"
    assert body.get("last_name") == "Uddin"
    assert body.get("date_of_birth") == "1990-05-17"
    assert body.get("address") == {
        "address_line": "Musterstraße 1",
        "postal_code": "10115",
        "city": "Berlin",
    }
    assert body.get("account_status") == "active"
    assert body.get("role") == "user"
    assert body.get("is_profile_complete") is True
    assert body.get("notification_settings") == {
        "reminder_email_enabled": True,
        "reminder_push_enabled": False,
        "reminder_days_before_deadline": [7, 3, 1],
    }
    created_at = body.get("created_at")
    assert isinstance(created_at, str)
    assert datetime.fromisoformat(created_at).tzinfo is not None


async def test_get_own_account_returns_null_address_when_profile_incomplete(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWN_ACCOUNT_STORY)

    # Arrange: a verified account without an address.
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    email = f"own-account-{uuid4().hex}@example.test"
    user_id = await save_encrypted_user(
        test_database_engine, AccountStatus.VERIFIED, email, with_address=False
    )

    # Act
    response = await request_own_account(access_level_client, signing_key, user_id)

    # Assert: the User level lets it in; no address and no complete profile.
    assert response.status_code == 200
    body = response.json()
    assert body.get("address", "missing") is None
    assert body.get("is_profile_complete") is False
    assert body.get("account_status") == "verified"


async def test_get_own_account_returns_only_documented_fields(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWN_ACCOUNT_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    email = f"own-account-{uuid4().hex}@example.test"
    user_id = await save_encrypted_user(
        test_database_engine, AccountStatus.ACTIVE, email, with_address=True
    )

    # Act
    response = await request_own_account(access_level_client, signing_key, user_id)

    # Assert: exactly the fields of API_DESIGN §4.3.
    assert response.status_code == 200
    assert set(response.json()) == DOCUMENTED_OWN_ACCOUNT_FIELDS


@pytest.mark.parametrize(
    ("trial_ends_at", "expected_read_only"),
    [
        pytest.param(NOW + timedelta(microseconds=1), False, id="trial runs"),
        pytest.param(NOW, True, id="trial at its end"),
        pytest.param(None, True, id="no subscription"),
    ],
)
async def test_get_own_account_tells_whether_it_is_read_only(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    trial_ends_at: datetime | None,
    expected_read_only: bool,
) -> None:
    allure.dynamic.story(OWN_ACCOUNT_STORY)

    # Arrange
    user_id = await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.ACTIVE,
        "own-account",
    )
    if trial_ends_at is not None:
        await save_subscription_of_user(
            test_database_engine,
            user_id,
            SubscriptionStatus.TRIALING,
            None,
            current_period_end=trial_ends_at,
        )

    # Act
    response = await request_own_account(access_level_client, signing_key, user_id)

    # Assert
    assert response.status_code == 200
    assert response.json().get("is_read_only") is expected_read_only


async def test_get_own_account_without_token_returns_authentication_required(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    response = await access_level_client.get(OWN_ACCOUNT_ROUTE_PATH)

    # Assert
    assert response.status_code == 401
    assert read_problem_code(response) == "authentication_required"
    assert response.headers.get("WWW-Authenticate") == "Bearer"


async def test_get_own_account_of_deleted_account_returns_account_deleted(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.DELETED)

    # Act
    response = await request_own_account(access_level_client, signing_key, user_id)

    # Assert
    assert_problem(response, 403, "account_deleted", "Account deleted")
