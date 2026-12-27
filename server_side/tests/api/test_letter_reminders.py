"""API tests: the reminders follow a new deadline (T-317, API_DESIGN §4.5).

Today is 5 December 2026, and the setting of the user is 7, 3 and 1 days.
"""

import asyncio
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.core.security import AccountDeletedError, InvalidTokenError
from app.features.letters.models import Letter
from app.features.notifications import repository as notifications_repository
from app.features.notifications.models import Reminder
from app.features.users.constants import AccountStatus
from app.features.users.models import User
from app.features.users.service import lock_notification_settings
from tests.support.authenticated_requests import NOW, save_user
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.letter_requests import LETTERS_ROUTE_PATH, save_letter_user
from tests.support.manual_clock import ManualClock
from tests.support.reminder_rows import (
    read_reminder_versions,
    read_reminders,
    save_letter_with_reminders,
)

pytestmark = [allure.feature("notifications")]

RESCHEDULE_STORY = "N-03"
OWNERSHIP_STORY = "API_DESIGN §2.3"

AI_DATE = date(2026, 12, 20)
USER_DATE = date(2026, 12, 15)
OLD_ROWS = {
    date(2026, 12, 8): "scheduled",
    date(2026, 12, 12): "sent",
    date(2026, 12, 14): "canceled",
}


async def _save_letter(
    engine: AsyncEngine,
    user_id: UUID,
    processing_status: str = "ready",
    rows: Mapping[date, str] = OLD_ROWS,
    user_deadline: date = USER_DATE,
) -> UUID:
    return await save_letter_with_reminders(
        engine,
        user_id,
        rows,
        processing_status,
        extracted_deadline=AI_DATE,
        user_deadline=user_deadline,
    )


@pytest.mark.parametrize(
    ("body", "expected_rows"),
    [
        (
            {"user_deadline": "2026-12-24"},
            {
                12: "sent",
                14: "canceled",
                17: "scheduled",
                21: "scheduled",
                23: "scheduled",
            },
        ),
        # The sent reminder of the 12th blocks a second one on this day.
        (
            {"user_deadline": "2026-12-19"},
            {12: "sent", 14: "canceled", 16: "scheduled", 18: "scheduled"},
        ),
        # Without a date of the user, the date of the AI counts: 20 December.
        (
            {"user_deadline": None},
            {
                12: "sent",
                13: "scheduled",
                14: "canceled",
                17: "scheduled",
                19: "scheduled",
            },
        ),
        ({"user_deadline": "2026-12-05"}, {12: "sent", 14: "canceled"}),
        ({"user_deadline": "2025-01-31"}, {12: "sent", 14: "canceled"}),
    ],
    ids=["later", "day_already_used", "null", "today", "in_the_past"],
)
async def test_update_letter_moves_the_scheduled_reminders(
    body: dict[str, str | None],
    expected_rows: dict[int, str],
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RESCHEDULE_STORY)

    # Arrange: a read-only user may do this too (PRD B-09). The second letter
    # must stay.
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )
    letter_id = await _save_letter(test_database_engine, user_id)
    second_letter_id = await _save_letter(test_database_engine, user_id)

    # Act
    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", json=body, headers=header
    )

    # Assert
    assert response.status_code == 200
    assert await read_reminders(test_database_engine, letter_id) == {
        date(2026, 12, day): status for day, status in expected_rows.items()
    }
    assert await read_reminders(test_database_engine, second_letter_id) == OLD_ROWS


@pytest.mark.parametrize("body", [{"user_deadline": "2026-12-12"}, {}])
async def test_update_letter_with_the_same_date_changes_no_reminder(
    body: dict[str, str],
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RESCHEDULE_STORY)

    # Arrange: the daily job has not taken the reminder of today yet.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    rows = {
        date(2026, 12, 5): "scheduled",
        date(2026, 12, 9): "scheduled",
        date(2026, 12, 11): "scheduled",
    }
    letter_id = await _save_letter(
        test_database_engine, user_id, rows=rows, user_deadline=date(2026, 12, 12)
    )
    versions_before = await read_reminder_versions(test_database_engine, letter_id)

    # Act
    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}", json=body, headers=header
    )

    # Assert: the same rows, not new ones with the same days.
    assert response.status_code == 200
    assert await read_reminders(test_database_engine, letter_id) == rows
    versions_after = await read_reminder_versions(test_database_engine, letter_id)
    assert versions_after == versions_before


async def test_update_letter_uses_the_day_in_berlin(
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("N-02")

    # Arrange: in Berlin it is already 5 December, in UTC still the 4th. The
    # token of the test starts at noon of the 5th, so only the clock of the
    # reminders is moved, not the one of the login.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter(test_database_engine, user_id, rows={})
    access_level_application.state.clock = ManualClock(
        datetime(2026, 12, 4, 23, 30, tzinfo=UTC)
    )

    # Act
    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}",
        json={"user_deadline": "2026-12-12"},
        headers=header,
    )

    # Assert: no reminder for the 5th, because this is today.
    assert response.status_code == 200
    assert list(await read_reminders(test_database_engine, letter_id)) == [
        date(2026, 12, 9),
        date(2026, 12, 11),
    ]


@pytest.mark.parametrize("processing_status", ["queued", "processing", "failed"])
async def test_refused_change_of_the_deadline_changes_no_reminder(
    processing_status: str,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(RESCHEDULE_STORY)
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter(test_database_engine, user_id, processing_status)

    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}",
        json={"user_deadline": "2026-12-24"},
        headers=header,
    )

    assert response.status_code == 409
    assert await read_reminders(test_database_engine, letter_id) == OLD_ROWS


