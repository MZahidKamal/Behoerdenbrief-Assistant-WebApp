"""API tests of the list of active authorities (API_DESIGN §4.4)."""

from collections.abc import Collection
from uuid import UUID, uuid4

import allure
import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import AccountStatus
from tests.factories.authorities import build_authority
from tests.support.authenticated_requests import assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.own_account_requests import (
    build_fresh_login_header,
    save_encrypted_user_for_application,
)

AUTHORITIES_STORY = "API_DESIGN §4.4"
ACCESS_STORY = "API_DESIGN §2.2"
AUTHORITIES_ROUTE_PATH = "/api/v1/authorities"
EMAIL_PREFIX = "authorities"


async def test_list_authorities_returns_active_items_sorted_by_name_then_id(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUTHORITIES_STORY)

    # Arrange: "Straße" and "STRASSE" are equal after casefold, so the lower
    # authority id comes first. The higher id is saved first, so a sort
    # without the id keeps the wrong order.
    user_id = await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.ACTIVE,
        EMAIL_PREFIX,
    )
    name_suffix = uuid4().hex
    lower_authority_id, higher_authority_id = sorted([uuid4(), uuid4()])
    beta_authority_id = uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_authority(
            id=higher_authority_id,
            display_name=f"STRASSE Amt {name_suffix}",
            description="Zweites Amt",
        ),
        build_authority(
            id=lower_authority_id,
            display_name=f"Straße Amt {name_suffix}",
            description="Erstes Amt",
        ),
        build_authority(
            id=beta_authority_id,
            display_name=f"beta Amt {name_suffix}",
            description="Drittes Amt",
        ),
    )

    # Act
    response = await _get_authorities(access_level_client, signing_key, user_id)

    # Assert: other tests save authorities too, so only the own rows count.
    assert response.status_code == 200
    own_items = _read_own_items(
        response, [beta_authority_id, lower_authority_id, higher_authority_id]
    )
    assert own_items == [
        {
            "id": str(beta_authority_id),
            "display_name": f"beta Amt {name_suffix}",
            "description": "Drittes Amt",
        },
        {
            "id": str(lower_authority_id),
            "display_name": f"Straße Amt {name_suffix}",
            "description": "Erstes Amt",
        },
        {
            "id": str(higher_authority_id),
            "display_name": f"STRASSE Amt {name_suffix}",
            "description": "Zweites Amt",
        },
    ]


async def test_list_authorities_leaves_out_inactive_authority(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUTHORITIES_STORY)

    # Arrange
    user_id = await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.ACTIVE,
        EMAIL_PREFIX,
    )
    active_authority_id = uuid4()
    inactive_authority_id = uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_authority(id=active_authority_id),
        build_authority(id=inactive_authority_id, is_active=False),
    )

    # Act
    response = await _get_authorities(access_level_client, signing_key, user_id)

    # Assert
    assert response.status_code == 200
    own_items = _read_own_items(response, [active_authority_id, inactive_authority_id])
    assert [own_item.get("id") for own_item in own_items] == [str(active_authority_id)]


async def test_list_authorities_returns_null_for_missing_description(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUTHORITIES_STORY)

    # Arrange: the factory sets no description, so the row stores NULL.
    user_id = await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.ACTIVE,
        EMAIL_PREFIX,
    )
    authority_id = uuid4()
    display_name = f"Amt ohne Beschreibung {uuid4().hex}"
    await save_and_commit_rows(
        test_database_engine,
        build_authority(id=authority_id, display_name=display_name),
    )

    # Act
    response = await _get_authorities(access_level_client, signing_key, user_id)

    # Assert: a missing value is sent as null, never left out (API_DESIGN §1.3).
    assert response.status_code == 200
    assert _read_own_items(response, [authority_id]) == [
        {"id": str(authority_id), "display_name": display_name, "description": None}
    ]


async def test_list_authorities_returns_200_for_verified_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange: a verified account may read the list too (access level User).
    user_id = await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.VERIFIED,
        EMAIL_PREFIX,
    )
    authority_id = uuid4()
    await save_and_commit_rows(test_database_engine, build_authority(id=authority_id))

    # Act
    response = await _get_authorities(access_level_client, signing_key, user_id)

    # Assert
    assert response.status_code == 200
    own_items = _read_own_items(response, [authority_id])
    assert [own_item.get("id") for own_item in own_items] == [str(authority_id)]


async def test_list_authorities_returns_401_invalid_token_for_registered_user(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange
    user_id = await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.REGISTERED,
        EMAIL_PREFIX,
    )

    # Act
    response = await _get_authorities(access_level_client, signing_key, user_id)

    # Assert: `get_current_user` refuses a status outside
    # `USABLE_ACCOUNT_STATUSES` (API_DESIGN §2.2).
    assert_problem(response, 401, "invalid_token", "Invalid or expired token")


async def test_list_authorities_returns_401_authentication_required_without_token(
    access_level_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Act
    response = await access_level_client.get(AUTHORITIES_ROUTE_PATH)

    # Assert
    assert response.status_code == 401
    assert response.json().get("code") == "authentication_required"


async def _get_authorities(
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    user_id: UUID,
) -> httpx.Response:
    return await access_level_client.get(
        AUTHORITIES_ROUTE_PATH,
        headers=build_fresh_login_header(signing_key, user_id),
    )


def _read_own_items(
    response: httpx.Response, own_authority_ids: Collection[UUID]
) -> list[dict[str, object]]:
    # Keep the response order; leave out the rows of other tests.
    own_id_texts = {str(own_authority_id) for own_authority_id in own_authority_ids}
    return [
        item
        for item in response.json().get("items", [])
        if item.get("id") in own_id_texts
    ]
