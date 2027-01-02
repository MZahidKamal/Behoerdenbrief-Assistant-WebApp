"""API tests: export the own data (T-339, API_DESIGN §1.8, §4.3).

Whoever has a token gets the file. So the most important question of many tests
is whether a token was created at all.
"""

import asyncio
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.core.file_storage import store_encrypted_file_at_path
from app.features.users import data_export_repository
from app.features.users.constants import EXPORT_USER_DATA_TASK_NAME
from app.features.users.models import DataExport
from app.integrations.storage.base import StorageBucket
from tests.factories.data_exports import build_data_export, build_data_export_file
from tests.support.allure_stories import story
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.database_rows import save_and_commit_rows
from tests.support.in_memory_download_token_store import InMemoryDownloadTokenStore
from tests.support.letter_requests import save_letter_user
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.recorded_task_sender import RecordedTaskSender

pytestmark = [allure.feature("users")]

START_STORY = "PRD H-06 (start)"
LIST_STORY = "PRD H-06 (list)"
DOWNLOAD_STORY = "API_DESIGN §1.8"
OWNERSHIP_STORY = "API_DESIGN §2.3"

EXPORTS_PATH = "/api/v1/me/data-exports"
LATER = NOW + timedelta(days=1)


@pytest.fixture
def token_store(access_level_application: FastAPI) -> InMemoryDownloadTokenStore:
    """Give the app an empty token store in memory."""
    token_store = InMemoryDownloadTokenStore()
    access_level_application.state.download_token_store = token_store
    return token_store


async def _save_export(
    engine: AsyncEngine,
    user_id: UUID,
    export_status: str = "ready",
    *,
    part_count: int = 0,
    **column_values: object,
) -> tuple[UUID, list[str]]:
    # Return the export id and the places of its files, in part order.
    if export_status == "ready":
        column_values = {"expires_at": LATER} | column_values
    export_id = uuid4()
    files = [
        build_data_export_file(export_id, number, size_bytes=1_000 + number)
        for number in range(1, part_count + 1)
    ]
    storage_paths = [file.storage_path for file in files]
    await save_and_commit_rows(
        engine,
        build_data_export(user_id, export_status, id=export_id, **column_values),
        *files,
    )
    return export_id, storage_paths


async def _list_export_rows(engine: AsyncEngine) -> list[UUID]:
    async with create_session_factory(engine)() as session:
        return list(await session.scalars(select(DataExport.id)))


async def _create_token(
    client: httpx.AsyncClient,
    header: dict[str, str],
    export_id: UUID,
    body: object,
) -> httpx.Response:
    return await client.post(
        f"{EXPORTS_PATH}/{export_id}/download-token", headers=header, json=body
    )


@story(START_STORY)
@pytest.mark.parametrize("is_read_only", [False, True])
async def test_start_saves_the_export_and_sends_its_task(
    is_read_only: bool,
    access_level_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """A read-only account can take its data with it too."""
    _, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=is_read_only
    )

    response = await access_level_client.post(EXPORTS_PATH, headers=header)

    assert response.status_code == 202
    [export_id] = await _list_export_rows(test_database_engine)
    assert response.json() == {
        "id": str(export_id),
        "export_status": "queued",
        "created_at": response.json().get("created_at"),
        "expires_at": None,
        "parts": [],
    }
    assert task_sender.sent_tasks == [(EXPORT_USER_DATA_TASK_NAME, export_id)]