async def test_foreign_letter_keeps_its_deadline_and_its_reminders(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)
    _, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    foreign_letter_id = await _save_letter(test_database_engine, other_user_id)

    response = await access_level_client.patch(
        f"{LETTERS_ROUTE_PATH}/{foreign_letter_id}",
        json={"user_deadline": "2026-12-24"},
        headers=header,
    )

    assert response.status_code == 404
    assert await read_reminders(test_database_engine, foreign_letter_id) == OLD_ROWS


async def test_failure_in_the_middle_undoes_deadline_and_reminders(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("RULES §4.2")

    # Arrange: the old reminder is deleted already when the step after it fails.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter(test_database_engine, user_id)
    scheduled_counts: list[int] = []

    async def fail_after_the_delete(database_session: AsyncSession, *_: object) -> None:
        rows = await database_session.scalars(
            select(Reminder.id).where(
                Reminder.letter_id == letter_id,
                Reminder.reminder_status == "scheduled",
            )
        )
        scheduled_counts.append(len(rows.all()))
        message = "invented failure"
        raise RuntimeError(message)

    monkeypatch.setattr(
        notifications_repository, "add_scheduled_reminders", fail_after_the_delete
    )

    # Act
    response = await server_error_client.patch(
        f"{LETTERS_ROUTE_PATH}/{letter_id}",
        json={"user_deadline": "2026-12-24"},
        headers=header,
    )

    # Assert
    assert response.status_code == 500
    assert scheduled_counts == [0]
    assert await read_reminders(test_database_engine, letter_id) == OLD_ROWS
    async with create_session_factory(test_database_engine)() as session:
        assert await session.scalar(select(Letter.user_deadline)) == USER_DATE


async def test_letter_deleted_during_the_change_leaves_nothing(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter(test_database_engine, user_id)

    # Act: the change waits for a deletion that is not saved yet.
    async with create_session_factory(test_database_engine)() as session:
        await session.execute(delete(Letter).where(Letter.id == letter_id))
        request = asyncio.create_task(
            access_level_client.patch(
                f"{LETTERS_ROUTE_PATH}/{letter_id}",
                json={"user_deadline": "2026-12-24"},
                headers=header,
            )
        )
        await wait_until_a_statement_waits(test_database_engine)
        await session.commit()
    response = await request

    # Assert
    assert response.status_code == 404
    assert await read_reminders(test_database_engine, letter_id) == {}


async def test_settings_of_a_missing_or_deleted_account_are_refused(
    test_database_engine: AsyncEngine,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")
    deleted_user_ids = [
        await save_user(test_database_engine, account_status)
        for account_status in (AccountStatus.DELETED, AccountStatus.PURGED)
    ]

    async with create_session_factory(test_database_engine)() as session:
        for is_shared in (True, False):
            with pytest.raises(InvalidTokenError):
                await lock_notification_settings(session, uuid4(), is_shared=is_shared)
            for user_id in deleted_user_ids:
                with pytest.raises(AccountDeletedError):
                    await lock_notification_settings(
                        session, user_id, is_shared=is_shared
                    )


async def test_two_letters_of_one_user_can_change_together(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-228")

    # Arrange: the first request writes the day of the last activity.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_id = await _save_letter(test_database_engine, user_id)
    path = f"{LETTERS_ROUTE_PATH}/{letter_id}"
    assert (await access_level_client.get(path, headers=header)).status_code == 200

    # Act: another change of this user holds its lock and is not finished.
    async with create_session_factory(test_database_engine)() as session:
        await lock_notification_settings(session, user_id, is_shared=True)
        request = asyncio.create_task(
            access_level_client.patch(
                path, json={"user_deadline": "2026-12-24"}, headers=header
            )
        )
        await asyncio.wait({request}, timeout=5)
        is_finished_before_the_other_change = request.done()
    response = await request

    # Assert
    assert is_finished_before_the_other_change
    assert response.status_code == 200


async def test_two_changes_with_an_outdated_last_login_never_deadlock(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-228")

    # Arrange: both requests must write the day of the last activity.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    letter_ids = [await _save_letter(test_database_engine, user_id) for _ in range(2)]
    async with create_session_factory(test_database_engine).begin() as session:
        await session.execute(
            update(User)
            .where(User.id == user_id)
            .values(last_login_at=NOW - timedelta(days=2))
        )

    # Act: both requests have read the old value and wait for the same user row.
    async with create_session_factory(test_database_engine)() as session:
        await lock_notification_settings(session, user_id, is_shared=False)
        requests = [
            asyncio.create_task(
                server_error_client.patch(
                    f"{LETTERS_ROUTE_PATH}/{letter_id}",
                    json={"user_deadline": "2026-12-24"},
                    headers=header,
                )
            )
            for letter_id in letter_ids
        ]
        await wait_until_a_statement_waits(test_database_engine, statement_count=2)
    responses = await asyncio.gather(*requests)

    # Assert: the exclusive lock of the last activity comes before the shared one.
    assert [response.status_code for response in responses] == [200, 200]
    for letter_id in letter_ids:
        assert await read_reminders(test_database_engine, letter_id) == {
            date(2026, 12, 12): "sent",
            date(2026, 12, 14): "canceled",
            date(2026, 12, 17): "scheduled",
            date(2026, 12, 21): "scheduled",
            date(2026, 12, 23): "scheduled",
        }
    async with create_session_factory(test_database_engine)() as session:
        assert (await session.get_one(User, user_id)).last_login_at == NOW
