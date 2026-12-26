"""Unit tests for the Supabase storage adapter in `supabase.py`.

The behaviour that the fake shares is tested in `test_storage_adapters.py`.
These tests check what only the real adapter does: the exact requests, how it
reads the answers of the Storage API, and that nothing secret leaves it. No
test uses the network. The answers have the form of the Storage API v1.98.8
(MEMORY D-212).
"""

import asyncio
import json
import logging
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime

import allure
import httpx
import pytest

from app.core.exceptions import TemporaryError
from app.integrations.storage import supabase
from app.integrations.storage.base import (
    STORAGE_BUCKET_RULES,
    StorageAdapterError,
    StorageBucket,
    StorageFileAlreadyExistsError,
    StorageFileNotFoundError,
    StorageFileTooLargeError,
    StorageRequestRefusedError,
    StorageUnavailableError,
)
from app.integrations.storage.supabase import SupabaseStorageAdapter
from tests.support.simulated_supabase_storage import build_storage_error_answer
from tests.support.storage_under_test import SECRET_KEY, SUPABASE_URL

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
REQUEST_STORY = "ARCHITECTURE §8"
KEY_HANDLING_STORY = "MEMORY D-183"
FILE_STORY = "SECURITY §7"
ERROR_STORY = "RULES §7"
LOGGING_STORY = "RULES §8"

ADAPTER_LOGGER_NAME = "app.integrations.storage.supabase"

# Invented ids (RULES §10.2).
USER_ID = "5f0c8d2e-3b1a-4c6d-9e7f-1a2b3c4d5e6f"
LETTER_ID = "0b9d6a51-7c2e-4f83-a1d4-6e5f7a8b9c0d"
FILE_ID = "c3a1f7e8-2d4b-4a69-8f05-9b8c7d6e5f4a"
PATH = f"{USER_ID}/{LETTER_ID}/{FILE_ID}"
OTHER_PATH = f"{USER_ID}/{FILE_ID}"
CONTENT = b"invented stored bytes"

# The full addresses, written out and not built from the constants in
# `supabase.py`, so a wrong constant there fails a test here.
UPLOAD_URL = f"https://supabase.example.test/storage/v1/object/letters/{PATH}"
DOWNLOAD_URL = (
    f"https://supabase.example.test/storage/v1/object/authenticated/letters/{PATH}"
)
DELETE_URL = "https://supabase.example.test/storage/v1/object/letters"
LIST_URL = "https://supabase.example.test/storage/v1/object/list-v2/sources"


