"""API tests of the admin routes for authorities (API_DESIGN §5.2)."""

from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.admin.models import AdminAuditLog
from app.features.authorities.models import Authority
from app.features.users.constants import UserRole
from tests.factories.authorities import build_authority
from tests.factories.knowledge import build_knowledge_source
from tests.support.authenticated_requests import (
    NOW,
    assert_problem,
    build_bearer_header,
    save_user_and_sign_admin_token,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("authorities")]

ADMIN_AUTHORITIES_STORY = "API_DESIGN §5.2"
FIELD_LIMITS_STORY = "API_DESIGN §1.12"
AUDIT_STORY = "PRD AD-13"
ACCESS_STORY = "API_DESIGN §2.2"
ADMIN_AUTHORITIES_ROUTE_PATH = "/api/v1/admin/authorities"
# A two-factor session that started 10 minutes before the test "now".
FRESH_SESSION_START = NOW - timedelta(minutes=10)


async def test_admin_list_authorities_returns_active_and_inactive_sorted(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: "Straße" and "STRASSE" are equal after casefold, so the lower
    # authority id comes first. The higher id is saved first, so a sort
    # without the id keeps the wrong order. The inactive one is listed too.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    name_suffix = uuid4().hex
    lower_authority_id, higher_authority_id = sorted([uuid4(), uuid4()])
    inactive_authority_id = uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_authority(
            id=higher_authority_id,
            display_name=f"STRASSE Amt {name_suffix}",
            description=None,
            alternative_names=[],
            is_active=True,
        ),
        build_authority(
            id=lower_authority_id,
            display_name=f"Straße Amt {name_suffix}",
            description="Erstes Amt",
            alternative_names=["Straße"],
            is_active=True,
        ),
        build_authority(
            id=inactive_authority_id,
            display_name=f"beta Amt {name_suffix}",
            description="Altes Amt",
            alternative_names=["Beta", "B"],
            is_active=False,
        ),
        build_knowledge_source(lower_authority_id, indexing_status="indexed"),
        build_knowledge_source(lower_authority_id, indexing_status="pending"),
    )

    # Act
    response = await access_level_client.get(
        ADMIN_AUTHORITIES_ROUTE_PATH, headers=admin_header
    )

    # Assert: other tests save authorities too, so only the own rows count.
    assert response.status_code == 200
    own_items = _read_own_items(
        response, [inactive_authority_id, lower_authority_id, higher_authority_id]
    )
    assert [_drop_times(own_item) for own_item in own_items] == [
        {
            "id": str(inactive_authority_id),
            "display_name": f"beta Amt {name_suffix}",
            "description": "Altes Amt",
            "alternative_names": ["Beta", "B"],
            "is_active": False,
            "knowledge_source_count": 0,
            "indexed_knowledge_source_count": 0,
        },
        {
            "id": str(lower_authority_id),
            "display_name": f"Straße Amt {name_suffix}",
            "description": "Erstes Amt",
            "alternative_names": ["Straße"],
            "is_active": True,
            "knowledge_source_count": 2,
            "indexed_knowledge_source_count": 1,
        },
        {
            "id": str(higher_authority_id),
            "display_name": f"STRASSE Amt {name_suffix}",
            "description": None,
            "alternative_names": [],
            "is_active": True,
            "knowledge_source_count": 0,
            "indexed_knowledge_source_count": 0,
        },
    ]


async def test_admin_list_authorities_writes_no_audit_entry(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )

    # Act
    response = await access_level_client.get(
        ADMIN_AUTHORITIES_ROUTE_PATH, headers=admin_header
    )

    # Assert: only changes and the users and invoices views are audited.
    assert response.status_code == 200
    assert await _read_audit_rows(test_database_engine, admin_user_id) == []


