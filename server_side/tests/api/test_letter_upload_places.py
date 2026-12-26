"""API tests: how many letter uploads may run at the same time (SECURITY §11).

The requests really run in parallel. A test holds them with events, so it needs
no long waiting. After each kind of failure a test fills all places again: a
place that is lost for ever would let one upload less run.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import AsyncAdaptedQueuePool
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import Message

from app.core.upload_places import (
    MAXIMUM_UPLOADS_AT_ONCE,
    MAXIMUM_UPLOADS_AT_ONCE_PER_USER,
    UPLOAD_PLACE_WAIT_SECONDS,
    UploadPlaces,
)
from app.features.letters import dependencies
from app.features.letters.constants import LETTER_BODY_TIMEOUT_SECONDS
from app.integrations.storage.base import StorageUnavailableError
from tests.support.authenticated_requests import assert_problem
from tests.support.form_requests import (
    FORM_CONTENT_TYPE,
    FORM_END,
    build_form_part,
)
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    NOTHING_SAVED,
    ObservedBody,
    read_upload_state,
    save_letter_user,
    with_upload_key,
)
from tests.support.observed_storage_adapter import ObservedStorageAdapter
from tests.support.uploaded_file_samples import JPEG_START

pytestmark = [allure.feature("letters"), allure.story("SECURITY §11")]

GOOD_BODY = [build_form_part(JPEG_START), FORM_END]


class _ObservedUploadPlaces(UploadPlaces):
    """The real places; it also counts the uploads that asked for one."""

    def __init__(self, wait_seconds: float) -> None:
        super().__init__(wait_seconds=wait_seconds)
        self.asked_count = 0

    @asynccontextmanager
    async def hold_place(self, user_id: UUID) -> AsyncIterator[None]:
        self.asked_count += 1
        async with super().hold_place(user_id):
            yield


@dataclass
class _HeldUpload:
    """An upload that stops after its first piece until the test lets it go on.

    `body.read_count` is 0 while it waits for a place, and 2 when it runs.
    """

    body: ObservedBody
    may_go_on: asyncio.Event
    answer: asyncio.Task[httpx.Response]


@dataclass
class _UploadApp:
    """The app of one test, and all uploads that the test has started."""

    application: FastAPI
    client: httpx.AsyncClient
    storage_adapter: ObservedStorageAdapter
    engine: AsyncEngine
    signing_key: ec.EllipticCurvePrivateKey
    monkeypatch: pytest.MonkeyPatch
    uploads: list[_HeldUpload] = field(default_factory=list)

    def use_places(self, wait_seconds: float) -> _ObservedUploadPlaces:
        """Give the app new places with this waiting time."""
        upload_places = _ObservedUploadPlaces(wait_seconds)
        self.application.state.upload_places = upload_places
        return upload_places

    async def add_user(self) -> tuple[UUID, dict[str, str]]:
        """Save a new user and return the id and the login header."""
        return await save_letter_user(self.engine, self.signing_key)

    def start_upload(self, header: dict[str, str]) -> _HeldUpload:
        """Start an upload that stops after its first piece."""
        may_go_on = asyncio.Event()

        async def _wait() -> None:
            await may_go_on.wait()

        body = ObservedBody(GOOD_BODY, before_piece={1: _wait})
        answer = asyncio.create_task(self.send(body, header))
        upload = _HeldUpload(body, may_go_on, answer)
        self.uploads.append(upload)
        return upload

    async def start_uploads_of_new_users(self, count: int) -> list[_HeldUpload]:
        """Start one held upload for each of so many new users."""
        headers = [(await self.add_user())[1] for _ in range(count)]
        return [self.start_upload(header) for header in headers]

    async def send(
        self,
        body: ObservedBody,
        header: dict[str, str],
        content_type: str = FORM_CONTENT_TYPE,
    ) -> httpx.Response:
        """Send one upload and return its answer."""
        return await self.client.post(
            LETTERS_ROUTE_PATH,
            content=body,
            headers=with_upload_key(header) | {"Content-Type": content_type},
        )


async def _wait_until(condition: Callable[[], bool]) -> None:
    # After 5 seconds it only ends, so the test fails on its own assert.
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)


async def _wait_until_running(uploads: list[_HeldUpload]) -> None:
    await _wait_until(lambda: all(upload.body.read_count == 2 for upload in uploads))


async def _finish(uploads: list[_HeldUpload]) -> list[int]:
    # Let the uploads go on and return the status of every answer.
    for upload in uploads:
        upload.may_go_on.set()
    responses = await asyncio.gather(*[upload.answer for upload in uploads])
    return [response.status_code for response in responses]


@pytest.fixture
async def upload_app(
    access_level_application: FastAPI,
    server_error_client: httpx.AsyncClient,
    storage_adapter: ObservedStorageAdapter,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[_UploadApp]:
    """Give the app, and end every upload that a failed test has left."""
    upload_app = _UploadApp(
        access_level_application,
        server_error_client,
        storage_adapter,
        test_database_engine,
        signing_key,
        monkeypatch,
    )
    yield upload_app
    answers = [upload.answer for upload in upload_app.uploads]
    for answer in answers:
        answer.cancel()
    await asyncio.gather(*answers, return_exceptions=True)


def test_upload_limits_are_the_decided_ones() -> None:
    assert MAXIMUM_UPLOADS_AT_ONCE == 4
    assert MAXIMUM_UPLOADS_AT_ONCE_PER_USER == 1
    assert UPLOAD_PLACE_WAIT_SECONDS == 10
    assert LETTER_BODY_TIMEOUT_SECONDS == 120


async def test_fifth_upload_waits_and_gets_the_next_free_place(
    upload_app: _UploadApp,
) -> None:
    # Arrange: four uploads run.
    upload_places = upload_app.use_places(wait_seconds=30)
    running = await upload_app.start_uploads_of_new_users(4)
    await _wait_until_running(running)

    # Act: a fifth user comes. It gets time for a wrong first read.
    [fifth] = await upload_app.start_uploads_of_new_users(1)
    await _wait_until(lambda: upload_places.asked_count == 5)
    await asyncio.sleep(0.05)

    # Assert: it waits with an unread body, and nobody has a connection.
    pool = upload_app.engine.pool
    assert isinstance(pool, AsyncAdaptedQueuePool)
    assert [upload.body.read_count for upload in running] == [2, 2, 2, 2]
    assert fifth.body.read_count == 0
    assert pool.checkedout() == 0

    # Act and assert: one upload ends, so the fifth one runs.
    assert await _finish(running[:1]) == [202]
    await _wait_until_running([fifth])
    assert fifth.body.read_count == 2
    assert await _finish([*running[1:], fifth]) == [202] * 4


async def test_upload_keeps_its_place_until_its_files_are_stored(
    upload_app: _UploadApp,
) -> None:
    # Arrange: four uploads have sent everything, and the storage is slow.
    upload_places = upload_app.use_places(wait_seconds=30)
    is_storage_ready = asyncio.Event()

    async def _wait_for_the_storage() -> None:
        await is_storage_ready.wait()

    upload_app.storage_adapter.after_upload = _wait_for_the_storage
    storing = await upload_app.start_uploads_of_new_users(4)
    for upload in storing:
        upload.may_go_on.set()
    await _wait_until(lambda: upload_app.storage_adapter.upload_count == 4)

    # Act
    [fifth] = await upload_app.start_uploads_of_new_users(1)
    await _wait_until(lambda: upload_places.asked_count == 5)
    await asyncio.sleep(0.05)

    # Assert: the files of the four are still in memory, so the fifth waits.
    assert upload_app.storage_adapter.upload_count == 4
    assert fifth.body.read_count == 0
    is_storage_ready.set()
    assert await _finish([*storing, fifth]) == [202] * 5


async def test_fifth_upload_gets_503_when_no_place_becomes_free(
    upload_app: _UploadApp, caplog: pytest.LogCaptureFixture
) -> None:
    # Arrange
    upload_app.use_places(wait_seconds=0.2)
    running = await upload_app.start_uploads_of_new_users(4)
    await _wait_until_running(running)
    user_id, header = await upload_app.add_user()
    body = ObservedBody(GOOD_BODY)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        response = await upload_app.send(body, header)

    # Assert
    assert_problem(response, 503, "service_unavailable", "Service unavailable")
    assert response.headers.get("Retry-After") == "10"
    assert body.read_count == 0
    assert await read_upload_state(upload_app.engine, user_id) == NOTHING_SAVED

    # Assert: the log says that the server is full, but not for whom.
    [record] = [
        record for record in caplog.records if record.name == "app.core.upload_places"
    ]
    assert str(user_id) not in str(vars(record))
    assert await _finish(running) == [202] * 4


async def test_second_upload_of_a_user_gets_429_at_once(
    upload_app: _UploadApp,
) -> None:
    # Arrange: three places are free. The long waiting time shows "at once".
    upload_app.use_places(wait_seconds=30)
    _, header = await upload_app.add_user()
    first = upload_app.start_upload(header)
    await _wait_until_running([first])
    body = ObservedBody(GOOD_BODY)

    # Act
    async with asyncio.timeout(10):
        response = await upload_app.send(body, header)

    # Assert
    assert_problem(response, 429, "rate_limited", "Another upload is still running")
    assert response.headers.get("Retry-After") == "10"
    assert body.read_count == 0

    # Assert: the first upload goes on, and then the user may upload again.
    assert await _finish([first]) == [202]
    assert (await upload_app.send(ObservedBody(GOOD_BODY), header)).status_code == 202


async def test_user_cannot_wait_for_two_places_at_the_same_time(
    upload_app: _UploadApp,
) -> None:
    # Arrange: all places are taken, and the user already waits for one. A
    # second wait would end with a 503 before the time limit below.
    upload_places = upload_app.use_places(wait_seconds=5)
    running = await upload_app.start_uploads_of_new_users(4)
    await _wait_until_running(running)
    _, header = await upload_app.add_user()
    waiting = upload_app.start_upload(header)
    await _wait_until(lambda: upload_places.asked_count == 5)

    # Act
    async with asyncio.timeout(10):
        response = await upload_app.send(ObservedBody(GOOD_BODY), header)

    # Assert
    assert response.status_code == 429
    assert await _finish([*running, waiting]) == [202] * 5


async def test_refused_user_never_waits_for_a_place(upload_app: _UploadApp) -> None:
    # Arrange: all places are taken.
    upload_places = upload_app.use_places(wait_seconds=30)
    running = await upload_app.start_uploads_of_new_users(4)
    await _wait_until_running(running)
    _, header = await save_letter_user(
        upload_app.engine, upload_app.signing_key, is_read_only=True
    )

    # Act
    async with asyncio.timeout(10):
        response = await upload_app.send(ObservedBody(GOOD_BODY), header)

    # Assert
    assert response.status_code == 403
    assert response.json().get("code") == "account_read_only"
    assert upload_places.asked_count == 4


async def test_four_slow_clients_get_400_and_make_room_for_the_next(
    upload_app: _UploadApp,
) -> None:
    # Arrange: four clients send one piece and then nothing more.
    upload_app.use_places(wait_seconds=30)
    upload_app.monkeypatch.setattr(dependencies, "LETTER_BODY_TIMEOUT_SECONDS", 0.5)
    slow_users = [await upload_app.add_user() for _ in range(4)]
    slow = [upload_app.start_upload(header) for _, header in slow_users]
    await _wait_until_running(slow)

    # Act: the client of the fifth user is fast.
    _, header = await upload_app.add_user()
    response = await upload_app.send(ObservedBody(GOOD_BODY), header)

    # Assert
    assert response.status_code == 202
    for upload in slow:
        # Never 408, or a browser sends the whole upload again by itself.
        assert_problem(await upload.answer, 400, "request_timeout", "Request timeout")

    # Assert: only the file and the rows of the fifth user exist.
    assert len(upload_app.storage_adapter.files) == 1
    for user_id, _ in slow_users:
        assert await read_upload_state(upload_app.engine, user_id) == NOTHING_SAVED


async def _send_broken_form(upload_app: _UploadApp, header: dict[str, str]) -> None:
    response = await upload_app.send(ObservedBody([b"no form"]), header)
    assert response.status_code == 400


async def _send_no_form(upload_app: _UploadApp, header: dict[str, str]) -> None:
    response = await upload_app.send(ObservedBody([b"{}"]), header, "application/json")
    assert response.status_code == 422


async def _send_wrong_file(upload_app: _UploadApp, header: dict[str, str]) -> None:
    body = ObservedBody([build_form_part(b"no image"), FORM_END])
    response = await upload_app.send(body, header)
    assert response.status_code == 415


async def _send_too_slowly(upload_app: _UploadApp, header: dict[str, str]) -> None:
    with upload_app.monkeypatch.context() as short_limit:
        short_limit.setattr(dependencies, "LETTER_BODY_TIMEOUT_SECONDS", 0.1)
        response = await upload_app.start_upload(header).answer
    assert_problem(response, 400, "request_timeout", "Request timeout")


async def _fail_in_the_storage(
    upload_app: _UploadApp, header: dict[str, str], error: Exception
) -> int:
    async def _fail() -> None:
        raise error

    upload_app.storage_adapter.after_upload = _fail
    response = await upload_app.send(ObservedBody(GOOD_BODY), header)
    upload_app.storage_adapter.after_upload = None
    return response.status_code


async def _lose_the_storage(upload_app: _UploadApp, header: dict[str, str]) -> None:
    error = StorageUnavailableError("The fake storage is broken.")
    assert await _fail_in_the_storage(upload_app, header, error) == 503


async def _hit_a_mistake(upload_app: _UploadApp, header: dict[str, str]) -> None:
    error = RuntimeError("An invented mistake.")
    assert await _fail_in_the_storage(upload_app, header, error) == 500


async def _cancel(upload: _HeldUpload) -> None:
    upload.answer.cancel()
    await asyncio.wait({upload.answer}, timeout=10)
    assert upload.answer.cancelled()


async def _cancel_while_reading(upload_app: _UploadApp, header: dict[str, str]) -> None:
    upload = upload_app.start_upload(header)
    await _wait_until_running([upload])
    await _cancel(upload)


async def _cancel_while_storing(upload_app: _UploadApp, header: dict[str, str]) -> None:
    async def _never_end() -> None:
        await asyncio.sleep(30)

    upload_app.storage_adapter.after_upload = _never_end
    upload = upload_app.start_upload(header)
    upload.may_go_on.set()
    await _wait_until(lambda: upload_app.storage_adapter.upload_count == 1)
    await _cancel(upload)
    upload_app.storage_adapter.after_upload = None


async def _cancel_while_waiting(upload_app: _UploadApp, header: dict[str, str]) -> None:
    upload_places = upload_app.application.state.upload_places
    running = await upload_app.start_uploads_of_new_users(4)
    await _wait_until_running(running)
    upload = upload_app.start_upload(header)
    await _wait_until(lambda: upload_places.asked_count == 5)
    await _cancel(upload)
    assert await _finish(running) == [202] * 4


async def _wait_too_long(upload_app: _UploadApp, header: dict[str, str]) -> None:
    running = await upload_app.start_uploads_of_new_users(4)
    await _wait_until_running(running)
    response = await upload_app.send(ObservedBody(GOOD_BODY), header)
    assert response.status_code == 503
    assert await _finish(running) == [202] * 4


async def _go_away(upload_app: _UploadApp, header: dict[str, str]) -> None:
    # httpx cannot close a connection in memory, so this speaks ASGI itself.
    messages: list[Message] = [
        {"type": "http.request", "body": GOOD_BODY[0], "more_body": True}
    ]
    sent: list[Message] = []

    async def _receive() -> Message:
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def _send(message: Message) -> None:
        sent.append(message)

    headers = with_upload_key(header) | {
        "Host": "test",
        "Content-Type": FORM_CONTENT_TYPE,
    }
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": LETTERS_ROUTE_PATH,
        "raw_path": LETTERS_ROUTE_PATH.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (name.lower().encode(), value.encode()) for name, value in headers.items()
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("test", 80),
    }
    await upload_app.application(scope, _receive, _send)
    assert sent[0].get("status") == 400


@pytest.mark.parametrize(
    "fail",
    [
        _send_broken_form,
        _send_no_form,
        _send_wrong_file,
        _send_too_slowly,
        _lose_the_storage,
        _hit_a_mistake,
        _cancel_while_reading,
        _cancel_while_storing,
        _cancel_while_waiting,
        _wait_too_long,
        _go_away,
    ],
    ids=lambda fail: fail.__name__.strip("_"),
)
async def test_all_places_are_free_again_after_a_failed_upload(
    upload_app: _UploadApp,
    fail: Callable[[_UploadApp, dict[str, str]], Awaitable[None]],
) -> None:
    # Arrange
    upload_app.use_places(wait_seconds=0.5)
    _, header = await upload_app.add_user()

    # Act
    await fail(upload_app, header)

    # Assert: four uploads run at the same time, one of them by the same user.
    uploads = [
        upload_app.start_upload(header),
        *await upload_app.start_uploads_of_new_users(3),
    ]
    await _wait_until_running(uploads)
    assert [upload.body.read_count for upload in uploads] == [2, 2, 2, 2]
    assert await _finish(uploads) == [202] * 4
