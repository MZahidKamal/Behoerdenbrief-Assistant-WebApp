"""API tests: an admin reads and changes the settings (API_DESIGN §5.4, PRD AD-03)."""

import asyncio

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.admin import repository as admin_repository
from app.features.knowledge.models import ApplicationSetting
from tests.support.admin_requests import (
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("knowledge")]

SETTINGS_STORY = "API_DESIGN §5.4"
AUDIT_STORY = "PRD AD-13"

SETTINGS_ROUTE_PATH = "/api/v1/admin/settings"
INTERVAL_KEY = "recrawl_interval_days"


async def _save_interval(engine: AsyncEngine, setting_value: object) -> None:
    await save_and_commit_rows(
        engine,
        ApplicationSetting(setting_key=INTERVAL_KEY, setting_value=setting_value),
    )


async def _read_settings(engine: AsyncEngine) -> dict[str, object]:
    async with create_session_factory(engine)() as session:
        settings = (await session.scalars(select(ApplicationSetting))).all()
    return {setting.setting_key: setting.setting_value for setting in settings}


async def test_get_settings_returns_30_days_without_a_saved_value(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act
    response = await server_error_client.get(SETTINGS_ROUTE_PATH, headers=admin_header)

    # Assert: reading writes nothing.
    assert response.status_code == 200
    assert response.json() == {"recrawl_interval_days": 30}
    assert await _read_settings(test_database_engine) == {}


async def test_get_settings_returns_the_saved_value(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await _save_interval(test_database_engine, 14)

    # Act
    response = await server_error_client.get(SETTINGS_ROUTE_PATH, headers=admin_header)

    # Assert
    assert response.status_code == 200
    assert response.json() == {"recrawl_interval_days": 14}


@pytest.mark.parametrize("new_interval", [1, 14, 365])
@pytest.mark.parametrize(
    ("saved_interval", "old_interval"),
    [(None, 30), (7, 7)],
    ids=["first-change", "later-change"],
)
async def test_change_settings_saves_and_logs_the_new_value(
    saved_interval: int | None,
    old_interval: int,
    new_interval: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    if saved_interval is not None:
        await _save_interval(test_database_engine, saved_interval)

    # Act
    response = await server_error_client.patch(
        SETTINGS_ROUTE_PATH,
        json={"recrawl_interval_days": new_interval},
        headers=admin_header,
    )

    # Assert: the first change logs the default as the old value.
    assert response.status_code == 200
    assert response.json() == {"recrawl_interval_days": new_interval}
    assert await _read_settings(test_database_engine) == {INTERVAL_KEY: new_interval}
    assert await read_audit_rows(test_database_engine, admin_user_id) == [
        {
            "action_type": "update",
            "target_table": "application_settings",
            "target_id": INTERVAL_KEY,
            "change_details": {
                "recrawl_interval_days": {"old": old_interval, "new": new_interval}
            },
        }
    ]


@pytest.mark.parametrize(
    ("saved_interval", "request_body", "expected_interval"),
    [
        (None, {}, 30),
        (None, {"recrawl_interval_days": 30}, 30),
        (14, {}, 14),
        (14, {"recrawl_interval_days": 14}, 14),
    ],
)
async def test_change_settings_logs_nothing_without_a_new_value(
    saved_interval: int | None,
    request_body: dict[str, object],
    expected_interval: int,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    if saved_interval is not None:
        await _save_interval(test_database_engine, saved_interval)
    settings_before = await _read_settings(test_database_engine)

    # Act
    response = await server_error_client.patch(
        SETTINGS_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 200
    assert response.json() == {"recrawl_interval_days": expected_interval}
    assert await _read_settings(test_database_engine) == settings_before
    assert await read_audit_rows(test_database_engine, admin_user_id) == []


@pytest.mark.parametrize(
    ("request_body", "pointer", "code"),
    [
        ({"recrawl_interval_days": 0}, "/recrawl_interval_days", "out_of_range"),
        ({"recrawl_interval_days": 366}, "/recrawl_interval_days", "out_of_range"),
        ({"recrawl_interval_days": "14"}, "/recrawl_interval_days", "invalid_format"),
        ({"recrawl_interval_days": 14.0}, "/recrawl_interval_days", "invalid_format"),
        ({"recrawl_interval_days": True}, "/recrawl_interval_days", "invalid_format"),
        ({"recrawl_interval_days": None}, "/recrawl_interval_days", "invalid_format"),
        ({"other_setting": 1}, "/other_setting", "invalid_format"),
    ],
)
async def test_change_settings_returns_422_for_wrong_value(
    request_body: dict[str, object],
    pointer: str,
    code: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    # Act
    response = await server_error_client.patch(
        SETTINGS_ROUTE_PATH, json=request_body, headers=admin_header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [(pointer, code)]
    assert await _read_settings(test_database_engine) == {}


@pytest.mark.parametrize("method", ["GET", "PATCH"])
@pytest.mark.parametrize("broken_value", [0, 366, "14", 14.5, True, [14]])
async def test_settings_return_500_for_a_broken_saved_value(
    broken_value: object,
    method: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Arrange: only a change by hand in the database can write such a value.
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    await _save_interval(test_database_engine, broken_value)

    # Act
    response = await server_error_client.request(
        method,
        SETTINGS_ROUTE_PATH,
        json={"recrawl_interval_days": 7} if method == "PATCH" else None,
        headers=admin_header,
    )

    # Assert: no silent 30, and nothing overwrites the broken value.
    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"
    assert await _read_settings(test_database_engine) == {INTERVAL_KEY: broken_value}


async def test_change_settings_keeps_the_old_value_when_the_audit_entry_fails(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange
    _, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )

    async def fail_to_write(*_arguments: object) -> None:
        raise RuntimeError("The audit entry cannot be written.")

    monkeypatch.setattr(admin_repository, "add_admin_audit_log", fail_to_write)

    # Act
    response = await server_error_client.patch(
        SETTINGS_ROUTE_PATH, json={"recrawl_interval_days": 7}, headers=admin_header
    )

    # Assert
    assert response.status_code == 500
    assert await _read_settings(test_database_engine) == {}


@pytest.mark.parametrize(
    ("new_interval", "expected_changes"),
    [(7, []), (9, [{"recrawl_interval_days": {"old": 7, "new": 9}}])],
    ids=["same-value", "other-value"],
)
async def test_change_settings_waits_for_the_change_of_another_admin(
    new_interval: int,
    expected_changes: list[object],
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(AUDIT_STORY)

    # Arrange: another admin has saved the first value, but not committed it.
    admin_user_id, admin_header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    async with create_session_factory(test_database_engine)() as other_session:
        other_session.add(ApplicationSetting(setting_key=INTERVAL_KEY, setting_value=7))
        await other_session.flush()

        # Act
        waiting_request = asyncio.create_task(
            server_error_client.patch(
                SETTINGS_ROUTE_PATH,
                json={"recrawl_interval_days": new_interval},
                headers=admin_header,
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await other_session.commit()
    response = await waiting_request

    # Assert: the entry has the value of the other admin as the old value, not
    # the default 30.
    assert response.status_code == 200
    assert await _read_settings(test_database_engine) == {INTERVAL_KEY: new_interval}
    audit_rows = await read_audit_rows(test_database_engine, admin_user_id)
    assert [row.get("change_details") for row in audit_rows] == expected_changes