@story(START_STORY)
@pytest.mark.parametrize("export_status", ["queued", "processing"])
async def test_start_gives_the_open_export_back(
    export_status: str,
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """It costs nothing, so also ten clicks do not reach the limit."""
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    export_id, _ = await _save_export(test_database_engine, user_id, export_status)

    # Ten on purpose: after five calls on one connection Postgres may plan the
    # insert without its values, and then it must still find the partial index.
    responses = [
        await server_error_client.post(EXPORTS_PATH, headers=header) for _ in range(10)
    ]

    assert {response.status_code for response in responses} == {202}
    assert {response.json().get("id") for response in responses} == {str(export_id)}
    assert responses[0].json().get("export_status") == export_status
    assert await _list_export_rows(test_database_engine) == [export_id]
    assert task_sender.sent_tasks == []


@story(START_STORY)
async def test_requests_at_the_same_moment_start_only_one_export(
    server_error_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """The database decides which one is the first."""
    _, header = await save_letter_user(test_database_engine, signing_key)

    responses = await asyncio.gather(
        *(server_error_client.post(EXPORTS_PATH, headers=header) for _ in range(4))
    )

    [export_id] = await _list_export_rows(test_database_engine)
    assert [response.status_code for response in responses] == [202] * 4
    assert {response.json().get("id") for response in responses} == {str(export_id)}
    assert task_sender.sent_tasks == [(EXPORT_USER_DATA_TASK_NAME, export_id)]


@story(START_STORY)
async def test_start_tries_again_when_the_open_export_has_just_ended(
    access_level_client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """The insert met an open export, but the next read finds none."""
    _, header = await save_letter_user(test_database_engine, signing_key)
    add_queued_export = data_export_repository.add_queued_export
    calls: list[UUID] = []

    async def meet_an_open_export_first(
        session: AsyncSession, user_id: UUID
    ) -> DataExport | None:
        calls.append(user_id)
        return None if len(calls) == 1 else await add_queued_export(session, user_id)

    monkeypatch.setattr(
        data_export_repository, "add_queued_export", meet_an_open_export_first
    )

    response = await access_level_client.post(EXPORTS_PATH, headers=header)

    assert response.status_code == 202
    assert len(calls) == 2
    assert len(await _list_export_rows(test_database_engine)) == 1


@story(START_STORY)
async def test_the_fourth_new_export_of_a_day_is_refused(
    access_level_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """The refused one leaves no row, and another user is not affected."""
    _, header = await save_letter_user(test_database_engine, signing_key)
    _, other_header = await save_letter_user(test_database_engine, signing_key)

    status_codes = []
    for _ in range(4):
        response = await access_level_client.post(EXPORTS_PATH, headers=header)
        status_codes.append(response.status_code)
        async with create_session_factory(test_database_engine).begin() as session:
            for data_export in await session.scalars(select(DataExport)):
                data_export.export_status = "failed"
                data_export.error_code = "internal_error"
    other_response = await access_level_client.post(EXPORTS_PATH, headers=other_header)

    assert status_codes == [202, 202, 202, 429]
    assert other_response.status_code == 202
    assert len(await _list_export_rows(test_database_engine)) == 4
    assert len(task_sender.sent_tasks) == 4


@story(LIST_STORY)
async def test_the_list_has_the_newest_first_and_parts_only_for_ready(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """An export whose time is over is `expired`, also before the hourly job."""
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    await _save_export(test_database_engine, other_user_id, part_count=1)
    rows: list[dict[str, Any]] = [
        {"export_status": "failed"},
        {"export_status": "ready", "expires_at": NOW},
        {"export_status": "ready", "expires_at": NOW + timedelta(seconds=1)},
        {"export_status": "processing"},
    ]
    export_ids = []
    for days, values in enumerate(rows):
        export_id, _ = await _save_export(
            test_database_engine,
            user_id,
            part_count=2,
            created_at=NOW - timedelta(days=9 - days),
            **values,
        )
        export_ids.append(str(export_id))

    response = await access_level_client.get(EXPORTS_PATH, headers=header)

    assert response.status_code == 200
    items = response.json().get("items")
    assert [
        (item.get("id"), item.get("export_status"), len(item.get("parts")))
        for item in items
    ] == [
        (export_ids[3], "processing", 0),
        (export_ids[2], "ready", 2),
        (export_ids[1], "expired", 0),
        (export_ids[0], "failed", 0),
    ]
    assert items[1] == {
        "id": export_ids[2],
        "export_status": "ready",
        "created_at": "2026-11-28T12:00:00Z",
        "expires_at": "2026-12-05T12:00:01Z",
        "parts": [
            {"part_number": 1, "size_bytes": 1_001},
            {"part_number": 2, "size_bytes": 1_002},
        ],
    }


@story(DOWNLOAD_STORY)
async def test_a_token_opens_exactly_the_part_that_was_asked_for(
    token_store: InMemoryDownloadTokenStore,
    access_level_application: FastAPI,
    access_level_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """The browser saves the decrypted file with its day and number, once."""
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, is_read_only=True
    )
    export_id, storage_paths = await _save_export(
        test_database_engine,
        user_id,
        part_count=2,
        # Already the next day in Berlin.
        created_at=NOW.replace(day=1, hour=23, minute=30),
    )
    for number, storage_path in enumerate(storage_paths, start=1):
        await store_encrypted_file_at_path(
            f"part {number}".encode(),
            StorageBucket.EXPORTS,
            storage_path,
            storage_adapter=storage_adapter,
            encryption_keys=access_level_application.state.encryption_keys,
        )

    response = await _create_token(
        access_level_client, header, export_id, {"part_number": 2}
    )
    download_url = response.json().get("download_url")
    download = await access_level_client.get(download_url)
    second_download = await access_level_client.get(download_url)

    assert response.status_code == 200
    assert (download.status_code, download.content) == (200, b"part 2")
    assert download.headers.get("Content-Type") == "application/zip"
    assert download.headers.get("Content-Disposition") == (
        'attachment; filename="behoerdenbrief-data-2026-12-02-part-2-of-2.zip"'
    )
    assert second_download.status_code == 404


@story(OWNERSHIP_STORY)
async def test_a_foreign_an_unknown_and_a_missing_part_look_the_same(
    token_store: InMemoryDownloadTokenStore,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """The foreign ones are in every state, so the state gives nothing away."""
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    own_id, _ = await _save_export(test_database_engine, user_id, part_count=2)
    questions = [(own_id, 3), (uuid4(), 1)]
    for export_status, expires_at in (
        ("ready", LATER),
        ("ready", NOW),
        ("processing", None),
        ("failed", None),
        ("expired", NOW),
    ):
        foreign_id, _ = await _save_export(
            test_database_engine,
            other_user_id,
            export_status,
            part_count=1,
            expires_at=expires_at,
        )
        questions.append((foreign_id, 1))

    responses = [
        await _create_token(
            access_level_client, header, export_id, {"part_number": part_number}
        )
        for export_id, part_number in questions
    ]

    for response in responses:
        assert_problem(response, 404, "not_found", "Data export not found")
    assert token_store.values == {}


@story(DOWNLOAD_STORY)
@pytest.mark.parametrize(
    ("export_status", "expires_at", "expected_answer"),
    [
        ("queued", None, (409, "invalid_state")),
        ("processing", None, (409, "invalid_state")),
        ("failed", None, (409, "invalid_state")),
        ("ready", NOW, (410, "data_export_expired")),
        ("expired", LATER, (410, "data_export_expired")),
        ("ready", NOW + timedelta(seconds=1), (200, None)),
    ],
)
async def test_only_a_ready_export_gives_a_token(
    export_status: str,
    expires_at: Any,
    expected_answer: tuple[int, str | None],
    token_store: InMemoryDownloadTokenStore,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """The clock decides, also when the hourly job is late."""
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    export_id, _ = await _save_export(
        test_database_engine,
        user_id,
        export_status,
        part_count=1,
        expires_at=expires_at,
    )

    response = await _create_token(
        access_level_client, header, export_id, {"part_number": 1}
    )

    assert (response.status_code, response.json().get("code")) == expected_answer
    assert len(token_store.values) == (1 if expected_answer[0] == 200 else 0)


@story(DOWNLOAD_STORY)
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"part_number": 0},
        {"part_number": "1"},
        {"part_number": None},
        {"part_number": 1, "disposition": "inline"},
    ],
)
async def test_a_wrong_body_is_refused(
    body: object,
    token_store: InMemoryDownloadTokenStore,
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    """The part number is required, and there is no other field."""
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    export_id, _ = await _save_export(test_database_engine, user_id, part_count=1)

    response = await _create_token(access_level_client, header, export_id, body)

    assert response.status_code == 422
    assert token_store.values == {}


@story("API_DESIGN §2.2")
async def test_nobody_gets_an_export_without_a_login(
    access_level_client: httpx.AsyncClient,
) -> None:
    """All three endpoints answer with 401."""
    responses = [
        await access_level_client.post(EXPORTS_PATH),
        await access_level_client.get(EXPORTS_PATH),
        await _create_token(access_level_client, {}, uuid4(), {"part_number": 1}),
    ]

    assert [response.status_code for response in responses] == [401, 401, 401]
