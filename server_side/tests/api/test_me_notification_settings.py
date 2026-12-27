"""API tests: `PATCH /api/v1/me/notification-settings` (T-318, API_DESIGN §4.3).

Today is 5 December 2026. The saved settings are: email on, push off, and 7, 3
and 1 days. The user has no plan, so every test runs with a read-only account
(PRD B-09).
"""

import asyncio
from datetime import date
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.letters.models import Letter
from app.features.notifications import repository as notifications_repository
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.own_account_requests import (
    build_fresh_login_header,
    request_own_account,
    save_encrypted_user_for_application,
)
from tests.support.problem_details import read_field_errors, read_problem_code
from tests.support.reminder_rows import (
    read_reminder_versions,
    read_reminders,
    save_letter_with_reminders,
)
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("notifications")]

SETTINGS_STORY = "N-03"
SETTINGS_ROUTE_PATH = "/api/v1/me/notification-settings"
DAYS_FIELD = "reminder_days_before_deadline"
DAYS_POINTER = f"/{DAYS_FIELD}"

SAVED_SETTINGS = {
    "reminder_email_enabled": True,
    "reminder_push_enabled": False,
    DAYS_FIELD: [7, 3, 1],
}
DEADLINE = date(2026, 12, 20)
OPEN_ROWS = {
    date(2026, 12, 13): "scheduled",
    date(2026, 12, 17): "scheduled",
    date(2026, 12, 19): "scheduled",
}


@pytest.fixture
async def account_id(
    access_level_application: FastAPI, test_database_engine: AsyncEngine
) -> UUID:
    """Save an active account with real encrypted values.

    Args:
        access_level_application: The app; it gets the test keys.
        test_database_engine: The engine for the TestDB.

    Returns:
        The id of the account.
    """
    return await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.ACTIVE,
        "reminders",
    )


async def _read_saved_days(engine: AsyncEngine, user_id: UUID) -> list[int]:
    async with create_session_factory(engine)() as session:
        days = await session.scalar(
            select(User.reminder_days_before_deadline).where(User.id == user_id)
        )
        return days or []