async def test_admin_create_authority_returns_201_with_trimmed_values(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    name_suffix = uuid4().hex
    request_body = _build_request_body(
        display_name=f"  Neues Amt {name_suffix}  ",
        description="  Ein neues Amt  ",
        alternative_names=["  Neu  ", "Amt"],
        is_active=False,
    )

    # Act
    response = await server_error_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert: the answer and the saved row hold the trimmed values.
    assert response.status_code == 201
    response_body = response.json()
    saved_authority_ids = await _read_authority_ids_by_name(
        test_database_engine, f"Neues Amt {name_suffix}"
    )
    assert [str(authority_id) for authority_id in saved_authority_ids] == [
        response_body.get("id")
    ]
    assert _drop_times(response_body) == {
        "id": response_body.get("id"),
        "display_name": f"Neues Amt {name_suffix}",
        "description": "Ein neues Amt",
        "alternative_names": ["Neu", "Amt"],
        "is_active": False,
        "knowledge_source_count": 0,
        "indexed_knowledge_source_count": 0,
    }


async def test_admin_create_authority_saves_audit_entry_with_field_changes(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    request_body = _build_request_body(
        description=None, alternative_names=["TK"], is_active=True
    )

    # Act
    response = await server_error_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert: one `create` entry of this admin with every saved value.
    assert response.status_code == 201
    assert await _read_audit_rows(test_database_engine, admin_user_id) == [
        {
            "action_type": "create",
            "target_table": "authorities",
            "target_id": response.json().get("id"),
            "change_details": {
                "display_name": {"old": None, "new": request_body["display_name"]},
                "description": {"old": None, "new": None},
                "alternative_names": {"old": None, "new": ["TK"]},
                "is_active": {"old": None, "new": True},
            },
        }
    ]


async def test_admin_create_authority_saves_empty_description_as_null(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: only spaces, so the text is empty after trimming.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    request_body = _build_request_body(description="   ")

    # Act
    response = await server_error_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert: an empty text would break the CHECK and give a 500.
    assert response.status_code == 201
    assert response.json().get("description") is None


async def test_admin_create_authority_returns_409_for_same_name_any_case(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: the same name in capital letters.
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    name_suffix = uuid4().hex
    existing_authority_id = uuid4()
    await save_and_commit_rows(
        test_database_engine,
        build_authority(id=existing_authority_id, display_name=f"Amt {name_suffix}"),
    )
    request_body = _build_request_body(display_name=f"AMT {name_suffix.upper()}")

    # Act
    response = await server_error_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert: no new row and no audit entry.
    assert_problem(response, 409, "authority_name_exists", "Authority name exists")
    assert await _read_authority_ids_by_name(
        test_database_engine, f"Amt {name_suffix}"
    ) == [existing_authority_id]
    assert await _read_audit_rows(test_database_engine, admin_user_id) == []


async def test_admin_create_authority_returns_422_for_duplicate_names(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: the same other name in another case, with spaces.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    request_body = _build_request_body(alternative_names=["TK", " tk "])

    # Act
    response = await access_level_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/alternative_names", "invalid_format")]


@pytest.mark.parametrize(
    ("field_name", "value", "pointer", "code"),
    [
        ("display_name", "   ", "/display_name", "too_short"),
        ("display_name", "A" * 101, "/display_name", "too_long"),
        ("description", "A" * 1001, "/description", "too_long"),
        (
            "alternative_names",
            [f"Name {index}" for index in range(21)],
            "/alternative_names",
            "too_long",
        ),
        ("alternative_names", ["   "], "/alternative_names/0", "too_short"),
        ("alternative_names", ["A" * 101], "/alternative_names/0", "too_long"),
    ],
)
async def test_admin_create_authority_returns_422_for_values_over_limits(
    field_name: str,
    value: object,
    pointer: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    request_body = _build_request_body(**{field_name: value})

    # Act
    response = await server_error_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(pointer, code)]


async def test_admin_create_authority_accepts_values_at_limits(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: 100 characters for the name, 1,000 for the description and 20
    # different other names of 100 characters each.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    display_name = uuid4().hex + "A" * 68
    alternative_names = [f"{index:02d}" + "N" * 98 for index in range(20)]
    request_body = _build_request_body(
        display_name=display_name,
        description="B" * 1000,
        alternative_names=alternative_names,
    )

    # Act
    response = await server_error_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 201
    response_body = response.json()
    assert response_body.get("display_name") == display_name
    assert response_body.get("description") == "B" * 1000
    assert response_body.get("alternative_names") == alternative_names


async def test_admin_create_authority_returns_422_when_is_active_is_missing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: the database has no default for `is_active` (MEMORY D-175).
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    request_body = _build_request_body()
    del request_body["is_active"]

    # Act
    response = await access_level_client.post(
        ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/is_active", "required")]


@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_admin_authorities_returns_403_forbidden_for_user_role(
    method: str,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange: a user with a fresh two-factor session, but without the role.
    _, user_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.USER
    )
    request_body = _build_request_body() if method == "POST" else None

    # Act
    response = await access_level_client.request(
        method, ADMIN_AUTHORITIES_ROUTE_PATH, json=request_body, headers=user_header
    )

    # Assert
    assert_problem(response, 403, "forbidden", "Forbidden")


async def test_admin_update_authority_returns_200_with_trimmed_values(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: every field gets a new value, the texts with spaces around them.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    authority_id = await _save_authority(
        test_database_engine,
        description="Altes Amt",
        alternative_names=["Alt"],
        is_active=True,
    )
    updated_at_before = await _read_updated_at(test_database_engine, authority_id)
    name_suffix = uuid4().hex
    request_body = {
        "display_name": f"  Neues Amt {name_suffix}  ",
        "description": "  Ein neues Amt  ",
        "alternative_names": ["  Neu  ", "Amt"],
        "is_active": False,
    }

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json=request_body,
        headers=admin_header,
    )

    # Assert: the answer and the saved row hold the trimmed values, and the
    # answer shows the new `updated_at` of the trigger.
    assert response.status_code == 200
    response_body = response.json()
    expected_values = {
        "display_name": f"Neues Amt {name_suffix}",
        "description": "Ein neues Amt",
        "alternative_names": ["Neu", "Amt"],
        "is_active": False,
    }
    assert _drop_times(response_body) == {
        "id": str(authority_id),
        **expected_values,
        "knowledge_source_count": 0,
        "indexed_knowledge_source_count": 0,
    }
    saved_values = await _read_saved_values(test_database_engine, authority_id)
    assert saved_values == expected_values
    updated_at_after = await _read_updated_at(test_database_engine, authority_id)
    assert updated_at_after > updated_at_before
    assert datetime.fromisoformat(response_body.get("updated_at")) == updated_at_after


async def test_admin_update_authority_writes_audit_entry_for_changed_fields(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange: the description is sent with its stored value, so only the
    # name and `is_active` change.
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    old_display_name = f"Altes Amt {uuid4().hex}"
    authority_id = await _save_authority(
        test_database_engine,
        display_name=old_display_name,
        description="Gleich",
        alternative_names=["Alt"],
        is_active=True,
    )
    new_display_name = f"Neues Amt {uuid4().hex}"
    request_body = {
        "display_name": new_display_name,
        "description": "Gleich",
        "is_active": False,
    }

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json=request_body,
        headers=admin_header,
    )

    # Assert: one `update` entry of this admin with the changed fields only.
    assert response.status_code == 200
    assert await _read_audit_rows(test_database_engine, admin_user_id) == [
        {
            "action_type": "update",
            "target_table": "authorities",
            "target_id": str(authority_id),
            "change_details": {
                "display_name": {"old": old_display_name, "new": new_display_name},
                "is_active": {"old": True, "new": False},
            },
        }
    ]


async def test_admin_update_authority_keeps_fields_that_are_not_sent(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: only `is_active` is sent; the authority is deactivated, not
    # deleted.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    display_name = f"Amt {uuid4().hex}"
    authority_id = await _save_authority(
        test_database_engine,
        display_name=display_name,
        description="Ein Amt",
        alternative_names=["Amt"],
        is_active=True,
    )

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json={"is_active": False},
        headers=admin_header,
    )

    # Assert: the other fields keep their values in the answer and the row.
    assert response.status_code == 200
    expected_values = {
        "display_name": display_name,
        "description": "Ein Amt",
        "alternative_names": ["Amt"],
        "is_active": False,
    }
    response_values = {key: response.json().get(key) for key in expected_values}
    assert response_values == expected_values
    saved_values = await _read_saved_values(test_database_engine, authority_id)
    assert saved_values == expected_values


@pytest.mark.parametrize("description", [None, "   "])
async def test_admin_update_authority_clears_description_with_null_or_empty(
    description: str | None,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: `null` and a text of spaces both remove the description.
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    authority_id = await _save_authority(
        test_database_engine, description="Alte Beschreibung"
    )

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json={"description": description},
        headers=admin_header,
    )

    # Assert: an empty text would break the CHECK and give a 500.
    assert response.status_code == 200
    assert response.json().get("description") is None
    saved_values = await _read_saved_values(test_database_engine, authority_id)
    assert saved_values.get("description") is None
    audit_rows = await _read_audit_rows(test_database_engine, admin_user_id)
    assert [audit_row.get("change_details") for audit_row in audit_rows] == [
        {"description": {"old": "Alte Beschreibung", "new": None}}
    ]


async def test_admin_update_authority_with_empty_body_changes_nothing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    display_name = f"Amt {uuid4().hex}"
    authority_id = await _save_authority(
        test_database_engine,
        display_name=display_name,
        description="Ein Amt",
        alternative_names=["Amt"],
        is_active=True,
    )
    updated_at_before = await _read_updated_at(test_database_engine, authority_id)

    # Act
    response = await access_level_client.patch(
        _build_authority_route_path(authority_id), json={}, headers=admin_header
    )

    # Assert: the stored values come back; no UPDATE and no audit entry.
    assert response.status_code == 200
    assert _drop_times(response.json()) == {
        "id": str(authority_id),
        "display_name": display_name,
        "description": "Ein Amt",
        "alternative_names": ["Amt"],
        "is_active": True,
        "knowledge_source_count": 0,
        "indexed_knowledge_source_count": 0,
    }
    updated_at_after = await _read_updated_at(test_database_engine, authority_id)
    assert updated_at_after == updated_at_before
    assert await _read_audit_rows(test_database_engine, admin_user_id) == []


async def test_admin_update_authority_with_same_values_writes_no_audit_entry(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange: every field is sent with its stored value.
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    stored_values: dict[str, object] = {
        "display_name": f"Amt {uuid4().hex}",
        "description": "Ein Amt",
        "alternative_names": ["Amt"],
        "is_active": True,
    }
    authority_id = await _save_authority(test_database_engine, **stored_values)
    updated_at_before = await _read_updated_at(test_database_engine, authority_id)

    # Act
    response = await access_level_client.patch(
        _build_authority_route_path(authority_id),
        json=stored_values,
        headers=admin_header,
    )

    # Assert: no UPDATE, so `updated_at` stays, and no audit entry.
    assert response.status_code == 200
    updated_at_after = await _read_updated_at(test_database_engine, authority_id)
    assert updated_at_after == updated_at_before
    assert await _read_audit_rows(test_database_engine, admin_user_id) == []


async def test_admin_update_authority_allows_own_name_in_other_case(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: the own name in capital letters is no clash with another row.
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    name_suffix = uuid4().hex
    authority_id = await _save_authority(
        test_database_engine, display_name=f"Amt {name_suffix}"
    )
    new_display_name = f"AMT {name_suffix.upper()}"

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json={"display_name": new_display_name},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 200
    assert response.json().get("display_name") == new_display_name
    audit_rows = await _read_audit_rows(test_database_engine, admin_user_id)
    assert [audit_row.get("change_details") for audit_row in audit_rows] == [
        {"display_name": {"old": f"Amt {name_suffix}", "new": new_display_name}}
    ]


async def test_admin_update_authority_returns_409_for_name_of_other_authority(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: the second authority takes the first one's name in capitals.
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    name_suffix = uuid4().hex
    await _save_authority(test_database_engine, display_name=f"Amt {name_suffix}")
    second_display_name = f"Zweites Amt {name_suffix}"
    second_authority_id = await _save_authority(
        test_database_engine, display_name=second_display_name
    )

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(second_authority_id),
        json={"display_name": f"AMT {name_suffix.upper()}"},
        headers=admin_header,
    )

    # Assert: the name stays and no audit entry is written.
    assert_problem(response, 409, "authority_name_exists", "Authority name exists")
    saved_values = await _read_saved_values(test_database_engine, second_authority_id)
    assert saved_values.get("display_name") == second_display_name
    assert await _read_audit_rows(test_database_engine, admin_user_id) == []


async def test_admin_update_authority_returns_404_for_unknown_id(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: no authority has a new random id.
    admin_user_id, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )

    # Act
    response = await access_level_client.patch(
        _build_authority_route_path(uuid4()),
        json={"is_active": False},
        headers=admin_header,
    )

    # Assert
    assert_problem(response, 404, "not_found", "Authority not found")
    assert await _read_audit_rows(test_database_engine, admin_user_id) == []


@pytest.mark.parametrize(
    "field_name", ["display_name", "alternative_names", "is_active"]
)
async def test_admin_update_authority_returns_422_for_null_values(
    field_name: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: only `description` may be `null`.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    authority_id = await _save_authority(test_database_engine)

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json={field_name: None},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(f"/{field_name}", "invalid_format")]


@pytest.mark.parametrize(
    ("field_name", "value", "pointer", "code"),
    [
        ("display_name", "   ", "/display_name", "too_short"),
        ("display_name", "A" * 101, "/display_name", "too_long"),
        ("description", "A" * 1001, "/description", "too_long"),
        (
            "alternative_names",
            [f"Name {index}" for index in range(21)],
            "/alternative_names",
            "too_long",
        ),
        ("alternative_names", ["   "], "/alternative_names/0", "too_short"),
        ("alternative_names", ["A" * 101], "/alternative_names/0", "too_long"),
    ],
)
async def test_admin_update_authority_returns_422_for_values_over_limits(
    field_name: str,
    value: object,
    pointer: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    authority_id = await _save_authority(test_database_engine)

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json={field_name: value},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(pointer, code)]


async def test_admin_update_authority_accepts_values_at_limits(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: 100 characters for the name, 1,000 for the description and 20
    # different other names of 100 characters each.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    authority_id = await _save_authority(test_database_engine)
    display_name = uuid4().hex + "A" * 68
    alternative_names = [f"{index:02d}" + "N" * 98 for index in range(20)]
    request_body = {
        "display_name": display_name,
        "description": "B" * 1000,
        "alternative_names": alternative_names,
    }

    # Act
    response = await server_error_client.patch(
        _build_authority_route_path(authority_id),
        json=request_body,
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 200
    response_body = response.json()
    assert response_body.get("display_name") == display_name
    assert response_body.get("description") == "B" * 1000
    assert response_body.get("alternative_names") == alternative_names


async def test_admin_update_authority_returns_422_for_duplicate_names(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(FIELD_LIMITS_STORY)

    # Arrange: the same other name in another case, with spaces.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    authority_id = await _save_authority(test_database_engine)

    # Act
    response = await access_level_client.patch(
        _build_authority_route_path(authority_id),
        json={"alternative_names": ["TK", " tk "]},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/alternative_names", "invalid_format")]


async def test_admin_update_authority_returns_422_for_unknown_field(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ADMIN_AUTHORITIES_STORY)

    # Arrange: `isActive` is a typo of `is_active`; it must not pass as an
    # empty body that changes nothing.
    _, admin_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.ADMIN
    )
    authority_id = await _save_authority(test_database_engine)

    # Act
    response = await access_level_client.patch(
        _build_authority_route_path(authority_id),
        json={"isActive": False},
        headers=admin_header,
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/isActive", "invalid_format")]


async def test_admin_update_authority_returns_403_forbidden_for_user_role(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(ACCESS_STORY)

    # Arrange: a user with a fresh two-factor session, but without the role.
    _, user_header = await _save_account_and_build_header(
        test_database_engine, signing_key, UserRole.USER
    )
    authority_id = await _save_authority(test_database_engine)

    # Act
    response = await access_level_client.patch(
        _build_authority_route_path(authority_id),
        json={"is_active": False},
        headers=user_header,
    )

    # Assert: the authority stays active.
    assert_problem(response, 403, "forbidden", "Forbidden")
    saved_values = await _read_saved_values(test_database_engine, authority_id)
    assert saved_values.get("is_active") is True


async def _save_account_and_build_header(
    engine: AsyncEngine, signing_key: ec.EllipticCurvePrivateKey, role: UserRole
) -> tuple[UUID, dict[str, str]]:
    # Save an active account with this role and build the header of a fresh
    # two-factor session.
    user_id, access_token = await save_user_and_sign_admin_token(
        engine, signing_key, role, "aal2", FRESH_SESSION_START
    )
    return user_id, build_bearer_header(access_token)


def _build_request_body(**changed_values: object) -> dict[str, object]:
    # A valid body with a new name; the arguments replace single values.
    request_body: dict[str, object] = {
        "display_name": f"Admin Amt {uuid4().hex}",
        "description": "Ein Amt",
        "alternative_names": ["Amt", "Behörde"],
        "is_active": True,
    }
    request_body.update(changed_values)
    return request_body


def _read_own_items(
    response: httpx.Response, own_authority_ids: Collection[UUID]
) -> list[dict[str, Any]]:
    # Keep only the items of these authorities, in the order of the answer.
    own_id_texts = {str(authority_id) for authority_id in own_authority_ids}
    return [
        item
        for item in response.json().get("items", [])
        if item.get("id") in own_id_texts
    ]


def _drop_times(item: dict[str, Any]) -> dict[str, Any]:
    # The database sets both times, so the tests check only that they exist.
    assert "created_at" in item
    assert "updated_at" in item
    return {
        key: value
        for key, value in item.items()
        if key not in {"created_at", "updated_at"}
    }


async def _read_authority_ids_by_name(
    engine: AsyncEngine, display_name: str
) -> list[UUID]:
    # The ids of the authorities with this name, case ignored like the index.
    async with engine.connect() as connection:
        result = await connection.execute(
            select(Authority.id).where(
                func.lower(Authority.display_name) == display_name.lower()
            )
        )
        return list(result.scalars())


async def _read_audit_rows(
    engine: AsyncEngine, admin_user_id: UUID
) -> list[dict[str, Any]]:
    # The audit rows of this admin, without the row id and the time.
    async with engine.connect() as connection:
        result = await connection.execute(
            select(
                AdminAuditLog.action_type,
                AdminAuditLog.target_table,
                AdminAuditLog.target_id,
                AdminAuditLog.change_details,
            ).where(AdminAuditLog.admin_user_id == admin_user_id)
        )
        return [dict(row) for row in result.mappings()]


async def _save_authority(engine: AsyncEngine, **column_values: object) -> UUID:
    # Save one authority with invented values and these columns; return its id.
    authority_id = uuid4()
    await save_and_commit_rows(
        engine, build_authority(id=authority_id, **column_values)
    )
    return authority_id


def _build_authority_route_path(authority_id: UUID) -> str:
    # The path of one authority in the admin routes.
    return f"{ADMIN_AUTHORITIES_ROUTE_PATH}/{authority_id}"


async def _read_saved_values(engine: AsyncEngine, authority_id: UUID) -> dict[str, Any]:
    # The four values that an admin can change, as stored.
    async with engine.connect() as connection:
        result = await connection.execute(
            select(
                Authority.display_name,
                Authority.description,
                Authority.alternative_names,
                Authority.is_active,
            ).where(Authority.id == authority_id)
        )
        return dict(result.mappings().one())


async def _read_updated_at(engine: AsyncEngine, authority_id: UUID) -> datetime:
    # The `updated_at` that the trigger set last.
    async with engine.connect() as connection:
        updated_at = await connection.scalar(
            select(Authority.updated_at).where(Authority.id == authority_id)
        )
    assert updated_at is not None
    return updated_at
