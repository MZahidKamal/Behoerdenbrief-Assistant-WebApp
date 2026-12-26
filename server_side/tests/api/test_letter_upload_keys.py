"""API tests: one upload key gives one letter (API_DESIGN §4.5, MEMORY D-227).

Requests that must overlap are held by events, so no test hopes for luck. They
go to different app instances, because the upload places of one server process
would stop the second request before the rule of the test.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import load_settings
from app.core.database import create_session_factory
from app.core.logging import configure_logging
from app.features.letters import repository
from app.features.letters.models import Letter
from tests.support.authenticated_requests import assert_problem
from tests.support.form_requests import (
    FORM_CONTENT_TYPE,
    FORM_END,
    build_form,
    build_form_part,
)
from tests.support.letter_requests import (
    FAILED_AND_CLEANED_UP,
    LETTERS_ROUTE_PATH,
    NOTHING_SAVED,
    ObservedBody,
    UploadState,
    build_other_server_process,
    build_page_files,
    read_upload_state,
    save_letter_user,
    upload_to_application,
    with_upload_key,
)
from tests.support.logging_state import keep_logging_state
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.problem_details import read_field_errors
from tests.support.real_server import run_real_server
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.uploaded_file_samples import JPEG_START

pytestmark = [allure.feature("letters")]

KEY_STORY = "API_DESIGN §4.5"
LIMIT_STORY = "PRD B-07"
OWNERSHIP_STORY = "API_DESIGN §2.3"
FAILURE_STORY = "ARCHITECTURE §7.1"

GOOD_FORM = build_form(build_form_part(JPEG_START))
ONE_LETTER = UploadState(["queued"], ["started"], 1, 1)
MEGABYTE = 1024 * 1024


@dataclass
class _KeyTest:
    """The app, one user and everything that an upload can leave behind."""

    application: FastAPI
    engine: AsyncEngine
    signing_key: ec.EllipticCurvePrivateKey
    storage_adapter: ObservedStorageAdapter
    task_sender: RecordedTaskSender

    async def add_user(self, transaction_limit: int = 7) -> tuple[UUID, dict[str, str]]:
        """Save a user with a plan and give the id and the login header."""
        return await save_letter_user(
            self.engine, self.signing_key, transaction_limit=transaction_limit
        )

    async def upload(self, header: dict[str, str], upload_key: UUID) -> httpx.Response:
        """Send one upload to the first server process."""
        return await upload_to_application(
            self.application, header, upload_key, GOOD_FORM
        )

    async def change_letter(self, letter_id: object, **values: object) -> None:
        """Change columns of one letter directly in the TestDB."""
        async with create_session_factory(self.engine).begin() as session:
            await session.execute(
                update(Letter).where(Letter.id == letter_id).values(**values)
            )

    async def read_keys(self, user_id: UUID) -> dict[str, UUID | None]:
        """Give the upload key of every letter of this user."""
        async with create_session_factory(self.engine)() as session:
            letters = await session.scalars(
                select(Letter).where(Letter.user_id == user_id)
            )
            return {str(letter.id): letter.upload_key for letter in letters}


@pytest.fixture
def key_test(
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
) -> _KeyTest:
    """Give the app with its database, storage and queue.

    Returns:
        The parts that the tests of this file need together.
    """
    return _KeyTest(
        access_level_application,
        test_database_engine,
        signing_key,
        storage_adapter,
        task_sender,
    )


def _build_meeting(size: int) -> Callable[[], Awaitable[None]]:
    # Every request waits before its first byte until all have come so far. By
    # then each one has looked for its key and has found nothing.
    barrier = asyncio.Barrier(size)

    async def _wait_for_the_others() -> None:
        async with asyncio.timeout(20):
            await barrier.wait()

    return _wait_for_the_others


# --- The header ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("key_header", "code"),
    [
        pytest.param({}, "required", id="missing"),
        pytest.param({"Idempotency-Key": ""}, "invalid_format", id="empty"),
        pytest.param(
            {"Idempotency-Key": "wrong-key-value"}, "invalid_format", id="no-uuid"
        ),
    ],
)
async def test_upload_without_a_good_key_gets_422_and_reads_no_byte(
    key_header: dict[str, str],
    code: str,
    key_test: _KeyTest,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange
    user_id, header = await key_test.add_user()
    body = ObservedBody([GOOD_FORM])

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        content=body,
        headers=header | key_header | {"Content-Type": FORM_CONTENT_TYPE},
    )

    # Assert: the answer does not repeat the value.
    assert response.status_code == 422
    assert response.json().get("code") == "validation_failed"
    assert read_field_errors(response) == [("/header/Idempotency-Key", code)]
    assert "wrong-key-value" not in response.text
    assert body.read_count == 0
    assert await read_upload_state(key_test.engine, user_id) == NOTHING_SAVED


async def test_stranger_without_a_key_gets_401_and_not_422(
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=build_page_files(JPEG_START)
    )

    # Assert: the access check comes first.
    assert response.status_code == 401


# --- The same key again -------------------------------------------------------


async def test_repeated_upload_gets_the_first_letter_and_saves_nothing(
    key_test: _KeyTest,
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    first_response = await key_test.upload(header, upload_key)
    body = ObservedBody([GOOD_FORM])

    # Act
    response = await upload_to_application(
        key_test.application, header, upload_key, body
    )

    # Assert: the same answer, and the files of the second request stay unread.
    assert first_response.status_code == 202
    assert response.status_code == 202
    assert response.json() == first_response.json()
    assert body.read_count == 0
    assert await read_upload_state(key_test.engine, user_id) == ONE_LETTER
    assert key_test.storage_adapter.upload_count == 1
    assert len(key_test.task_sender.sent_tasks) == 1


async def test_repeated_upload_shows_the_letter_as_it_is_now(
    key_test: _KeyTest,
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange: the worker has started, long after the upload.
    _, header = await key_test.add_user()
    upload_key = uuid4()
    letter_id = (await key_test.upload(header, upload_key)).json().get("id")
    await key_test.change_letter(
        letter_id,
        processing_status="processing",
        created_at=func.now() - timedelta(days=30),
    )

    # Act
    response = await key_test.upload(header, upload_key)

    # Assert: a letter with its files keeps its key as long as it lives.
    assert response.status_code == 202
    assert response.json().get("id") == letter_id
    assert response.json().get("processing_status") == "processing"


async def test_repeated_upload_of_the_last_letter_of_the_month_gets_it(
    key_test: _KeyTest,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange
    user_id, header = await key_test.add_user(transaction_limit=1)
    upload_key = uuid4()
    first_response = await key_test.upload(header, upload_key)

    # Act
    repeated_response = await key_test.upload(header, upload_key)
    other_response = await key_test.upload(header, uuid4())

    # Assert: only a new letter meets the limit.
    assert repeated_response.status_code == 202
    assert repeated_response.json().get("id") == first_response.json().get("id")
    assert other_response.status_code == 403
    assert other_response.json().get("code") == "transaction_limit_reached"
    assert await read_upload_state(key_test.engine, user_id) == ONE_LETTER


async def test_key_of_a_deleted_letter_makes_a_new_letter(
    key_test: _KeyTest,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    first_id = (await key_test.upload(header, upload_key)).json().get("id")
    async with create_session_factory(key_test.engine).begin() as session:
        await repository.delete_letter(session, UUID(first_id))

    # Act
    response = await key_test.upload(header, upload_key)

    # Assert: the key disappeared with its letter; both letters count.
    assert response.status_code == 202
    assert response.json().get("id") != first_id
    assert await read_upload_state(key_test.engine, user_id) == UploadState(
        ["queued"], ["started", "started"], 1, 2
    )


async def test_key_of_another_user_has_no_effect(key_test: _KeyTest) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)

    # Arrange: one user has a letter with this key; the upload of another one is
    # dead, so its key would be free for its owner.
    first_user_id, first_header = await key_test.add_user()
    second_user_id, second_header = await key_test.add_user()
    third_user_id, third_header = await key_test.add_user()
    upload_key = uuid4()
    first_response = await key_test.upload(first_header, upload_key)
    second_response = await key_test.upload(second_header, upload_key)
    await key_test.change_letter(
        second_response.json().get("id"),
        files_stored_at=None,
        created_at=func.now() - timedelta(minutes=5),
    )

    # Act
    third_response = await key_test.upload(third_header, upload_key)

    # Assert: everybody has an own letter with the same key.
    responses = [first_response, second_response, third_response]
    assert [response.status_code for response in responses] == [202, 202, 202]
    for user_id, response in zip(
        (first_user_id, second_user_id, third_user_id), responses, strict=True
    ):
        letter_id = response.json().get("id")
        assert await key_test.read_keys(user_id) == {letter_id: upload_key}


# --- An upload that still runs, or whose server died --------------------------


async def test_repeated_upload_gets_429_while_the_first_one_stores(
    key_test: _KeyTest,
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange: the first request stands in the storage of one server process.
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    is_storing, may_go_on = asyncio.Event(), asyncio.Event()

    async def _stand_still() -> None:
        is_storing.set()
        await may_go_on.wait()

    key_test.storage_adapter.after_upload = _stand_still
    first_upload = asyncio.create_task(key_test.upload(header, upload_key))
    async with asyncio.timeout(20):
        await is_storing.wait()
    body = ObservedBody([GOOD_FORM])

    # Act: the second request reaches another server process.
    second_response = await upload_to_application(
        build_other_server_process(key_test.application), header, upload_key, body
    )
    may_go_on.set()
    first_response = await first_upload

    # Assert
    assert_problem(
        second_response, 429, "rate_limited", "Another upload is still running"
    )
    assert second_response.headers.get("retry-after") == "10"
    assert body.read_count == 0
    assert first_response.status_code == 202
    assert await read_upload_state(key_test.engine, user_id) == ONE_LETTER
    assert key_test.storage_adapter.upload_count == 1


@pytest.mark.parametrize(
    ("age", "status"),
    [
        pytest.param(timedelta(minutes=3, seconds=45), 429, id="can-still-run"),
        pytest.param(timedelta(minutes=4, seconds=5), 202, id="is-dead"),
    ],
)
async def test_unfinished_letter_keeps_its_key_only_for_the_longest_upload(
    age: timedelta, status: int, key_test: _KeyTest
) -> None:
    allure.dynamic.story(FAILURE_STORY)

    # Arrange: a letter whose server died before all files were stored.
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    first_id = (await key_test.upload(header, upload_key)).json().get("id")
    await key_test.change_letter(
        first_id, files_stored_at=None, created_at=func.now() - age
    )

    # Act
    response = await key_test.upload(header, upload_key)

    # Assert: the old letter stays, but without the key it is in nobody's way.
    assert response.status_code == status
    keys = await key_test.read_keys(user_id)
    if status == 429:
        assert keys == {first_id: upload_key}
    else:
        assert keys == {first_id: None, response.json().get("id"): upload_key}


async def test_slow_upload_that_lost_its_key_removes_its_letter(
    key_test: _KeyTest,
) -> None:
    allure.dynamic.story(FAILURE_STORY)

    # Arrange: the first upload looks dead, but it is only very slow.
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    is_storing, may_go_on = asyncio.Event(), asyncio.Event()

    async def _stand_still_once() -> None:
        key_test.storage_adapter.after_upload = None
        is_storing.set()
        await may_go_on.wait()

    key_test.storage_adapter.after_upload = _stand_still_once
    slow_upload = asyncio.create_task(key_test.upload(header, upload_key))
    async with asyncio.timeout(20):
        await is_storing.wait()
    [slow_letter_id] = await key_test.read_keys(user_id)
    await key_test.change_letter(
        slow_letter_id, created_at=func.now() - timedelta(minutes=5)
    )

    # Act: a new upload takes the key, and then the slow one comes to its end.
    second_response = await upload_to_application(
        build_other_server_process(key_test.application),
        header,
        upload_key,
        GOOD_FORM,
    )
    may_go_on.set()
    slow_response = await slow_upload

    # Assert: one click, one letter, one task, and no file of the slow one.
    assert second_response.status_code == 202
    assert slow_response.status_code == 404
    letter_id = second_response.json().get("id")
    assert await key_test.read_keys(user_id) == {letter_id: upload_key}
    assert await read_upload_state(key_test.engine, user_id) == UploadState(
        ["queued"], ["failed", "started"], 1, 1
    )
    assert len(key_test.storage_adapter.files) == 1
    assert len(key_test.task_sender.sent_tasks) == 1


async def test_slow_upload_that_ends_before_the_takeover_keeps_its_letter(
    key_test: _KeyTest,
) -> None:
    allure.dynamic.story(FAILURE_STORY)

    # Arrange: the letter looks dead when the second request looks for it, but
    # its upload ends while the second body is still on its way.
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    slow_id = (await key_test.upload(header, upload_key)).json().get("id")
    await key_test.change_letter(
        slow_id, files_stored_at=None, created_at=func.now() - timedelta(minutes=5)
    )

    async def _end_the_slow_upload() -> None:
        await key_test.change_letter(slow_id, files_stored_at=func.now())

    body = ObservedBody([GOOD_FORM], before_piece={0: _end_the_slow_upload})

    # Act
    response = await upload_to_application(
        key_test.application, header, upload_key, body
    )

    # Assert: a complete letter never loses its key.
    assert response.status_code == 202
    assert response.json().get("id") == slow_id
    assert await key_test.read_keys(user_id) == {slow_id: upload_key}
    assert await read_upload_state(key_test.engine, user_id) == ONE_LETTER
    assert key_test.storage_adapter.upload_count == 1


# --- Requests at the same moment ----------------------------------------------


@pytest.mark.parametrize("is_first_finished", [True, False])
async def test_request_that_found_no_letter_gets_the_one_of_the_faster_request(
    is_first_finished: bool, key_test: _KeyTest
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange: this is the last letter of the month. The slower request has
    # looked for its key already and now sends its body.
    user_id, header = await key_test.add_user(transaction_limit=1)
    upload_key = uuid4()
    has_looked, may_send = asyncio.Event(), asyncio.Event()
    is_storing, may_go_on = asyncio.Event(), asyncio.Event()

    async def _wait_with_the_body() -> None:
        has_looked.set()
        await may_send.wait()

    async def _stand_still() -> None:
        is_storing.set()
        await may_go_on.wait()

    body = ObservedBody([GOOD_FORM], before_piece={0: _wait_with_the_body})
    slower_upload = asyncio.create_task(
        upload_to_application(
            build_other_server_process(key_test.application), header, upload_key, body
        )
    )
    key_test.storage_adapter.after_upload = _stand_still
    async with asyncio.timeout(20):
        await has_looked.wait()
        faster_upload = asyncio.create_task(key_test.upload(header, upload_key))
        await is_storing.wait()

    # Act: the slower body arrives after or during the storing of the other.
    if is_first_finished:
        may_go_on.set()
        await faster_upload
    may_send.set()
    slower_response = await slower_upload
    may_go_on.set()
    faster_response = await faster_upload

    # Assert: never `transaction_limit_reached`, and never a second file.
    assert faster_response.status_code == 202
    if is_first_finished:
        assert slower_response.status_code == 202
        assert slower_response.json() == faster_response.json()
    else:
        assert slower_response.status_code == 429
        assert slower_response.json().get("code") == "rate_limited"
    assert await read_upload_state(key_test.engine, user_id) == ONE_LETTER
    assert key_test.storage_adapter.upload_count == 1
    assert len(key_test.task_sender.sent_tasks) == 1


async def test_letter_deleted_after_it_won_the_key_gives_429_and_a_new_try(
    key_test: _KeyTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange: a faster request saves its letter while this body arrives.
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    find_letter = repository.find_letter_with_upload_key

    async def _delete_and_find(
        session: AsyncSession, owner_id: UUID, key: UUID
    ) -> tuple[Letter, bool] | None:
        # The user deletes it before the slower request can look for it.
        [letter_id] = await key_test.read_keys(user_id)
        async with create_session_factory(key_test.engine).begin() as other_session:
            await repository.delete_letter(other_session, UUID(letter_id))
        return await find_letter(session, owner_id, key)

    async def _let_the_faster_request_win() -> None:
        await key_test.upload(header, upload_key)
        monkeypatch.setattr(repository, "find_letter_with_upload_key", _delete_and_find)

    body = ObservedBody([GOOD_FORM], before_piece={0: _let_the_faster_request_win})

    # Act
    response = await upload_to_application(
        build_other_server_process(key_test.application), header, upload_key, body
    )
    monkeypatch.setattr(repository, "find_letter_with_upload_key", find_letter)
    next_response = await key_test.upload(header, upload_key)

    # Assert
    assert response.status_code == 429
    assert response.json().get("code") == "rate_limited"
    assert next_response.status_code == 202
    letter_id = next_response.json().get("id")
    assert await key_test.read_keys(user_id) == {letter_id: upload_key}


@pytest.mark.parametrize("is_key_of_a_dead_upload", [False, True])
@pytest.mark.parametrize("request_count", [2, 10])
async def test_requests_at_the_same_moment_make_one_letter(
    request_count: int, is_key_of_a_dead_upload: bool, key_test: _KeyTest
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange: each request has its own server process.
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    old_keys: dict[str, UUID | None] = {}
    if is_key_of_a_dead_upload:
        old_id = (await key_test.upload(header, upload_key)).json().get("id")
        await key_test.change_letter(
            old_id, files_stored_at=None, created_at=func.now() - timedelta(hours=1)
        )
        old_keys = {old_id: None}
    meet = _build_meeting(request_count)

    # Act
    responses = await asyncio.gather(
        *[
            upload_to_application(
                build_other_server_process(key_test.application),
                header,
                upload_key,
                ObservedBody([build_form_part(JPEG_START), FORM_END], {0: meet}),
            )
            for _ in range(request_count)
        ]
    )

    # Assert: one new letter. The others get it, or hear that it still runs.
    statuses = [response.status_code for response in responses]
    assert set(statuses) <= {202, 429}
    letter_ids = {
        response.json().get("id")
        for response in responses
        if response.status_code == 202
    }
    assert len(letter_ids) == 1
    assert await key_test.read_keys(user_id) == old_keys | dict.fromkeys(
        letter_ids, upload_key
    )
    letter_count = len(old_keys) + 1
    assert await read_upload_state(key_test.engine, user_id) == UploadState(
        ["queued"] * letter_count,
        ["started"] * letter_count,
        letter_count,
        letter_count,
    )
    assert key_test.storage_adapter.upload_count == letter_count
    assert len(key_test.task_sender.sent_tasks) == letter_count


# --- Storing fails ------------------------------------------------------------


@pytest.mark.parametrize("is_clean_up_failing", [False, True])
async def test_same_key_works_again_after_failed_storage(
    is_clean_up_failing: bool, key_test: _KeyTest
) -> None:
    allure.dynamic.story(FAILURE_STORY)

    # Arrange: storing the file fails, and maybe also deleting it.
    user_id, header = await key_test.add_user()
    upload_key = uuid4()

    async def _fail() -> None:
        raise TimeoutError

    key_test.storage_adapter.after_upload = _fail
    key_test.storage_adapter.is_delete_failing = is_clean_up_failing
    failed_response = await key_test.upload(header, upload_key)
    state_after_failure = await read_upload_state(key_test.engine, user_id)
    keys_after_failure = await key_test.read_keys(user_id)

    # Act
    key_test.storage_adapter.after_upload = None
    response = await key_test.upload(header, upload_key)

    # Assert: rows stay only when a file could still exist, without the key.
    assert failed_response.status_code == 503
    expected_state = ONE_LETTER if is_clean_up_failing else FAILED_AND_CLEANED_UP
    assert state_after_failure == expected_state
    assert set(keys_after_failure.values()) <= {None}

    # Assert: the new try makes its own letter.
    assert response.status_code == 202
    letter_id = response.json().get("id")
    assert letter_id not in keys_after_failure
    assert await key_test.read_keys(user_id) == keys_after_failure | {
        letter_id: upload_key
    }
    assert len(key_test.task_sender.sent_tasks) == 1


# --- The filter of the history ------------------------------------------------


async def test_list_letters_shows_only_the_own_letter_with_this_key(
    key_test: _KeyTest, server_error_client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange: two letters of the user, and one of another user, same key.
    _, header = await key_test.add_user()
    _, other_header = await key_test.add_user()
    _, stranger_header = await key_test.add_user()
    upload_key = uuid4()
    letter_id = (await key_test.upload(header, upload_key)).json().get("id")
    await key_test.upload(header, uuid4())
    other_id = (await key_test.upload(other_header, upload_key)).json().get("id")

    async def _list_ids(
        login_header: dict[str, str], key: UUID
    ) -> tuple[list[str], int]:
        response = await server_error_client.get(
            LETTERS_ROUTE_PATH, params={"upload_key": str(key)}, headers=login_header
        )
        assert response.status_code == 200
        items = response.json().get("items")
        return [item.get("id") for item in items], response.json().get("total_items")

    # Act and assert
    assert await _list_ids(header, upload_key) == ([letter_id], 1)
    assert await _list_ids(other_header, upload_key) == ([other_id], 1)
    assert await _list_ids(stranger_header, upload_key) == ([], 0)
    assert await _list_ids(header, uuid4()) == ([], 0)

    # Act and assert: without all files the upload can still fail.
    await key_test.change_letter(letter_id, files_stored_at=None)
    assert await _list_ids(header, upload_key) == ([], 0)


async def test_list_letters_refuses_a_wrong_upload_key(
    key_test: _KeyTest, server_error_client: httpx.AsyncClient
) -> None:
    allure.dynamic.story(KEY_STORY)

    # Arrange
    _, header = await key_test.add_user()

    # Act
    response = await server_error_client.get(
        LETTERS_ROUTE_PATH, params={"upload_key": "wrong-key-value"}, headers=header
    )

    # Assert
    assert response.status_code == 422
    assert read_field_errors(response) == [("/query/upload_key", "invalid_format")]
    assert "wrong-key-value" not in response.text


# --- A real server ------------------------------------------------------------


async def test_real_server_answers_a_big_repeated_upload_and_logs_no_key(
    key_test: _KeyTest, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story("SECURITY §12")

    # Arrange
    user_id, header = await key_test.add_user()
    upload_key = uuid4()
    key_header = with_upload_key(header, upload_key)
    big_files = build_page_files(*[JPEG_START + bytes(8 * MEGABYTE)] * 3)
    settings = load_settings().model_copy(update={"log_level": "DEBUG"})

    # Act: a failed upload, a good one, the same again with 24 MB that nobody
    # reads, a wrong key and the filter.
    with keep_logging_state():
        configure_logging(settings)
        async with (
            run_real_server(key_test.application) as address,
            httpx.AsyncClient(base_url=address, trust_env=False) as client,
        ):
            key_test.storage_adapter.is_unavailable = True
            responses = [
                await client.post(
                    LETTERS_ROUTE_PATH, files=big_files, headers=key_header
                )
            ]
            key_test.storage_adapter.is_unavailable = False
            for _ in range(2):
                responses.append(
                    await client.post(
                        LETTERS_ROUTE_PATH, files=big_files, headers=key_header
                    )
                )
            responses.append(
                await client.post(
                    LETTERS_ROUTE_PATH,
                    files=big_files,
                    headers=header | {"Idempotency-Key": f"{upload_key}-wrong"},
                )
            )
            responses.append(
                await client.get(
                    LETTERS_ROUTE_PATH,
                    params={"upload_key": str(upload_key)},
                    headers=header,
                )
            )
        logging.getLogger("app").debug("the last line of the test")

    # Assert: the early answer arrives, although its body was never read.
    statuses = [response.status_code for response in responses]
    assert statuses == [503, 202, 202, 422, 200]
    assert responses[2].json() == responses[1].json()
    assert responses[4].json().get("total_items") == 1

    # The storage was down for the clean-up too, so that row stays, but without
    # the key.
    keys = await key_test.read_keys(user_id)
    assert sorted(map(str, keys.values())) == sorted([str(upload_key), "None"])

    # Assert: the lines are there, but the key is in none of them.
    output = capsys.readouterr().out
    assert "the last line of the test" in output
    assert "GET /api/v1/letters?upload_key=*** HTTP" in output
    assert str(upload_key) not in output
    assert upload_key.hex not in output
    for response in responses:
        assert str(upload_key) not in response.text