@pytest.mark.parametrize(
    ("body", "changed_settings"),
    [
        ({}, {}),
        ({"reminder_email_enabled": False}, {"reminder_email_enabled": False}),
        ({"reminder_push_enabled": True}, {"reminder_push_enabled": True}),
        ({DAYS_FIELD: [1, 60, 14]}, {DAYS_FIELD: [60, 14, 1]}),
        ({DAYS_FIELD: list(range(1, 61))}, {DAYS_FIELD: list(range(60, 0, -1))}),
        (
            {
                "reminder_email_enabled": False,
                "reminder_push_enabled": True,
                DAYS_FIELD: [2],
            },
            {
                "reminder_email_enabled": False,
                "reminder_push_enabled": True,
                DAYS_FIELD: [2],
            },
        ),
    ],
    ids=["empty_body", "email", "push", "days", "all_60_days", "all_fields"],
)
async def test_settings_change_only_the_sent_fields(
    body: dict[str, object],
    changed_settings: dict[str, object],
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Act
    response = await access_level_client.patch(
        SETTINGS_ROUTE_PATH,
        json=body,
        headers=build_fresh_login_header(signing_key, account_id),
    )

    # Assert: the answer is the same as in `GET /me`.
    assert response.status_code == 200
    assert response.json() == SAVED_SETTINGS | changed_settings
    own_account = await request_own_account(
        access_level_client, signing_key, account_id
    )
    assert own_account.json().get("is_read_only") is True
    assert own_account.json().get("notification_settings") == response.json()


@pytest.mark.parametrize(
    ("body", "expected_field_errors"),
    [
        ({DAYS_FIELD: None}, [(DAYS_POINTER, "invalid_format")]),
        (
            {"reminder_email_enabled": None},
            [("/reminder_email_enabled", "invalid_format")],
        ),
        (
            {"reminder_push_enabled": None},
            [("/reminder_push_enabled", "invalid_format")],
        ),
        (
            {"reminder_email_enabled": 1},
            [("/reminder_email_enabled", "invalid_format")],
        ),
        (
            {"reminder_push_enabled": "true"},
            [("/reminder_push_enabled", "invalid_format")],
        ),
        ({DAYS_FIELD: []}, [(DAYS_POINTER, "too_short")]),
        ({DAYS_FIELD: [*range(1, 61), 1]}, [(DAYS_POINTER, "too_long")]),
        ({DAYS_FIELD: [7, 0]}, [(f"{DAYS_POINTER}/1", "out_of_range")]),
        ({DAYS_FIELD: [61]}, [(f"{DAYS_POINTER}/0", "out_of_range")]),
        ({DAYS_FIELD: [-1]}, [(f"{DAYS_POINTER}/0", "out_of_range")]),
        ({DAYS_FIELD: [3, 7, 3]}, [(DAYS_POINTER, "invalid_format")]),
        ({DAYS_FIELD: ["7"]}, [(f"{DAYS_POINTER}/0", "invalid_format")]),
        ({DAYS_FIELD: [7.0]}, [(f"{DAYS_POINTER}/0", "invalid_format")]),
        ({DAYS_FIELD: [True]}, [(f"{DAYS_POINTER}/0", "invalid_format")]),
        ({DAYS_FIELD: [None]}, [(f"{DAYS_POINTER}/0", "invalid_format")]),
        ({DAYS_FIELD: 7}, [(DAYS_POINTER, "invalid_format")]),
        (
            {DAYS_FIELD: [2], "reminder_sms_enabled": True},
            [("/reminder_sms_enabled", "invalid_format")],
        ),
    ],
    ids=[
        "days_null",
        "email_null",
        "push_null",
        "email_as_number",
        "push_as_text",
        "no_day",
        "61_values",
        "zero",
        "61",
        "negative",
        "day_twice",
        "day_as_text",
        "day_with_a_point",
        "day_as_true",
        "day_as_null",
        "no_list",
        "unknown_field",
    ],
)
async def test_wrong_settings_are_refused_and_change_nothing(
    body: dict[str, object],
    expected_field_errors: list[tuple[str, str]],
    access_level_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
) -> None:
    allure.dynamic.story("API_DESIGN §3.3")

    # Act
    response = await access_level_client.patch(
        SETTINGS_ROUTE_PATH,
        json=body,
        headers=build_fresh_login_header(signing_key, account_id),
    )

    # Assert
    assert response.status_code == 422
    assert read_problem_code(response) == "validation_failed"
    assert read_field_errors(response) == expected_field_errors
    own_account = await request_own_account(
        access_level_client, signing_key, account_id
    )
    assert own_account.json().get("notification_settings") == SAVED_SETTINGS


async def test_settings_need_a_login(access_level_client: httpx.AsyncClient) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await access_level_client.patch(SETTINGS_ROUTE_PATH, json={})

    assert response.status_code == 401


async def test_new_days_change_the_reminders_of_all_open_letters(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    other_account_id = await save_encrypted_user_for_application(
        access_level_application,
        test_database_engine,
        AccountStatus.ACTIVE,
        "other-reminders",
    )

    # Arrange: one row for each kind of letter: the deadline of the AI and of
    # the user, the rows before, and the days that must be there afterwards.
    final_rows = {
        date(2026, 12, 13): "sent",
        date(2026, 12, 18): "canceled",
        date(2026, 12, 19): "scheduled",
    }
    due_row = {date(2026, 12, 3): "scheduled"}
    cases = [
        (account_id, DEADLINE, None, OPEN_ROWS, {10: "scheduled", 18: "scheduled"}),
        (
            account_id,
            DEADLINE,
            date(2026, 12, 30),
            {},
            {20: "scheduled", 28: "scheduled"},
        ),
        # A sent day and a canceled day stay, and no second row comes on them.
        (
            account_id,
            None,
            DEADLINE,
            final_rows,
            {10: "scheduled", 13: "sent", 18: "canceled"},
        ),
        # The job cancels what is left of a deadline of today.
        (account_id, None, date(2026, 12, 5), due_row, {3: "scheduled"}),
        (account_id, None, None, {}, {}),
        (
            other_account_id,
            DEADLINE,
            None,
            OPEN_ROWS,
            {13: "scheduled", 17: "scheduled", 19: "scheduled"},
        ),
    ]
    letter_ids = [
        await save_letter_with_reminders(
            test_database_engine,
            owner_id,
            rows,
            extracted_deadline=extracted_deadline,
            user_deadline=user_deadline,
        )
        for owner_id, extracted_deadline, user_deadline, rows, _ in cases
    ]

    # Act
    response = await server_error_client.patch(
        SETTINGS_ROUTE_PATH,
        json={DAYS_FIELD: [2, 10]},
        headers=build_fresh_login_header(signing_key, account_id),
    )

    # Assert
    assert response.status_code == 200
    saved_rows = [
        await read_reminders(test_database_engine, letter_id)
        for letter_id in letter_ids
    ]
    assert saved_rows == [
        {date(2026, 12, day): status for day, status in expected_rows.items()}
        for *_, expected_rows in cases
    ]
    assert await _read_saved_days(test_database_engine, other_account_id) == [7, 3, 1]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"reminder_email_enabled": False, "reminder_push_enabled": True},
        {DAYS_FIELD: [1, 3, 7]},
    ],
    ids=["empty_body", "only_the_switches", "same_days_in_another_order"],
)
async def test_settings_without_new_days_touch_no_reminder(
    body: dict[str, object],
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Arrange: this row does not fit, so any update of the reminders deletes it.
    letter_id = await save_letter_with_reminders(
        test_database_engine,
        account_id,
        {date(2026, 12, 15): "scheduled"},
        extracted_deadline=DEADLINE,
    )
    versions_before = await read_reminder_versions(test_database_engine, letter_id)

    # Act
    response = await access_level_client.patch(
        SETTINGS_ROUTE_PATH,
        json=body,
        headers=build_fresh_login_header(signing_key, account_id),
    )

    # Assert
    assert response.status_code == 200
    versions_after = await read_reminder_versions(test_database_engine, letter_id)
    assert versions_after == versions_before


async def test_number_of_statements_is_the_same_for_many_letters(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
) -> None:
    allure.dynamic.story("API_DESIGN §4.3")
    header = build_fresh_login_header(signing_key, account_id)
    statement_counts: list[int] = []
    # The first request also writes the day of the last activity.
    await access_level_client.patch(SETTINGS_ROUTE_PATH, json={}, headers=header)

    for new_letter_count, days in ((1, [9, 4]), (24, [8, 2])):
        for _ in range(new_letter_count):
            await save_letter_with_reminders(
                test_database_engine,
                account_id,
                OPEN_ROWS,
                extracted_deadline=DEADLINE,
            )
        with record_sql_statements(test_database_engine, "") as statements:
            response = await access_level_client.patch(
                SETTINGS_ROUTE_PATH, json={DAYS_FIELD: days}, headers=header
            )
        assert response.status_code == 200
        statement_counts.append(len(statements))

    # Two for the login, then: lock and update the user, read the letters, and
    # read, delete and add the reminders.
    assert statement_counts == [8, 8]


async def test_failure_in_the_middle_undoes_settings_and_reminders(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("RULES §4.2")
    letter_id = await save_letter_with_reminders(
        test_database_engine, account_id, OPEN_ROWS, extracted_deadline=DEADLINE
    )

    # Arrange: the old rows are deleted already when this step fails.
    async def fail(*_: object) -> None:
        message = "invented failure"
        raise RuntimeError(message)

    monkeypatch.setattr(notifications_repository, "add_scheduled_reminders", fail)

    # Act
    response = await server_error_client.patch(
        SETTINGS_ROUTE_PATH,
        json={DAYS_FIELD: [10]},
        headers=build_fresh_login_header(signing_key, account_id),
    )

    # Assert
    assert response.status_code == 500
    assert await read_reminders(test_database_engine, letter_id) == OPEN_ROWS
    assert await _read_saved_days(test_database_engine, account_id) == [7, 3, 1]


async def test_letter_deleted_during_the_change_of_the_days_is_left_out(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    deleted_letter_id, other_letter_id = [
        await save_letter_with_reminders(
            test_database_engine, account_id, {}, extracted_deadline=DEADLINE
        )
        for _ in range(2)
    ]

    # Act: the change waits for a deletion that is not saved yet.
    async with create_session_factory(test_database_engine)() as session:
        await session.execute(delete(Letter).where(Letter.id == deleted_letter_id))
        request = asyncio.create_task(
            server_error_client.patch(
                SETTINGS_ROUTE_PATH,
                json={DAYS_FIELD: [10]},
                headers=build_fresh_login_header(signing_key, account_id),
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await session.commit()
    response = await request

    # Assert
    assert response.status_code == 200
    assert await read_reminders(test_database_engine, deleted_letter_id) == {}
    assert await read_reminders(test_database_engine, other_letter_id) == {
        date(2026, 12, 10): "scheduled"
    }


async def test_account_deleted_during_the_change_keeps_its_settings(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    account_id: UUID,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")
    header = build_fresh_login_header(signing_key, account_id)
    # Now the next request writes nothing before it waits for the lock.
    await access_level_client.patch(SETTINGS_ROUTE_PATH, json={}, headers=header)

    # Act: the change waits for a deletion that is not saved yet.
    async with create_session_factory(test_database_engine)() as session:
        await session.execute(
            update(User)
            .where(User.id == account_id)
            .values(account_status=AccountStatus.DELETED)
        )
        request = asyncio.create_task(
            access_level_client.patch(
                SETTINGS_ROUTE_PATH, json={DAYS_FIELD: [10]}, headers=header
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await session.commit()
    response = await request

    # Assert
    assert response.status_code == 403
    assert read_problem_code(response) == "account_deleted"
    assert await _read_saved_days(test_database_engine, account_id) == [7, 3, 1]
