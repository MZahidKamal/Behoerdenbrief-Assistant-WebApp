"""API tests of the reference numbers of the own account (API_DESIGN §4.3)."""

from collections.abc import AsyncIterator, Mapping
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus
from tests.factories.authorities import build_authority
from tests.support.authenticated_requests import assert_problem
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.own_account_requests import (
    build_fresh_login_header,
    save_encrypted_user,
)
from tests.support.problem_details import read_field_errors
from tests.support.reference_number_rows import (
    build_reference_number_with_encrypted_value,
)

pytestmark = [allure.feature("users")]

REFERENCE_NUMBER_STORY = "API_DESIGN §4.3"
ACCESS_STORY = "API_DESIGN §2.2"
REFERENCE_NUMBERS_ROUTE_PATH = "/api/v1/me/reference-numbers"
TOO_LONG_VALUE = "A" * 51
REFERENCE_FIELD_NAMES = ["reference_label", "reference_number"]


@pytest.fixture
async def server_error_client(
    access_level_application: FastAPI,
) -> AsyncIterator[httpx.AsyncClient]:
    """Build a client that gets a 500 answer instead of the app error.

    Args:
        access_level_application: The app under test.

    Yields:
        A client that talks to the app in memory.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=access_level_application, raise_app_exceptions=False
        ),
        base_url="http://test",
    ) as client:
        yield client


async def test_list_reference_numbers_sorts_items_and_keeps_inactive_authority(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: "Straße" and "STRASSE" are equal after casefold, so the lower
    # authority id comes first; the inactive "beta" authority is listed too.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    name_suffix = uuid4().hex
    lower_authority_id, higher_authority_id = sorted([uuid4(), uuid4()])
    inactive_authority_id = uuid4()
    await _save_rows(
        test_database_engine,
        build_authority(
            id=lower_authority_id, display_name=f"Straße Amt {name_suffix}"
        ),
        build_authority(
            id=higher_authority_id, display_name=f"STRASSE Amt {name_suffix}"
        ),
        build_authority(
            id=inactive_authority_id,
            display_name=f"beta Amt {name_suffix}",
            is_active=False,
        ),
    )
    await _save_rows(
        test_database_engine,
        *(
            build_reference_number_with_encrypted_value(
                user_id, authority_id, "A123456789", TEST_ENCRYPTION_KEYS
            )
            for authority_id in (
                higher_authority_id,
                inactive_authority_id,
                lower_authority_id,
            )
        ),
    )

    # Act
    response = await _get_reference_numbers(access_level_client, signing_key, user_id)

    # Assert
    assert response.status_code == 200
    items = response.json().get("items", [])
    assert [item.get("authority", {}).get("id") for item in items] == [
        str(inactive_authority_id),
        str(lower_authority_id),
        str(higher_authority_id),
    ]
    assert [item.get("reference_number") for item in items] == ["A123456789"] * 3


async def test_list_reference_numbers_returns_empty_items_for_new_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: a verified account may read its numbers too (access level User).
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.VERIFIED
    )

    # Act
    response = await _get_reference_numbers(access_level_client, signing_key, user_id)

    # Assert
    assert response.status_code == 200
    assert response.json() == {"items": []}


async def test_list_reference_numbers_returns_401_for_registered_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.REGISTERED
    )

    # Act
    response = await _get_reference_numbers(access_level_client, signing_key, user_id)

    # Assert: the unchanged rule of API_DESIGN §2.2 for every User route.
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")


async def test_list_reference_numbers_returns_401_without_token(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    response = await access_level_client.get(REFERENCE_NUMBERS_ROUTE_PATH)

    # Assert
    assert response.status_code == 401
    assert response.json().get("code") == "authentication_required"


async def test_create_reference_number_returns_201_with_plain_number(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: spaces around the values, which the schema trims.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, authority_display_name = await _save_authority(test_database_engine)
    request_body = _build_request_body(
        authority_id,
        reference_label="  Versichertennummer  ",
        reference_number="  A123456789  ",
    )

    # Act
    response = await _post_reference_number(
        server_error_client, signing_key, user_id, request_body
    )

    # Assert: the trimmed plain values; a new read decrypts the same number.
    assert response.status_code == 201
    body = response.json()
    assert body.get("authority") == {
        "id": str(authority_id),
        "display_name": authority_display_name,
    }
    assert body.get("reference_label") == "Versichertennummer"
    assert body.get("reference_number") == "A123456789"
    list_response = await _get_reference_numbers(
        server_error_client, signing_key, user_id
    )
    assert list_response.status_code == 200
    assert list_response.json().get("items") == [body]


async def test_create_reference_number_returns_409_for_same_authority(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the user has a number for this authority already.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, _ = await _save_authority(test_database_engine)
    first_response = await _post_reference_number(
        server_error_client, signing_key, user_id, _build_request_body(authority_id)
    )
    assert first_response.status_code == 201
    request_body = _build_request_body(authority_id, reference_number="B987654321")

    # Act
    response = await _post_reference_number(
        server_error_client, signing_key, user_id, request_body
    )

    # Assert
    assert_problem(response, 409, "reference_number_exists", "Reference number exists")


async def test_create_reference_number_returns_422_for_inactive_authority(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, _ = await _save_authority(test_database_engine, is_active=False)
    request_body = _build_request_body(authority_id)

    # Act
    response = await _post_reference_number(
        access_level_client, signing_key, user_id, request_body
    )

    # Assert
    assert_problem(response, 422, "authority_not_found", "Authority not found")


async def test_create_reference_number_returns_422_for_unknown_authority(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = _build_request_body(uuid4())

    # Act
    response = await _post_reference_number(
        access_level_client, signing_key, user_id, request_body
    )

    # Assert
    assert_problem(response, 422, "authority_not_found", "Authority not found")


async def test_create_reference_number_returns_422_for_unknown_field(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = _build_request_body(uuid4(), note="x")

    # Act
    response = await _post_reference_number(
        access_level_client, signing_key, user_id, request_body
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"


@pytest.mark.parametrize("field_name", REFERENCE_FIELD_NAMES)
async def test_create_reference_number_returns_422_for_too_long_value(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    field_name: str,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: 51 characters, one more than the limit of 50.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = _build_request_body(uuid4(), **{field_name: TOO_LONG_VALUE})

    # Act
    response = await _post_reference_number(
        access_level_client, signing_key, user_id, request_body
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"


@pytest.mark.parametrize("field_name", REFERENCE_FIELD_NAMES)
async def test_create_reference_number_returns_422_for_whitespace_value(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    field_name: str,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: only spaces, which are empty after trimming.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = _build_request_body(uuid4(), **{field_name: "   "})

    # Act
    response = await _post_reference_number(
        access_level_client, signing_key, user_id, request_body
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"


async def test_create_reference_number_returns_401_for_registered_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.REGISTERED
    )
    request_body = _build_request_body(uuid4())

    # Act
    response = await _post_reference_number(
        access_level_client, signing_key, user_id, request_body
    )

    # Assert: the unchanged rule of API_DESIGN §2.2 for every User route.
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")


async def test_create_reference_number_returns_401_without_token(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    response = await access_level_client.post(
        REFERENCE_NUMBERS_ROUTE_PATH, json=_build_request_body(uuid4())
    )

    # Assert
    assert response.status_code == 401
    assert response.json().get("code") == "authentication_required"


async def test_change_reference_number_returns_200_with_new_values(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: spaces around the values, which the schema trims.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, authority_display_name = await _save_authority(test_database_engine)
    reference_number_id = await _save_reference_number(
        test_database_engine, user_id, authority_id
    )
    request_body = {
        "reference_label": "  Mitgliedsnummer  ",
        "reference_number": "  B987654321  ",
    }

    # Act
    response = await _patch_reference_number(
        server_error_client, signing_key, user_id, reference_number_id, request_body
    )

    # Assert: the trimmed new values; a new read decrypts the same number.
    assert response.status_code == 200
    body = response.json()
    assert body.get("id") == str(reference_number_id)
    assert body.get("authority") == {
        "id": str(authority_id),
        "display_name": authority_display_name,
    }
    assert body.get("reference_label") == "Mitgliedsnummer"
    assert body.get("reference_number") == "B987654321"
    list_response = await _get_reference_numbers(
        server_error_client, signing_key, user_id
    )
    assert list_response.status_code == 200
    assert list_response.json().get("items") == [body]


async def test_change_reference_number_returns_200_for_empty_body(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the stored number, read before the change.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, _ = await _save_authority(test_database_engine)
    reference_number_id = await _save_reference_number(
        test_database_engine, user_id, authority_id
    )
    list_response = await _get_reference_numbers(
        access_level_client, signing_key, user_id
    )

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, reference_number_id, {}
    )

    # Assert: the stored number, unchanged, with the same time.
    assert response.status_code == 200
    assert list_response.json().get("items") == [response.json()]


async def test_change_reference_number_returns_200_for_inactive_authority(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: only the label, so the stored number is not encrypted again.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, authority_display_name = await _save_authority(
        test_database_engine, is_active=False
    )
    reference_number_id = await _save_reference_number(
        test_database_engine, user_id, authority_id
    )
    request_body = {"reference_label": "Mitgliedsnummer"}

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, reference_number_id, request_body
    )

    # Assert
    assert response.status_code == 200
    body = response.json()
    assert body.get("authority") == {
        "id": str(authority_id),
        "display_name": authority_display_name,
    }
    assert body.get("reference_label") == "Mitgliedsnummer"


async def test_change_reference_number_returns_404_for_other_users_number(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the number belongs to the owner.
    owner_user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    other_user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, _ = await _save_authority(test_database_engine)
    reference_number_id = await _save_reference_number(
        test_database_engine, owner_user_id, authority_id
    )
    request_body = {"reference_number": "B987654321"}

    # Act: the other user tries to change it.
    response = await _patch_reference_number(
        access_level_client,
        signing_key,
        other_user_id,
        reference_number_id,
        request_body,
    )

    # Assert: the same 404 as an unknown id; the owner still has the old number.
    assert_problem(response, 404, "not_found", "Reference number not found")
    list_response = await _get_reference_numbers(
        access_level_client, signing_key, owner_user_id
    )
    assert list_response.status_code == 200
    owner_items = list_response.json().get("items")
    assert len(owner_items) == 1
    assert owner_items[0].get("id") == str(reference_number_id)
    assert owner_items[0].get("reference_number") == "A123456789"


async def test_change_reference_number_returns_404_for_unknown_id(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: an id that no number has.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = {"reference_label": "Mitgliedsnummer"}

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, uuid4(), request_body
    )

    # Assert
    assert_problem(response, 404, "not_found", "Reference number not found")


@pytest.mark.parametrize("field_name", REFERENCE_FIELD_NAMES)
async def test_change_reference_number_returns_422_for_null_value(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    field_name: str,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: a sent null is refused, not taken as a missing field.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = {field_name: None}

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, uuid4(), request_body
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(f"/{field_name}", "invalid_format")]


@pytest.mark.parametrize("field_name", REFERENCE_FIELD_NAMES)
async def test_change_reference_number_returns_422_for_too_long_value(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    field_name: str,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = {field_name: TOO_LONG_VALUE}

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, uuid4(), request_body
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"


@pytest.mark.parametrize("field_name", REFERENCE_FIELD_NAMES)
async def test_change_reference_number_returns_422_for_whitespace_value(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    field_name: str,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: only spaces, which are empty after trimming.
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = {field_name: "   "}

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, uuid4(), request_body
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"


async def test_change_reference_number_returns_422_for_unknown_field(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    request_body = {"note": "x"}

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, uuid4(), request_body
    )

    # Assert
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"


async def test_change_reference_number_returns_401_for_registered_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.REGISTERED
    )
    request_body = {"reference_label": "Mitgliedsnummer"}

    # Act
    response = await _patch_reference_number(
        access_level_client, signing_key, user_id, uuid4(), request_body
    )

    # Assert
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")


async def test_change_reference_number_returns_401_without_token(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    response = await access_level_client.patch(
        f"{REFERENCE_NUMBERS_ROUTE_PATH}/{uuid4()}",
        json={"reference_label": "Mitgliedsnummer"},
    )

    # Assert
    assert response.status_code == 401
    assert response.json().get("code") == "authentication_required"


async def test_delete_reference_number_returns_204_and_removes_number(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, _ = await _save_authority(test_database_engine)
    reference_number_id = await _save_reference_number(
        test_database_engine, user_id, authority_id
    )

    # Act
    response = await _delete_reference_number(
        access_level_client, signing_key, user_id, reference_number_id
    )

    # Assert: no body; a new read no longer lists the number.
    assert response.status_code == 204
    assert response.content == b""
    list_response = await _get_reference_numbers(
        access_level_client, signing_key, user_id
    )
    assert list_response.status_code == 200
    assert list_response.json().get("items") == []


async def test_delete_reference_number_returns_204_for_inactive_authority(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, _ = await _save_authority(test_database_engine, is_active=False)
    reference_number_id = await _save_reference_number(
        test_database_engine, user_id, authority_id
    )

    # Act
    response = await _delete_reference_number(
        access_level_client, signing_key, user_id, reference_number_id
    )

    # Assert
    assert response.status_code == 204


async def test_delete_reference_number_returns_404_for_other_users_number(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange: the number belongs to the owner.
    owner_user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    other_user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )
    authority_id, _ = await _save_authority(test_database_engine)
    reference_number_id = await _save_reference_number(
        test_database_engine, owner_user_id, authority_id
    )

    # Act: the other user tries to delete it.
    response = await _delete_reference_number(
        access_level_client, signing_key, other_user_id, reference_number_id
    )

    # Assert: the same 404 as an unknown id; the owner still has the number.
    assert_problem(response, 404, "not_found", "Reference number not found")
    list_response = await _get_reference_numbers(
        access_level_client, signing_key, owner_user_id
    )
    assert list_response.status_code == 200
    owner_items = list_response.json().get("items")
    assert len(owner_items) == 1
    assert owner_items[0].get("id") == str(reference_number_id)


async def test_delete_reference_number_returns_404_for_unknown_id(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.ACTIVE
    )

    # Act
    response = await _delete_reference_number(
        access_level_client, signing_key, user_id, uuid4()
    )

    # Assert
    assert_problem(response, 404, "not_found", "Reference number not found")


async def test_delete_reference_number_returns_401_for_registered_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(REFERENCE_NUMBER_STORY)

    # Arrange
    user_id = await _save_user(
        access_level_application, test_database_engine, AccountStatus.REGISTERED
    )

    # Act
    response = await _delete_reference_number(
        access_level_client, signing_key, user_id, uuid4()
    )

    # Assert
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")


async def test_delete_reference_number_returns_401_without_token(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    response = await access_level_client.delete(
        f"{REFERENCE_NUMBERS_ROUTE_PATH}/{uuid4()}"
    )

    # Assert
    assert response.status_code == 401
    assert response.json().get("code") == "authentication_required"


async def _save_user(
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    account_status: AccountStatus,
) -> UUID:
    # The app gets the keys that encrypt the rows of these tests.
    access_level_application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    return await save_encrypted_user(
        test_database_engine,
        account_status,
        f"reference-numbers-{uuid4().hex}@example.test",
        with_address=account_status == AccountStatus.ACTIVE,
    )


async def _save_authority(
    test_database_engine: AsyncEngine, *, is_active: bool = True
) -> tuple[UUID, str]:
    authority_id = uuid4()
    display_name = f"Test Authority {uuid4().hex}"
    await _save_rows(
        test_database_engine,
        build_authority(
            id=authority_id, display_name=display_name, is_active=is_active
        ),
    )
    return authority_id, display_name


async def _save_rows(test_database_engine: AsyncEngine, *rows: object) -> None:
    async with create_session_factory(test_database_engine)() as database_session:
        database_session.add_all(rows)
        await database_session.commit()


async def _get_reference_numbers(
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    user_id: UUID,
) -> httpx.Response:
    return await access_level_client.get(
        REFERENCE_NUMBERS_ROUTE_PATH,
        headers=build_fresh_login_header(signing_key, user_id),
    )


async def _post_reference_number(
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    user_id: UUID,
    request_body: dict[str, str],
) -> httpx.Response:
    return await access_level_client.post(
        REFERENCE_NUMBERS_ROUTE_PATH,
        json=request_body,
        headers=build_fresh_login_header(signing_key, user_id),
    )


def _build_request_body(authority_id: UUID, **changed_fields: str) -> dict[str, str]:
    return {
        "authority_id": str(authority_id),
        "reference_label": "Versichertennummer",
        "reference_number": "A123456789",
    } | changed_fields


async def _save_reference_number(
    test_database_engine: AsyncEngine, user_id: UUID, authority_id: UUID
) -> UUID:
    reference_number_row = build_reference_number_with_encrypted_value(
        user_id, authority_id, "A123456789", TEST_ENCRYPTION_KEYS
    )
    await _save_rows(test_database_engine, reference_number_row)
    return reference_number_row.id


async def _patch_reference_number(
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    user_id: UUID,
    reference_number_id: UUID,
    request_body: Mapping[str, object],
) -> httpx.Response:
    return await access_level_client.patch(
        f"{REFERENCE_NUMBERS_ROUTE_PATH}/{reference_number_id}",
        json=request_body,
        headers=build_fresh_login_header(signing_key, user_id),
    )


async def _delete_reference_number(
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    user_id: UUID,
    reference_number_id: UUID,
) -> httpx.Response:
    return await access_level_client.delete(
        f"{REFERENCE_NUMBERS_ROUTE_PATH}/{reference_number_id}",
        headers=build_fresh_login_header(signing_key, user_id),
    )
