"""API tests: a letter upload that fails in the middle (ARCHITECTURE §7.1).

After each failure the tests compare three things: the rows, the number of
letters that count for the month, and the stored files.
"""

import asyncio
import logging

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import AsyncAdaptedQueuePool, delete, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core import upload_places
from app.core.database import create_session_factory
from app.features.billing.models import Subscription
from app.features.letters import service
from app.features.letters.constants import LETTER_STORAGE_TIMEOUT_SECONDS
from app.features.letters.models import Letter
from app.features.transactions.models import Transaction
from app.features.transactions.repository import lock_monthly_limit_of_user
from app.features.users.models import User
from app.integrations.storage.base import StorageUnavailableError
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.form_requests import (
    FORM_CONTENT_TYPE,
    FORM_END,
    build_form_part,
)
from tests.support.knowledge_requests import wait_until_a_statement_waits
from tests.support.letter_requests import (
    FAILED_AND_CLEANED_UP,
    LETTERS_ROUTE_PATH,
    NOTHING_SAVED,
    ObservedBody,
    UploadState,
    build_page_files,
    read_upload_state,
    save_letter,
    save_letter_user,
    with_upload_key,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.uploaded_file_samples import JPEG_START

pytestmark = [allure.feature("letters")]

CLEAN_UP_STORY = "ARCHITECTURE §7.1"
LIMIT_STORY = "PRD B-07"

THREE_PAGES = build_page_files(*[JPEG_START] * 3)
SERVICE_LOGGER_NAME = "app.features.letters.service"


def _fail_commit(monkeypatch: pytest.MonkeyPatch, failing_commit_number: int) -> None:
    # An upload commits the access checks (1), the rows (2) and, after a
    # failure, the clean-up (3). The chosen commit fails like a lost connection.
    real_commit = AsyncSession.commit
    commit_count = 0

    async def _commit(session: AsyncSession) -> None:
        nonlocal commit_count
        commit_count += 1
        if commit_count == failing_commit_number:
            raise OperationalError("COMMIT", None, Exception("invented failure"))
        await real_commit(session)

    monkeypatch.setattr(AsyncSession, "commit", _commit)


@pytest.mark.parametrize("failing_upload_number", [1, 3])
async def test_upload_letter_leaves_nothing_when_a_file_cannot_be_stored(
    failing_upload_number: int,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # Arrange: the storage keeps the file, but its answer is an error. The user
    # has only one letter in this month.
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, transaction_limit=1
    )

    # Arrange: an older letter of the same user, and one of another user.
    other_user_id, _ = await save_letter_user(test_database_engine, signing_key)
    for owner_id in (user_id, other_user_id):
        await save_letter(test_database_engine, owner_id)

    async def _fail() -> None:
        if storage_adapter.upload_count == failing_upload_number:
            raise StorageUnavailableError("The fake storage answers too late.")

    storage_adapter.after_upload = _fail

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
    )

    # Assert: the paths of all three files were deleted, not only of the ones
    # that the app knows as stored.
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    state = await read_upload_state(test_database_engine, user_id)
    assert state == UploadState(["queued"], ["failed", "started"], 1, 0)
    assert storage_adapter.files == {}
    assert len(set(storage_adapter.deleted_paths)) == 3
    assert task_sender.sent_tasks == []

    # Assert: only this upload failed. Otherwise one failed upload would give
    # every user the whole limit of the month back.
    other_state = await read_upload_state(test_database_engine, other_user_id)
    assert other_state == UploadState(["queued"], ["started"], 1, 0)

    # Assert: the user has not lost the place of this month.
    storage_adapter.after_upload = None
    second_response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
    )
    assert second_response.status_code == 202


async def test_upload_letter_has_one_time_limit_for_all_files_together(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # Arrange: one file is fast enough alone, but all ten together are not.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    monkeypatch.setattr(service, "LETTER_STORAGE_TIMEOUT_SECONDS", 0.5)

    async def _be_slow() -> None:
        await asyncio.sleep(0.1)

    storage_adapter.after_upload = _be_slow

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        files=build_page_files(*[JPEG_START] * 10),
        headers=with_upload_key(header),
    )

    # Assert: also the file that was stored when the time ended is gone.
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert 1 <= storage_adapter.upload_count < 10
    state = await read_upload_state(test_database_engine, user_id)
    assert state == FAILED_AND_CLEANED_UP
    assert storage_adapter.files == {}
    assert task_sender.sent_tasks == []


def test_time_limit_of_all_files_is_two_minutes() -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    assert LETTER_STORAGE_TIMEOUT_SECONDS == 120


