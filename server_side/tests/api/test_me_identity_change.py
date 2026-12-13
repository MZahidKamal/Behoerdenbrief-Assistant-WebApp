"""API tests: `PATCH /api/v1/me` for the name and the date of birth (T-092).

The real app runs with the TestDB and a fake key server, like the T-091 tests.
The rows hold real encrypted values. Every name and email is invented.
"""

from datetime import date
from uuid import UUID, uuid4

import allure
import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from pydantic import SecretBytes
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.repository import UserIdentity
from tests.support.authenticated_requests import save_user
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.identity_hashes import build_expected_identity_hash
from tests.support.own_account_requests import (
    DOCUMENTED_OWN_ACCOUNT_FIELDS,
    OWN_ACCOUNT_ROUTE_PATH,
    request_own_account,
    request_own_account_change,
    save_encrypted_user,
)
from tests.support.problem_details import read_field_errors, read_problem_code

pytestmark = [allure.feature("users")]

IDENTITY_CHANGE_STORY = "API_DESIGN §4.3"

STORED_DATE_OF_BIRTH = date(1990, 5, 14)


def _build_unique_last_name() -> str:
    # Only the Latin letters a–p, so the name passes the schema, is its own
    # normalised form, and no two tests or runs share an identity hash.
    return "".join(chr(ord("a") + int(digit, 16)) for digit in uuid4().hex[:12])


def _expected_hash(application: FastAPI, first_name: str, last_name: str) -> str:
    # The app's own key; the parts are already normalised by hand.
    identity_hash_key: SecretBytes = application.state.identity_hash_key
    return build_expected_identity_hash(
        first_name, last_name, "1990-05-14", identity_hash_key.get_secret_value()
    )


async def _save_account(
    application: FastAPI,
    test_database_engine: AsyncEngine,
    first_name: str,
    last_name: str,
) -> UUID:
    # `first_name` is plain ASCII, so its lower case is its normalised form.
    return await save_encrypted_user(
        test_database_engine,
        AccountStatus.ACTIVE,
        f"identity-change-{uuid4().hex}@example.test",
        with_address=True,
        identity=UserIdentity(
            first_name=first_name,
            last_name=last_name,
            date_of_birth=STORED_DATE_OF_BIRTH,
        ),
        identity_hash=_expected_hash(application, first_name.lower(), last_name),
    )


async def _read_stored_hash(
    test_database_engine: AsyncEngine, user_id: UUID
) -> str | None:
    async with create_session_factory(test_database_engine)() as database_session:
        return await database_session.scalar(
            select(User.identity_hash).where(User.id == user_id)
        )


async def test_patch_own_account_returns_200_with_new_first_name(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange: the route decrypts with the same invented keys.
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"first_name": "Karim"}
    )

    # Assert: the new first name; the fields that were not sent stay.
    assert response.status_code == 200
    body = response.json()
    assert set(body) == DOCUMENTED_OWN_ACCOUNT_FIELDS
    assert body.get("first_name") == "Karim"
    assert body.get("last_name") == last_name
    assert body.get("date_of_birth") == "1990-05-14"


async def test_patch_own_account_stores_hash_of_new_identity(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"first_name": "Karim"}
    )

    # Assert: the row holds the new hash, and `GET /me` decrypts the new name.
    assert response.status_code == 200
    assert await _read_stored_hash(test_database_engine, user_id) == _expected_hash(
        access_level_application, "karim", last_name
    )
    own_account = await request_own_account(access_level_client, signing_key, user_id)
    assert own_account.json().get("first_name") == "Karim"


async def test_patch_own_account_returns_409_when_other_account_has_identity(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange: another account already holds the new identity.
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    await _save_account(
        access_level_application, test_database_engine, "Karim", last_name
    )
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"first_name": "Karim"}
    )

    # Assert: refused, and the row keeps its old hash.
    assert response.status_code == 409
    assert read_problem_code(response) == "possible_existing_account"
    assert await _read_stored_hash(test_database_engine, user_id) == _expected_hash(
        access_level_application, "rahim", last_name
    )


async def test_patch_own_account_returns_200_when_only_spelling_changes(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act: the same identity hash, only the spelling differs.
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"first_name": "RAHIM"}
    )

    # Assert
    assert response.status_code == 200
    assert response.json().get("first_name") == "RAHIM"


async def test_patch_own_account_returns_422_when_field_is_null(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"first_name": None}
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/first_name", "invalid_format")]


async def test_patch_own_account_returns_409_before_address_is_written(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    await _save_account(
        access_level_application, test_database_engine, "Karim", last_name
    )
    user_id = await save_encrypted_user(
        test_database_engine,
        AccountStatus.VERIFIED,
        f"identity-change-{uuid4().hex}@example.test",
        with_address=False,
        identity=UserIdentity(
            first_name="Rahim",
            last_name=last_name,
            date_of_birth=STORED_DATE_OF_BIRTH,
        ),
        identity_hash=_expected_hash(access_level_application, "rahim", last_name),
    )

    # Act
    response = await request_own_account_change(
        access_level_client,
        signing_key,
        user_id,
        {
            "first_name": "Karim",
            "address_line": "Musterstraße 1",
            "postal_code": "60311",
            "city": "Frankfurt am Main",
        },
    )

    # Assert
    assert response.status_code == 409
    assert read_problem_code(response) == "possible_existing_account"
    async with create_session_factory(test_database_engine)() as database_session:
        stored_user = await database_session.scalar(
            select(User).where(User.id == user_id)
        )
    assert stored_user is not None
    assert stored_user.account_status == AccountStatus.VERIFIED
    assert stored_user.address_line_encrypted is None


async def test_patch_own_account_returns_200_when_person_turns_18_today(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act: the app clock is `NOW`, 2026-12-05 in Berlin.
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"date_of_birth": "2008-12-05"}
    )

    # Assert
    assert response.status_code == 200
    assert response.json().get("date_of_birth") == "2008-12-05"


async def test_patch_own_account_returns_422_when_person_is_under_18(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act: one day too young on 2026-12-05 in Berlin.
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"date_of_birth": "2008-12-06"}
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/date_of_birth", "minimum_age_not_met")]


async def test_patch_own_account_returns_422_when_name_has_digit(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"last_name": "Uddin1"}
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/last_name", "invalid_format")]


async def test_patch_own_account_keeps_identity_when_body_is_empty(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {}
    )

    # Assert
    assert response.status_code == 200
    assert await _read_stored_hash(test_database_engine, user_id) == _expected_hash(
        access_level_application, "rahim", last_name
    )


async def test_patch_own_account_without_token_returns_authentication_required(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Act
    response = await access_level_client.patch(
        OWN_ACCOUNT_ROUTE_PATH, json={"first_name": "Karim"}
    )

    # Assert
    assert response.status_code == 401
    assert read_problem_code(response) == "authentication_required"


async def test_patch_own_account_of_deleted_account_returns_account_deleted(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    user_id = await save_user(test_database_engine, AccountStatus.DELETED)

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"first_name": "Karim"}
    )

    # Assert
    assert read_problem_code(response) == "account_deleted"


async def test_patch_own_account_returns_200_with_new_last_name(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(IDENTITY_CHANGE_STORY)

    # Arrange
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    last_name = _build_unique_last_name()
    user_id = await _save_account(
        access_level_application, test_database_engine, "Rahim", last_name
    )
    new_last_name = _build_unique_last_name()

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"last_name": new_last_name}
    )

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body.get("last_name") == new_last_name
    assert body.get("first_name") == "Rahim"
