"""API tests: `GET /api/v1/admin/audit-logs` (T-331, API_DESIGN §5.8).

The rules of the period are tested in `test_admin_list_periods.py`, the access
in `test_admin_overviews_access.py`.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest
from fastapi import FastAPI

from app.features.admin.models import AdminAuditLog
from app.features.users.constants import UserRole
from tests.support.admin_lists import (
    AUDIT_LOGS_PATH,
    AdminListTest,
    save_listed_account,
)
from tests.support.admin_requests import read_audit_rows
from tests.support.database_rows import save_and_commit_rows
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("admin")]

STORY = "AD-10"
CREATED_AT = datetime(2026, 5, 4, 9, 0, tzinfo=UTC)


async def _save_entry(
    list_test: AdminListTest, admin_user_id: UUID | None = None, **column_values: object
) -> str:
    entry_id = uuid4()
    entry_values: dict[str, object] = {
        "id": entry_id,
        "admin_user_id": admin_user_id or list_test.admin_user_id,
        "action_type": "create",
        "target_table": "plans",
        "created_at": CREATED_AT,
    }
    await save_and_commit_rows(
        list_test.engine, AdminAuditLog(**(entry_values | column_values))
    )
    return str(entry_id)


async def _read_ids(
    list_test: AdminListTest, parameters: dict[str, str | int]
) -> list[str]:
    response = await list_test.get(AUDIT_LOGS_PATH, parameters)
    assert response.status_code == 200
    return [item["id"] for item in response.json()["items"]]


async def test_list_audit_logs_returns_exactly_the_documented_fields(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: a second admin with a known customer number.
    other_admin_id = await save_listed_account(
        admin_list_test.engine,
        customer_number="C-700001",
        email="rahim@example.test",
        role=UserRole.ADMIN.value,
    )
    target_id = str(uuid4())
    changed_id = await _save_entry(
        admin_list_test,
        other_admin_id,
        action_type="update",
        target_table="authorities",
        target_id=target_id,
        change_details={"is_active": {"old": True, "new": False}},
    )
    viewed_id = await _save_entry(
        admin_list_test,
        other_admin_id,
        action_type="view",
        target_table="users",
        created_at=CREATED_AT - timedelta(days=1),
    )

    # Act
    response = await admin_list_test.get(AUDIT_LOGS_PATH)

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": changed_id,
                "admin_user_id": str(other_admin_id),
                "admin_customer_number": "C-700001",
                "action_type": "update",
                "target_table": "authorities",
                "target_id": target_id,
                "change_details": {"is_active": {"old": True, "new": False}},
                "created_at": "2026-05-04T09:00:00Z",
            },
            {
                "id": viewed_id,
                "admin_user_id": str(other_admin_id),
                "admin_customer_number": "C-700001",
                "action_type": "view",
                "target_table": "users",
                "target_id": None,
                "change_details": None,
                "created_at": "2026-05-03T09:00:00Z",
            },
        ],
        "page": 1,
        "page_size": 20,
        "total_items": 2,
        "total_pages": 1,
    }


async def test_list_audit_logs_combines_every_filter(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: one entry fits, and each other one differs in one value.
    other_admin_id = await save_listed_account(
        admin_list_test.engine, role=UserRole.ADMIN.value
    )
    fitting_id = await _save_entry(admin_list_test)
    other_admin_entry_id = await _save_entry(admin_list_test, other_admin_id)
    other_table_id = await _save_entry(admin_list_test, target_table="plan_prices")
    other_action_id = await _save_entry(admin_list_test, action_type="delete")
    other_day_id = await _save_entry(
        admin_list_test, created_at=CREATED_AT + timedelta(days=1)
    )
    filters: dict[str, str | int] = {
        "admin_user_id": str(admin_list_test.admin_user_id),
        "target_table": "plans",
        "action_type": "create",
        "from": "2026-05-04",
        "to": "2026-05-04",
    }
    all_ids = {
        fitting_id,
        other_admin_entry_id,
        other_table_id,
        other_action_id,
        other_day_id,
    }

    # Act
    of_admin = await _read_ids(
        admin_list_test, {"admin_user_id": filters["admin_user_id"]}
    )
    of_table = await _read_ids(admin_list_test, {"target_table": "plans"})
    of_action = await _read_ids(admin_list_test, {"action_type": "create"})
    of_all_filters = await _read_ids(admin_list_test, filters)

    # Assert
    assert set(of_admin) == all_ids - {other_admin_entry_id}
    assert set(of_table) == all_ids - {other_table_id}
    assert set(of_action) == all_ids - {other_action_id}
    assert of_all_filters == [fitting_id]


@pytest.mark.parametrize(
    "parameters",
    [
        {"target_table": "no_such_table"},
        {"target_table": "t" * 63},
        {"target_table": "plan%"},
        {"admin_user_id": str(UUID(int=7))},
        {"action_type": "view"},
    ],
    ids=["unknown-table", "63-signs", "wildcard", "unknown-admin", "unused-action"],
)
async def test_list_audit_logs_is_empty_when_no_entry_fits(
    admin_list_test: AdminListTest, parameters: dict[str, str | int]
) -> None:
    allure.dynamic.story(STORY)
    await _save_entry(admin_list_test)

    assert await _read_ids(admin_list_test, parameters) == []


@pytest.mark.parametrize(
    ("parameters", "pointer", "code"),
    [
        ({"target_table": "t" * 64}, "/query/target_table", "too_long"),
        ({"target_table": "pla\x00ns"}, "/query/target_table", "invalid_format"),
        ({"action_type": "login"}, "/query/action_type", None),
        ({"admin_user_id": "C-700001"}, "/query/admin_user_id", None),
    ],
    ids=["64-signs", "nul", "unknown-action", "no-uuid"],
)
async def test_list_audit_logs_returns_422_when_a_filter_is_wrong(
    admin_list_test: AdminListTest,
    parameters: dict[str, str | int],
    pointer: str,
    code: str | None,
) -> None:
    allure.dynamic.story(STORY)

    # Act
    response = await admin_list_test.get(AUDIT_LOGS_PATH, parameters)

    # Assert
    assert response.status_code == 422
    [error] = response.json().get("errors", [])
    assert error["pointer"] == pointer
    assert code is None or error["code"] == code


async def test_list_audit_logs_writes_no_entry_and_can_be_empty(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("API_DESIGN §5.8")

    # Act
    response = await admin_list_test.get(AUDIT_LOGS_PATH)

    # Assert
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total_pages"] == 0
    assert (
        await read_audit_rows(admin_list_test.engine, admin_list_test.admin_user_id)
        == []
    )


async def test_list_audit_logs_has_each_entry_once_when_the_times_are_equal(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("API_DESIGN §1.6")

    # Arrange
    entry_ids = [await _save_entry(admin_list_test) for _ in range(5)]
    newest_id = await _save_entry(
        admin_list_test, created_at=CREATED_AT + timedelta(seconds=1)
    )

    # Act
    pages = [
        await _read_ids(admin_list_test, {"page": page, "page_size": 2})
        for page in (1, 2, 3, 4)
    ]

    # Assert
    assert [len(page) for page in pages] == [2, 2, 2, 0]
    assert pages[0][0] == newest_id
    assert sorted(entry_id for page in pages for entry_id in page) == sorted(
        [*entry_ids, newest_id]
    )


async def test_list_audit_logs_needs_the_same_queries_for_1_and_20_admins(
    admin_list_test: AdminListTest,
) -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    # Arrange, act: every entry belongs to another admin.
    statement_counts = []
    for numbers in (range(1), range(1, 20)):
        for _ in numbers:
            other_admin_id = await save_listed_account(
                admin_list_test.engine, role=UserRole.ADMIN.value
            )
            await _save_entry(admin_list_test, other_admin_id)
        with record_sql_statements(admin_list_test.engine, "") as statements:
            response = await admin_list_test.get(AUDIT_LOGS_PATH)
        assert len(response.json().get("items", [])) == numbers.stop
        statement_counts.append(len(statements))

    # Assert
    assert statement_counts[0] == statement_counts[1]


def test_audit_logs_can_only_be_read_through_the_api(
    access_level_application: FastAPI,
) -> None:
    allure.dynamic.story("AD-13")

    # Act: every documented method of every path about the audit log.
    methods = {
        (path, method)
        for path, operations in access_level_application.openapi()["paths"].items()
        for method in operations
        if "audit" in path
    }

    # Assert
    assert methods == {(AUDIT_LOGS_PATH, "get")}