async def test_upload_letter_stores_no_file_when_the_rows_cannot_be_saved(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    _fail_commit(monkeypatch, 2)

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
    )

    # Assert: a file without a row would stay for ever.
    assert response.status_code == 500
    assert response.json().get("code") == "internal_error"
    assert await read_upload_state(test_database_engine, user_id) == NOTHING_SAVED
    assert storage_adapter.upload_count == 0
    assert task_sender.sent_tasks == []


async def test_upload_letter_cleans_up_after_an_unexpected_error(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # Arrange: a mistake in our own code, not a problem of the storage.
    user_id, header = await save_letter_user(test_database_engine, signing_key)

    async def _break() -> None:
        raise RuntimeError("An invented mistake.")

    storage_adapter.after_upload = _break

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
    )

    # Assert
    assert response.status_code == 500
    state = await read_upload_state(test_database_engine, user_id)
    assert state == FAILED_AND_CLEANED_UP
    assert storage_adapter.files == {}


async def test_upload_letter_cleans_up_when_the_request_is_cancelled(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # Arrange: the server stops while the second file is stored.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    is_second_file_stored = asyncio.Event()

    async def _wait_at_the_second_file() -> None:
        if storage_adapter.upload_count == 2:
            is_second_file_stored.set()
            await asyncio.sleep(30)

    storage_adapter.after_upload = _wait_at_the_second_file

    # Act
    request = asyncio.create_task(
        server_error_client.post(
            LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
        )
    )
    async with asyncio.timeout(10):
        await is_second_file_stored.wait()
    request.cancel()
    await asyncio.wait({request}, timeout=10)

    # Assert
    assert request.cancelled()
    state = await read_upload_state(test_database_engine, user_id)
    assert state == FAILED_AND_CLEANED_UP
    assert storage_adapter.files == {}


def _read_clean_up_error(caplog: pytest.LogCaptureFixture) -> dict[str, object]:
    # The fields that our code gave to the only error line. The log setup adds
    # the request id to every line.
    [record] = [
        record for record in caplog.records if record.name == SERVICE_LOGGER_NAME
    ]
    known_fields = {*vars(logging.makeLogRecord({})), "message", "request_id"}
    assert record.levelno == logging.ERROR
    assert record.exc_info is None
    return {
        name: value for name, value in vars(record).items() if name not in known_fields
    }


async def test_upload_letter_keeps_the_rows_when_the_files_cannot_be_deleted(
    caplog: pytest.LogCaptureFixture,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # Arrange: the storage breaks at the third file and stays broken.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    storage_adapter.is_delete_failing = True

    async def _fail() -> None:
        if storage_adapter.upload_count == 3:
            raise StorageUnavailableError("The fake storage is broken.")

    storage_adapter.after_upload = _fail

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await server_error_client.post(
            LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
        )

    # Assert: the rows still name every file, so nothing is lost. The worker
    # ends this letter later.
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    state = await read_upload_state(test_database_engine, user_id)
    assert state == UploadState(["queued"], ["started"], 3, 1)
    assert len(storage_adapter.files) == 3
    assert task_sender.sent_tasks == []
    async with create_session_factory(test_database_engine)() as session:
        letter_id = await session.scalar(select(Letter.id))
    assert _read_clean_up_error(caplog) == {"letter_id": str(letter_id)}


async def test_upload_letter_logs_only_the_id_when_the_clean_up_fails(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(CLEAN_UP_STORY)

    # Arrange: the files are deleted, but the database is gone.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    _fail_commit(monkeypatch, 3)

    async def _fail() -> None:
        raise StorageUnavailableError("The fake storage is broken.")

    storage_adapter.after_upload = _fail

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await server_error_client.post(
            LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
        )

    # Assert: the user still gets the reason, not an unexpected error.
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    state = await read_upload_state(test_database_engine, user_id)
    assert state == UploadState(["queued"], ["started"], 3, 1)
    assert storage_adapter.files == {}
    async with create_session_factory(test_database_engine)() as session:
        letter_id = await session.scalar(select(Letter.id))
    assert _read_clean_up_error(caplog) == {"letter_id": str(letter_id)}


async def test_upload_letter_returns_202_when_the_queue_is_down(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("MEMORY D-057")

    # Arrange
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    task_sender.is_unavailable = True

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
    )

    # Assert: the letter is complete and waits.
    assert response.status_code == 202
    assert response.json().get("processing_status") == "queued"
    state = await read_upload_state(test_database_engine, user_id)
    assert state == UploadState(["queued"], ["started"], 3, 1)
    assert len(storage_adapter.files) == 3


async def test_upload_letter_deletes_the_files_when_the_letter_is_gone(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD H-04")

    # Arrange: the user deletes the letter while its last file is stored.
    user_id, header = await save_letter_user(test_database_engine, signing_key)

    async def _delete_the_letter() -> None:
        if storage_adapter.upload_count == 3:
            async with test_database_engine.begin() as connection:
                await connection.execute(delete(Letter))

    storage_adapter.after_upload = _delete_the_letter

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH, files=THREE_PAGES, headers=with_upload_key(header)
    )

    # Assert: no file stays without a row.
    assert_problem(response, 404, "not_found", "Letter not found")
    assert storage_adapter.files == {}
    assert task_sender.sent_tasks == []

    # Assert: it still counts, or deleting would be a way around the limit.
    state = await read_upload_state(test_database_engine, user_id)
    assert state == UploadState([], ["started"], 0, 1)
    async with create_session_factory(test_database_engine)() as session:
        letter_ids = (await session.scalars(select(Transaction.letter_id))).all()
    assert letter_ids == [None]


async def test_two_uploads_at_once_take_the_last_free_place_only_once(
    monkeypatch: pytest.MonkeyPatch,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    task_sender: RecordedTaskSender,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Arrange: one process allows one upload for each user. Two processes
    # count alone, so the user can have two. Only the database stops them.
    monkeypatch.setattr(upload_places, "MAXIMUM_UPLOADS_AT_ONCE_PER_USER", 2)

    # Arrange: another connection holds the limit until both uploads wait for
    # it, so they really run at the same time.
    user_id, header = await save_letter_user(
        test_database_engine, signing_key, transaction_limit=1
    )
    async with create_session_factory(test_database_engine)() as blocking_session:
        await lock_monthly_limit_of_user(blocking_session, user_id)

        # Act
        uploads = [
            asyncio.create_task(
                server_error_client.post(
                    LETTERS_ROUTE_PATH,
                    files=THREE_PAGES,
                    headers=with_upload_key(header),
                )
            )
            for _ in range(2)
        ]
        await wait_until_a_statement_waits(test_database_engine, statement_count=2)
        await blocking_session.rollback()
    responses = await asyncio.gather(*uploads)

    # Assert: one letter, one refusal, and no file of the refused one.
    assert sorted(response.status_code for response in responses) == [202, 403]
    [refused] = [response for response in responses if response.status_code == 403]
    assert refused.json().get("code") == "transaction_limit_reached"
    state = await read_upload_state(test_database_engine, user_id)
    assert state == UploadState(["queued"], ["started"], 3, 1)
    assert storage_adapter.upload_count == 3
    assert len(task_sender.sent_tasks) == 1


async def test_slow_client_holds_no_connection_and_no_lock(
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: this first request writes the last activity of the user, so its
    # access checks lock the user row.
    user_id, header = await save_letter_user(test_database_engine, signing_key)
    pool = test_database_engine.pool
    assert isinstance(pool, AsyncAdaptedQueuePool)
    seen: list[tuple[int, bool]] = []

    async def _look() -> None:
        # `NOWAIT` raises an error when another transaction holds the row.
        connections_in_use = pool.checkedout()
        async with test_database_engine.begin() as connection:
            await connection.execute(text("SET LOCAL lock_timeout = '1s'"))
            row = await connection.execute(
                select(User.last_login_at)
                .where(User.id == user_id)
                .with_for_update(nowait=True)
            )
        seen.append((connections_in_use, row.scalar_one() == NOW))

    body = ObservedBody(
        [build_form_part(JPEG_START), FORM_END], before_piece={0: _look, 1: _look}
    )

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        content=body,
        headers=with_upload_key(header) | {"Content-Type": FORM_CONTENT_TYPE},
    )

    # Assert: no connection while the body arrives, and the activity is saved.
    assert response.status_code == 202
    assert seen == [(0, True), (0, True)]


async def test_upload_letter_checks_the_plan_again_after_a_slow_body(
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")

    # Arrange: the trial ends while the body arrives.
    user_id, header = await save_letter_user(test_database_engine, signing_key)

    async def _end_the_trial() -> None:
        async with test_database_engine.begin() as connection:
            await connection.execute(
                update(Subscription).values(current_period_end=NOW)
            )

    body = ObservedBody(
        [build_form_part(JPEG_START), FORM_END], before_piece={1: _end_the_trial}
    )

    # Act
    response = await server_error_client.post(
        LETTERS_ROUTE_PATH,
        content=body,
        headers=with_upload_key(header) | {"Content-Type": FORM_CONTENT_TYPE},
    )

    # Assert
    assert response.status_code == 403
    assert response.json().get("code") == "account_read_only"
    assert await read_upload_state(test_database_engine, user_id) == NOTHING_SAVED
    assert storage_adapter.upload_count == 0