class QueuedAnswers:
    """A fake Supabase: answers requests in order and records each request.

    Attributes:
        requests: Every request the adapter sent, in order.
    """

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self._answers = list(answers)
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Record the request and give the next answer, or raise the error."""
        self.requests.append(request)
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _build_adapter(answers: QueuedAnswers) -> SupabaseStorageAdapter:
    return SupabaseStorageAdapter(
        supabase_url=SUPABASE_URL,
        secret_key=SECRET_KEY,
        http_transport=httpx.MockTransport(answers.handle_request),
    )


AdapterCall = Callable[[SupabaseStorageAdapter], Awaitable[object]]

# One call of each adapter method.
METHOD_CALLS: dict[str, AdapterCall] = {
    "upload_file": lambda adapter: adapter.upload_file(
        StorageBucket.LETTERS, PATH, CONTENT
    ),
    "download_file": lambda adapter: adapter.download_file(StorageBucket.LETTERS, PATH),
    "delete_files": lambda adapter: adapter.delete_files(StorageBucket.LETTERS, [PATH]),
    "list_source_files": lambda adapter: adapter.list_source_files(),
}


@pytest.mark.parametrize(
    ("bucket", "content_type"),
    [
        (StorageBucket.LETTERS, "application/octet-stream"),
        (StorageBucket.REPLIES, "application/octet-stream"),
        (StorageBucket.SOURCES, "application/pdf"),
        (StorageBucket.EXPORTS, "application/octet-stream"),
    ],
)
async def test_upload_file_sends_the_type_of_the_bucket_and_no_overwrite(
    bucket: StorageBucket, content_type: str
) -> None:
    allure.dynamic.story(REQUEST_STORY)

    # Arrange
    answers = QueuedAnswers(httpx.Response(200, json={"Key": "invented"}))

    # Act
    await _build_adapter(answers).upload_file(bucket, PATH, CONTENT)

    # Assert
    [request] = answers.requests
    assert request.method == "POST"
    assert str(request.url) == UPLOAD_URL.replace("/letters/", f"/{bucket.value}/")
    assert request.headers.get("content-type") == content_type
    assert request.headers.get("x-upsert") == "false"
    assert request.content == CONTENT


async def test_upload_file_sends_length_zero_when_file_is_empty() -> None:
    allure.dynamic.story(REQUEST_STORY)

    # Arrange
    answers = QueuedAnswers(httpx.Response(200, json={"Key": "invented"}))

    # Act
    await _build_adapter(answers).upload_file(StorageBucket.LETTERS, PATH, b"")

    # Assert
    assert answers.requests[0].headers.get("content-length") == "0"


async def test_download_file_asks_the_address_for_private_files() -> None:
    allure.dynamic.story(REQUEST_STORY)

    # Arrange
    answers = QueuedAnswers(httpx.Response(200, content=CONTENT))

    # Act
    content = await _build_adapter(answers).download_file(StorageBucket.LETTERS, PATH)

    # Assert
    [request] = answers.requests
    assert request.method == "GET"
    assert str(request.url) == DOWNLOAD_URL
    assert request.headers.get("accept-encoding") == "identity"
    assert content == CONTENT


async def test_delete_files_sends_all_paths_in_one_request() -> None:
    allure.dynamic.story(REQUEST_STORY)

    # Arrange
    answers = QueuedAnswers(httpx.Response(200, json=[{"name": PATH}]))

    # Act
    await _build_adapter(answers).delete_files(
        StorageBucket.LETTERS, [PATH, OTHER_PATH]
    )

    # Assert
    [request] = answers.requests
    assert request.method == "DELETE"
    assert str(request.url) == DELETE_URL
    assert request.headers.get("content-type") == "application/json"
    assert json.loads(request.content) == {"prefixes": [PATH, OTHER_PATH]}


async def test_delete_files_sends_a_second_request_when_over_1000_files() -> None:
    allure.dynamic.story(REQUEST_STORY)

    # Arrange
    paths = [f"{USER_ID}/{number:08x}{FILE_ID[8:]}" for number in range(1001)]
    answers = QueuedAnswers(httpx.Response(200, json=[]), httpx.Response(200, json=[]))

    # Act
    await _build_adapter(answers).delete_files(StorageBucket.LETTERS, paths)

    # Assert
    sent_paths = [
        json.loads(request.content)["prefixes"] for request in answers.requests
    ]
    assert sent_paths == [paths[:1000], paths[1000:]]


def _build_list_page(**changed_values: object) -> dict[str, object]:
    # The form of a real answer, with one file and no next page.
    return {
        "folders": [],
        "objects": [{"name": OTHER_PATH, "created_at": "2026-12-26T11:49:34.190Z"}],
        "hasNext": False,
        **changed_values,
    }


async def test_list_source_files_sends_the_cursor_of_the_last_page() -> None:
    allure.dynamic.story(REQUEST_STORY)

    # Arrange
    answers = QueuedAnswers(
        httpx.Response(200, json=_build_list_page(hasNext=True, nextCursor="abc")),
        httpx.Response(200, json=_build_list_page(objects=[])),
    )

    # Act
    [stored_file] = await _build_adapter(answers).list_source_files()

    # Assert: the address has the bucket `sources` and no other one.
    assert [str(request.url) for request in answers.requests] == [LIST_URL, LIST_URL]
    assert [json.loads(request.content) for request in answers.requests] == [
        {"limit": 1000},
        {"limit": 1000, "cursor": "abc"},
    ]
    assert stored_file.storage_path == OTHER_PATH
    assert stored_file.created_at == datetime(2026, 12, 26, 11, 49, 34, 190000, UTC)
    assert OTHER_PATH not in repr(stored_file)


# Every answer that a caller could take for a complete list by mistake.
INCOMPLETE_LIST_ANSWERS: dict[str, bytes] = {
    "no_json": b"<html>",
    "a_list": b"[]",
    "no_objects": b'{"folders": [], "hasNext": false}',
    "no_has_next": b'{"folders": [], "objects": []}',
    "has_next_is_a_text": json.dumps(_build_list_page(hasNext="false")).encode(),
    "no_cursor": json.dumps(_build_list_page(hasNext=True)).encode(),
    "empty_cursor": json.dumps(_build_list_page(hasNext=True, nextCursor="")).encode(),
    "folder": json.dumps(_build_list_page(folders=[{"name": "a"}])).encode(),
    "entry_is_a_text": json.dumps(_build_list_page(objects=["a"])).encode(),
    "no_time": json.dumps(_build_list_page(objects=[{"name": PATH}])).encode(),
    "empty_time": json.dumps(
        _build_list_page(objects=[{"name": PATH, "created_at": None}])
    ).encode(),
    "time_without_zone": json.dumps(
        _build_list_page(objects=[{"name": PATH, "created_at": "2026-12-26T11:49:34"}])
    ).encode(),
}


@pytest.mark.parametrize("answer_name", list(INCOMPLETE_LIST_ANSWERS))
async def test_list_source_files_raises_when_a_page_is_not_complete(
    answer_name: str,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: the first page is good, so its files would be there.
    answers = QueuedAnswers(
        httpx.Response(200, json=_build_list_page(hasNext=True, nextCursor="abc")),
        httpx.Response(200, content=INCOMPLETE_LIST_ANSWERS[answer_name]),
    )

    # Act and assert
    with pytest.raises(StorageUnavailableError) as raised:
        await _build_adapter(answers).list_source_files()
    assert PATH not in "".join(traceback.format_exception(raised.value))


async def test_list_source_files_raises_when_the_list_has_no_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: three pages are allowed, and the third one names a fourth.
    monkeypatch.setattr(supabase, "MAX_LIST_REQUESTS", 3)
    endless_page = _build_list_page(hasNext=True, nextCursor="abc")
    answers = QueuedAnswers(*(httpx.Response(200, json=endless_page),) * 4)

    # Act and assert
    with pytest.raises(StorageUnavailableError):
        await _build_adapter(answers).list_source_files()
    assert len(answers.requests) == 3


@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_sends_the_secret_key_only_in_the_apikey_header(
    method_name: str,
) -> None:
    allure.dynamic.story(KEY_HANDLING_STORY)

    # Arrange: a good answer in the form that the method expects.
    body = _build_list_page() if method_name == "list_source_files" else []
    answers = QueuedAnswers(httpx.Response(200, json=body))

    # Act
    await METHOD_CALLS[method_name](_build_adapter(answers))

    # Assert
    [request] = answers.requests
    key = SECRET_KEY.get_secret_value()
    header_names_with_key = [
        name for name, value in request.headers.items() if key in value
    ]
    assert header_names_with_key == ["apikey"]
    assert "authorization" not in request.headers
    assert key not in str(request.url)
    assert key.encode() not in request.content


@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_does_not_follow_a_redirect(method_name: str) -> None:
    allure.dynamic.story(KEY_HANDLING_STORY)

    # Arrange: the second answer would be a success.
    answers = QueuedAnswers(
        httpx.Response(307, headers={"location": "https://other.example.test/"}),
        httpx.Response(200, json=[]),
    )

    # Act
    with pytest.raises(StorageRequestRefusedError):
        await METHOD_CALLS[method_name](_build_adapter(answers))

    # Assert
    assert len(answers.requests) == 1


@pytest.mark.parametrize("code", ["KeyAlreadyExists", "ResourceAlreadyExists"])
@pytest.mark.parametrize("http_status", [400, 409])
async def test_upload_file_reads_the_existing_file_from_the_error_code(
    http_status: int, code: str
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    answer = build_storage_error_answer(409, code, "Duplicate", http_status=http_status)

    # Act and assert
    with pytest.raises(StorageFileAlreadyExistsError):
        await _build_adapter(QueuedAnswers(answer)).upload_file(
            StorageBucket.LETTERS, PATH, CONTENT
        )


@pytest.mark.parametrize("http_status", [400, 404])
async def test_download_file_reads_the_missing_file_from_the_error_code(
    http_status: int,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    answer = build_storage_error_answer(
        404, "NoSuchKey", "not_found", http_status=http_status
    )

    # Act and assert
    with pytest.raises(StorageFileNotFoundError):
        await _build_adapter(QueuedAnswers(answer)).download_file(
            StorageBucket.LETTERS, PATH
        )


@pytest.mark.parametrize("http_status", [400, 404])
async def test_download_file_is_refused_when_the_bucket_is_missing(
    http_status: int,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: also a 404, but the setup is wrong and not one file is gone.
    answer = build_storage_error_answer(
        404, "NoSuchBucket", "Bucket not found", http_status=http_status
    )

    # Act and assert
    with pytest.raises(StorageRequestRefusedError):
        await _build_adapter(QueuedAnswers(answer)).download_file(
            StorageBucket.LETTERS, PATH
        )


# Answers that mean "try again later". Some of them hide behind the HTTP
# status 400, and some come from a gateway without a JSON body.
TEMPORARY_ANSWERS: dict[str, Callable[[], httpx.Response]] = {
    "500": lambda: build_storage_error_answer(
        500, "InternalError", "internal", http_status=500
    ),
    "500_with_4xx_in_body": lambda: build_storage_error_answer(
        400, "InternalError", "internal", http_status=500
    ),
    "502_without_json": lambda: httpx.Response(502, text="<html>bad gateway</html>"),
    "503_empty": lambda: httpx.Response(503),
    "544": lambda: build_storage_error_answer(
        544, "DatabaseTimeout", "timeout", http_status=544
    ),
    "429": lambda: build_storage_error_answer(
        429, "SlowDown", "too_many_connections", http_status=429
    ),
    "429_in_400": lambda: build_storage_error_answer(429, "SlowDown", "slow"),
    "503_in_400": lambda: build_storage_error_answer(503, "LockTimeout", "lock"),
}

# Answers that would be the same the next time.
REFUSING_ANSWERS: dict[str, Callable[[], httpx.Response]] = {
    "401_without_json": lambda: httpx.Response(401, text="Unauthorized"),
    "403_in_400": lambda: build_storage_error_answer(403, "AccessDenied", "no"),
    "400_in_400": lambda: build_storage_error_answer(400, "InvalidJWT", "no"),
    "415_in_400": lambda: build_storage_error_answer(415, "InvalidMimeType", "no"),
    "json_list": lambda: httpx.Response(400, json=["invented"]),
    "json_without_fields": lambda: httpx.Response(400, json={}),
    "strange_fields": lambda: httpx.Response(
        400, json={"statusCode": "5000", "code": 7}
    ),
    "status_as_success": lambda: httpx.Response(400, json={"statusCode": "200"}),
}


@pytest.mark.parametrize("answer_name", list(TEMPORARY_ANSWERS))
@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_raises_temporary_error_when_answer_can_change(
    method_name: str, answer_name: str
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    adapter = _build_adapter(QueuedAnswers(TEMPORARY_ANSWERS[answer_name]()))

    # Act
    with pytest.raises(StorageAdapterError) as raised:
        await METHOD_CALLS[method_name](adapter)

    # Assert
    assert isinstance(raised.value, StorageUnavailableError)
    assert isinstance(raised.value, TemporaryError)


@pytest.mark.parametrize("answer_name", list(REFUSING_ANSWERS))
@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_raises_lasting_error_when_answer_is_a_refusal(
    method_name: str, answer_name: str
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    adapter = _build_adapter(QueuedAnswers(REFUSING_ANSWERS[answer_name]()))

    # Act
    with pytest.raises(StorageAdapterError) as raised:
        await METHOD_CALLS[method_name](adapter)

    # Assert
    assert not isinstance(raised.value, TemporaryError)
    assert isinstance(raised.value, StorageRequestRefusedError)


@pytest.mark.parametrize(
    "error_type",
    [
        httpx.ConnectError,
        httpx.ConnectTimeout,
        httpx.ReadTimeout,
        httpx.RemoteProtocolError,
        TimeoutError,
    ],
)
@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_method_raises_temporary_error_when_network_fails(
    method_name: str, error_type: type[Exception]
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    adapter = _build_adapter(QueuedAnswers(error_type("Invented network error.")))

    # Act and assert
    with pytest.raises(StorageUnavailableError):
        await METHOD_CALLS[method_name](adapter)


async def test_request_ends_when_the_whole_time_limit_is_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: the answer starts at once, but its body never ends.
    monkeypatch.setattr(supabase, "SUPABASE_STORAGE_REQUEST_TIMEOUT_SECONDS", 0.05)

    async def _send_body_that_never_ends() -> AsyncIterator[bytes]:
        while True:
            yield b"x"
            await asyncio.sleep(0.01)

    answers = QueuedAnswers(httpx.Response(200, content=_send_body_that_never_ends()))

    # Act and assert: without the limit the 5 seconds end the test.
    async with asyncio.timeout(5):
        with pytest.raises(StorageUnavailableError):
            await _build_adapter(answers).download_file(StorageBucket.LETTERS, PATH)


async def test_every_step_of_a_request_has_a_time_limit() -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    answers = QueuedAnswers(httpx.Response(200, content=CONTENT))

    # Act
    await _build_adapter(answers).download_file(StorageBucket.LETTERS, PATH)

    # Assert
    assert answers.requests[0].extensions.get("timeout") == {
        "connect": 10.0,
        "read": 10.0,
        "write": 10.0,
        "pool": 10.0,
    }


async def test_download_file_stops_reading_when_answer_is_too_large() -> None:
    allure.dynamic.story(FILE_STORY)

    # Arrange: 20 parts of 1 MiB, and no `Content-Length`. The limit is 11 MiB.
    part = bytes(1024 * 1024)
    sent_parts: list[int] = []

    async def _send_large_body() -> AsyncIterator[bytes]:
        for part_number in range(20):
            sent_parts.append(part_number)
            yield part

    answers = QueuedAnswers(httpx.Response(200, content=_send_large_body()))

    # Act
    with pytest.raises(StorageFileTooLargeError) as raised:
        await _build_adapter(answers).download_file(StorageBucket.LETTERS, PATH)

    # Assert
    assert not isinstance(raised.value, TemporaryError)
    assert STORAGE_BUCKET_RULES[StorageBucket.LETTERS].max_file_bytes == 11 * len(part)
    assert len(sent_parts) == 12


@pytest.mark.parametrize("body", [b"not json", b'{"message": "invented"}'])
async def test_delete_files_raises_unavailable_when_success_has_no_list(
    body: bytes,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    answers = QueuedAnswers(httpx.Response(200, content=body))

    # Act and assert
    with pytest.raises(StorageUnavailableError):
        await _build_adapter(answers).delete_files(StorageBucket.LETTERS, [PATH])


@pytest.mark.parametrize(
    ("deleted_files", "logged_counts"),
    [([{"name": PATH}, {"name": OTHER_PATH}], []), ([{"name": PATH}], [(2, 1)])],
    ids=["all_deleted", "one_missing"],
)
async def test_delete_files_logs_only_counts_when_files_were_missing(
    caplog: pytest.LogCaptureFixture,
    deleted_files: list[dict[str, str]],
    logged_counts: list[tuple[int, int]],
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    answers = QueuedAnswers(httpx.Response(200, json=deleted_files))

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        await _build_adapter(answers).delete_files(
            StorageBucket.LETTERS, [PATH, OTHER_PATH]
        )

    # Assert
    records = [vars(r) for r in caplog.records if r.name == ADAPTER_LOGGER_NAME]
    assert [
        (record.get("requested_file_count"), record.get("deleted_file_count"))
        for record in records
    ] == logged_counts
    assert USER_ID not in str(records)


async def test_error_answer_is_logged_with_status_and_code_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    answers = QueuedAnswers(build_storage_error_answer(503, "LockTimeout", "lock"))

    # Act
    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(StorageUnavailableError),
    ):
        await _build_adapter(answers).download_file(StorageBucket.LETTERS, PATH)

    # Assert
    [record] = [r for r in caplog.records if r.name == ADAPTER_LOGGER_NAME]
    assert record.levelno == logging.WARNING
    assert vars(record).get("operation_name") == "download_file"
    assert vars(record).get("bucket_name") == "letters"
    assert vars(record).get("status_code") == 503
    assert vars(record).get("storage_error_code") == "LockTimeout"


# Failures whose text or body repeats the key, the path and the content, as a
# real httpx error or the message of `InvalidKey` can do.
LEAKING_TEXT = f"{SECRET_KEY.get_secret_value()} {PATH} {CONTENT.decode()}"
LEAKING_ANSWERS: dict[str, Callable[[], httpx.Response | Exception]] = {
    "network_error": lambda: httpx.LocalProtocolError(LEAKING_TEXT),
    "text_answer": lambda: httpx.Response(400, text=LEAKING_TEXT),
    "json_answer": lambda: httpx.Response(
        400,
        json={"statusCode": LEAKING_TEXT, "code": LEAKING_TEXT, "error": LEAKING_TEXT},
    ),
    "json_answer_503": lambda: httpx.Response(503, json={"code": LEAKING_TEXT}),
}


@pytest.mark.parametrize("answer_name", list(LEAKING_ANSWERS))
@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_no_key_path_or_content_is_in_the_error_or_the_logs(
    caplog: pytest.LogCaptureFixture, method_name: str, answer_name: str
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    adapter = _build_adapter(QueuedAnswers(LEAKING_ANSWERS[answer_name]()))

    # Act
    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(StorageAdapterError) as raised,
    ):
        await METHOD_CALLS[method_name](adapter)

    # Assert: the whole chain of the error and every field of every log line.
    records = [r for r in caplog.records if r.name == ADAPTER_LOGGER_NAME]
    assert len(records) == 1
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    error_text = "".join(traceback.format_exception_only(raised.value))
    all_text = error_text + repr(raised.value) + str([vars(r) for r in records])
    for secret_text in (SECRET_KEY.get_secret_value(), USER_ID, CONTENT.decode()):
        assert secret_text not in all_text
