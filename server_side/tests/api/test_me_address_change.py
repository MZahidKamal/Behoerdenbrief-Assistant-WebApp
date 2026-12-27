"""API tests: `PATCH /api/v1/me` for the address and profile completion (T-093).

The real app runs with the TestDB, the test clock at `NOW` and a fake key
server, like the T-092 tests. Every address and email is invented.
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from tests.support.authenticated_requests import NOW
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.own_account_requests import (
    request_own_account,
    request_own_account_change,
    save_encrypted_user,
)
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("users")]

ADDRESS_CHANGE_STORY = "API_DESIGN §4.3"
NEW_ADDRESS_BODY: dict[str, object] = {
    "address_line": "Musterstraße 1",
    "postal_code": "60311",
    "city": "Frankfurt am Main",
}
OLDER_COMPLETED_AT = datetime(2026, 2, 1, tzinfo=UTC)


async def _save_address_account(
    application: FastAPI,
    test_database_engine: AsyncEngine,
    account_status: AccountStatus,
    profile_completed_at: datetime | None = None,
) -> UUID:
    application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    return await save_encrypted_user(
        test_database_engine,
        account_status,
        f"address-change-{uuid4().hex}@example.test",
        with_address=account_status == AccountStatus.ACTIVE,
        profile_completed_at=profile_completed_at,
    )


async def _read_stored_user(
    test_database_engine: AsyncEngine, user_id: UUID
) -> User | None:
    async with create_session_factory(test_database_engine)() as database_session:
        return await database_session.scalar(select(User).where(User.id == user_id))


async def test_patch_own_account_completes_profile_of_verified_account(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADDRESS_CHANGE_STORY)

    # Arrange
    user_id = await _save_address_account(
        access_level_application, test_database_engine, AccountStatus.VERIFIED
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
    )

    # Assert
    assert response.status_code == 200
    assert response.json().get("account_status") == "active"
    assert response.json().get("is_profile_complete") is True
    assert response.json().get("address") == NEW_ADDRESS_BODY
    stored_user = await _read_stored_user(test_database_engine, user_id)
    assert stored_user is not None
    assert stored_user.account_status == AccountStatus.ACTIVE
    assert stored_user.profile_completed_at == NOW


async def test_patch_own_account_returns_422_when_address_is_partial(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADDRESS_CHANGE_STORY)

    # Arrange
    user_id = await _save_address_account(
        access_level_application, test_database_engine, AccountStatus.VERIFIED
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, {"city": "Frankfurt am Main"}
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [
        ("/address_line", "required"),
        ("/postal_code", "required"),
    ]


@pytest.mark.parametrize(
    ("address_change", "expected_field_error"),
    [
        ({"postal_code": "1234"}, ("/postal_code", "invalid_format")),
        ({"postal_code": "١٢٣٤٥"}, ("/postal_code", "invalid_format")),
        ({"address_line": "a" * 101}, ("/address_line", "too_long")),
        ({"city": "a" * 51}, ("/city", "too_long")),
        ({"city": "   "}, ("/city", "too_short")),
        ({"address_line": None}, ("/address_line", "invalid_format")),
        # The German letter prints these values, each on one line.
        ({"address_line": "Weg 1\nHaus 2"}, ("/address_line", "invalid_format")),
        ({"address_line": "Weg\x001"}, ("/address_line", "invalid_format")),
        ({"address_line": "Weg\t1"}, ("/address_line", "invalid_format")),
        ({"address_line": "Weg\u200b 1"}, ("/address_line", "invalid_format")),
        ({"address_line": "Weg\u200d 1"}, ("/address_line", "invalid_format")),
        ({"address_line": "\u202eWeg 1"}, ("/address_line", "invalid_format")),
        ({"address_line": "Weg\u2028 1"}, ("/address_line", "invalid_format")),
        ({"address_line": "\u200b"}, ("/address_line", "invalid_format")),
        ({"city": "Bonn\nBeuel"}, ("/city", "invalid_format")),
        ({"city": "Bo\u00adnn"}, ("/city", "invalid_format")),
        ({"city": "Bonn\u200c"}, ("/city", "invalid_format")),
        ({"city": "\u2060"}, ("/city", "invalid_format")),
        ({"postal_code": "603\u200b11"}, ("/postal_code", "invalid_format")),
        ({"postal_code": "60311\u200b"}, ("/postal_code", "invalid_format")),
        ({"postal_code": "60311\x00"}, ("/postal_code", "invalid_format")),
    ],
)
async def test_patch_own_account_returns_422_when_address_field_is_invalid(
    address_change: dict[str, object],
    expected_field_error: tuple[str, str],
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADDRESS_CHANGE_STORY)

    # Arrange
    user_id = await _save_address_account(
        access_level_application, test_database_engine, AccountStatus.VERIFIED
    )

    # Act
    response = await request_own_account_change(
        access_level_client,
        signing_key,
        user_id,
        {**NEW_ADDRESS_BODY, **address_change},
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [expected_field_error]


@pytest.mark.parametrize(
    ("address_change", "expected_address_change"),
    [
        ({"address_line": "a" * 100}, {"address_line": "a" * 100}),
        ({"city": "a" * 50}, {"city": "a" * 50}),
        ({"city": " Frankfurt am Main "}, {"city": "Frankfurt am Main"}),
        # Real forms of streets and cities.
        *(
            ({"address_line": street}, {"address_line": street})
            for street in (
                "Große Straße 12 a",
                "Karl-Marx-Allee 3/4",
                "Straße des 17. Juni 135",
                "Rue de l'Église 5",
                "Am Alten Markt 7 (Hinterhaus, 2. OG)",
                "C 4, 9–10",
            )
        ),
        *(
            ({"city": city}, {"city": city})
            for city in (
                "Köln",
                "Garmisch-Partenkirchen",
                "Frankfurt (Oder)",
                "Halle/Saale",
                "St. Goar",
                "Bergen auf Rügen",
            )
        ),
    ],
)
async def test_patch_own_account_returns_200_when_address_field_is_valid(
    address_change: dict[str, object],
    expected_address_change: dict[str, object],
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADDRESS_CHANGE_STORY)

    # Arrange
    user_id = await _save_address_account(
        access_level_application, test_database_engine, AccountStatus.VERIFIED
    )

    # Act
    response = await request_own_account_change(
        access_level_client,
        signing_key,
        user_id,
        {**NEW_ADDRESS_BODY, **address_change},
    )
    # The stored value, read back through `GET /me`, which decrypts it.
    stored_response = await request_own_account(
        access_level_client, signing_key, user_id
    )

    # Assert
    expected_address = {**NEW_ADDRESS_BODY, **expected_address_change}
    assert response.status_code == 200
    assert response.json().get("address") == expected_address
    assert stored_response.json().get("address") == expected_address


async def test_patch_own_account_keeps_completion_time_of_active_account(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADDRESS_CHANGE_STORY)

    # Arrange
    user_id = await _save_address_account(
        access_level_application,
        test_database_engine,
        AccountStatus.ACTIVE,
        OLDER_COMPLETED_AT,
    )

    # Act
    response = await request_own_account_change(
        access_level_client, signing_key, user_id, NEW_ADDRESS_BODY
    )

    # Assert
    assert response.status_code == 200
    assert response.json().get("address") == NEW_ADDRESS_BODY
    stored_user = await _read_stored_user(test_database_engine, user_id)
    assert stored_user is not None
    assert stored_user.account_status == AccountStatus.ACTIVE
    assert stored_user.profile_completed_at == OLDER_COMPLETED_AT


async def test_patch_own_account_checks_age_before_address(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADDRESS_CHANGE_STORY)

    # Arrange
    user_id = await _save_address_account(
        access_level_application, test_database_engine, AccountStatus.VERIFIED
    )

    # Act
    response = await request_own_account_change(
        access_level_client,
        signing_key,
        user_id,
        {"date_of_birth": "2020-01-01", "city": "Frankfurt am Main"},
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/date_of_birth", "minimum_age_not_met")]
