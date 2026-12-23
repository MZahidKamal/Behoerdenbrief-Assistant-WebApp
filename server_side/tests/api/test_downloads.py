"""API tests: `GET /api/v1/downloads/{download_token}` (T-140).

The app is the real one, with a clock that stands still. The storage, the
token store and the rate limit counters are in memory, so no Supabase and no
Redis is needed. The files are encrypted with the invented test key. Every id
and every file content is invented. No request has a login.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import allure
import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Response

from app.core.config import load_settings
from app.core.download_tokens import (
    DownloadDisposition,
    FileDownload,
    create_download_token,
)
from app.core.file_storage import store_encrypted_file
from app.core.logging import configure_logging
from app.core.rate_limit import RateLimiter
from app.integrations.storage.base import StorageBucket
from app.integrations.storage.fake import FakeStorageAdapter
from app.main import create_app
from tests.support.in_memory_download_token_store import InMemoryDownloadTokenStore
from tests.support.in_memory_rate_limit_counter_store import (
    InMemoryRateLimitCounterStore,
)
from tests.support.logging_state import keep_logging_state
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("downloads")]

# The rules these tests check (RULES §10.3).
DOWNLOAD_STORY = "API_DESIGN §4.7"
HEADER_STORY = "SECURITY §12"
LOG_STORY = "SECURITY §15"

START = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
USER_ID = UUID("11111111-1111-4111-8111-111111111111")
LETTER_ID = UUID("22222222-2222-4222-8222-222222222222")

DOWNLOAD_PATH = "/api/v1/downloads/"
MASKED_PATH = "/api/v1/downloads/***"

# The strict rule of every other answer, copied by hand on purpose. The
# frontend origin is the one from `tests/conftest.py`.
STRICT_POLICY = "default-src 'none'; frame-ancestors 'none'"
INLINE_POLICY = "default-src 'none'; frame-ancestors https://app.example.test"

# A few invented bytes, also ones that are no text.
FILE_CONTENT = b"%PDF-1.7 invented content \x00\xff\r\n end"


@dataclass
class DownloadTestApp:
    """The app of one test and the fakes behind it.

    Attributes:
        application: The real app.
        storage_adapter: The files. A test can damage them or stop them.
        token_store: The token values.
        clock: The clock of the app.
        client: An HTTP client without a login. After an unexpected error it
            returns the 500 answer, like a real server.
    """

    application: FastAPI
    storage_adapter: FakeStorageAdapter
    token_store: InMemoryDownloadTokenStore
    clock: ManualClock
    client: httpx.AsyncClient


class BrokenStorageAdapter(FakeStorageAdapter):
    """A storage with a bug: every download ends in an unexpected error."""

    async def download_file(self, bucket: StorageBucket, storage_path: str) -> bytes:
        """Fail with an error that no code expects.

        Args:
            bucket: Not used.
            storage_path: Not used.

        Raises:
            RuntimeError: Always.
        """
        raise RuntimeError("invented-inner-detail")


@pytest.fixture
async def download_app() -> AsyncIterator[DownloadTestApp]:
    """Give the real app with all outside parts in memory.

    Yields:
        The app, its fakes and a client.
    """
    application = create_app()
    clock = ManualClock(START)
    storage_adapter = FakeStorageAdapter()
    token_store = InMemoryDownloadTokenStore()
    application.state.clock = clock
    application.state.storage_adapter = storage_adapter
    application.state.download_token_store = token_store
    application.state.rate_limiter = RateLimiter(InMemoryRateLimitCounterStore(), clock)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        yield DownloadTestApp(application, storage_adapter, token_store, clock, client)


async def _store_file(
    download_app: DownloadTestApp,
    *,
    bucket: StorageBucket = StorageBucket.LETTERS,
    content_type: str = "application/pdf",
    file_name: str = "letter_page_1.pdf",
    disposition: DownloadDisposition = DownloadDisposition.INLINE,
) -> FileDownload:
    storage_path = await store_encrypted_file(
        FILE_CONTENT,
        bucket,
        user_id=USER_ID,
        letter_id=None if bucket == StorageBucket.EXPORTS else LETTER_ID,
        storage_adapter=download_app.storage_adapter,
        encryption_keys=download_app.application.state.encryption_keys,
    )
    return FileDownload(
        bucket=bucket,
        storage_path=storage_path,
        content_type=content_type,
        file_name=file_name,
        disposition=disposition,
    )


async def _create_url(
    download_app: DownloadTestApp, file_download: FileDownload
) -> str:
    download_token_response = await create_download_token(
        file_download,
        download_token_store=download_app.token_store,
        clock=download_app.clock,
    )
    return download_token_response.download_url


async def _store_file_and_create_url(download_app: DownloadTestApp) -> str:
    return await _create_url(download_app, await _store_file(download_app))


def _assert_download_problem(
    response: httpx.Response, status: int, code: str, title: str
) -> None:
    # The whole body, so a new field or a detail about the cause is found.
    detail = title
    if status == 500:
        detail = "An unexpected error happened. Please try again later."
    assert response.status_code == status
    assert response.headers.get("content-type") == "application/problem+json"
    assert response.headers.get("content-security-policy") == STRICT_POLICY
    assert response.json() == {
        "type": f"https://app.example.test/problems/{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": MASKED_PATH,
        "code": code,
    }


def _assert_invalid_token(response: httpx.Response) -> None:
    _assert_download_problem(
        response, 404, "download_token_invalid", "Download token invalid"
    )


# --- The good answer ----------------------------------------------------------


@pytest.mark.parametrize(
    ("bucket", "content_type", "file_name", "disposition", "expected_policy"),
    [
        ("letters", "image/jpeg", "letter_page_1.jpg", "inline", INLINE_POLICY),
        ("letters", "image/png", "letter_page_2.png", "inline", INLINE_POLICY),
        ("letters", "application/pdf", "letter_page_3.pdf", "inline", INLINE_POLICY),
        ("replies", "application/pdf", "reply_1_v1.pdf", "attachment", STRICT_POLICY),
        ("letters", "image/jpeg", "letter_page_1.jpg", "attachment", STRICT_POLICY),
        ("letters", "image/png", "letter_page_2.png", "attachment", STRICT_POLICY),
        ("exports", "application/zip", "data_export.zip", "attachment", STRICT_POLICY),
    ],
)
async def test_download_file_returns_exact_bytes_and_headers_when_token_is_valid(
    download_app: DownloadTestApp,
    bucket: str,
    content_type: str,
    file_name: str,
    disposition: str,
    expected_policy: str,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    file_download = await _store_file(
        download_app,
        bucket=StorageBucket(bucket),
        content_type=content_type,
        file_name=file_name,
        disposition=DownloadDisposition(disposition),
    )
    download_url = await _create_url(download_app, file_download)

    # Act
    response = await download_app.client.get(download_url)

    # Assert: every header of the answer, so an unplanned one is found too.
    assert response.status_code == 200
    assert response.content == FILE_CONTENT
    assert dict(response.headers) == {
        "content-type": content_type,
        "content-length": str(len(FILE_CONTENT)),
        "content-disposition": f'{disposition}; filename="{file_name}"',
        "accept-ranges": "none",
        "cache-control": "no-store",
        "content-security-policy": expected_policy,
        "strict-transport-security": "max-age=63072000; includeSubDomains",
        "x-content-type-options": "nosniff",
        "referrer-policy": "strict-origin-when-cross-origin",
        "permissions-policy": "camera=(), microphone=(), geolocation=()",
        "vary": "Origin",
    }


async def test_download_file_returns_whole_file_when_range_is_asked(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_url = await _store_file_and_create_url(download_app)

    # Act
    response = await download_app.client.get(
        download_url, headers={"Range": "bytes=0-3"}
    )

    # Assert: a second request for the rest would find a used token.
    assert response.status_code == 200
    assert response.content == FILE_CONTENT
    assert "content-range" not in response.headers


async def test_head_request_keeps_token_when_token_is_valid(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_url = await _store_file_and_create_url(download_app)

    # Act
    head_response = await download_app.client.head(download_url)
    get_response = await download_app.client.get(download_url)

    # Assert
    assert head_response.status_code == 405
    assert head_response.headers.get("allow") == "GET"
    assert get_response.status_code == 200


# --- An invalid token ---------------------------------------------------------


async def test_download_file_returns_404_when_token_is_used_again(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_url = await _store_file_and_create_url(download_app)
    first_response = await download_app.client.get(download_url)

    # Act
    second_response = await download_app.client.get(download_url)

    # Assert
    assert first_response.status_code == 200
    _assert_invalid_token(second_response)


@pytest.mark.parametrize("download_token", ["A" * 43, "short", "A" * 500, "%22", "ü"])
async def test_download_file_returns_404_when_token_is_unknown_or_malformed(
    download_app: DownloadTestApp, download_token: str
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    response = await download_app.client.get(f"{DOWNLOAD_PATH}{download_token}")

    # Assert
    _assert_invalid_token(response)


async def test_download_file_returns_404_when_token_is_15_minutes_old(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_url = await _store_file_and_create_url(download_app)
    download_app.clock.move_forward(timedelta(minutes=15))

    # Act
    response = await download_app.client.get(download_url)

    # Assert
    _assert_invalid_token(response)


async def test_download_file_returns_404_when_stored_value_is_damaged(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_url = await _store_file_and_create_url(download_app)
    (key,) = download_app.token_store.values
    download_app.token_store.values[key] = b"{}"

    # Act
    response = await download_app.client.get(download_url)

    # Assert
    _assert_invalid_token(response)


async def test_download_file_returns_404_when_file_was_deleted(
    download_app: DownloadTestApp, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange: the letter was deleted after the token was created.
    download_url = await _store_file_and_create_url(download_app)
    download_app.storage_adapter.files.clear()

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await download_app.client.get(download_url)

    # Assert: the same answer, and one line that explains it to us.
    _assert_invalid_token(response)
    (record,) = caplog.records
    assert record.levelno == logging.INFO
    assert record.getMessage() == "The file of a download token does not exist."
    assert vars(record).get("bucket_name") == "letters"


# --- A service is down or the file is broken ----------------------------------


async def test_download_file_returns_503_and_uses_token_when_storage_is_down(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_url = await _store_file_and_create_url(download_app)
    download_app.storage_adapter.is_unavailable = True

    # Act: the storage works again before the second request.
    first_response = await download_app.client.get(download_url)
    download_app.storage_adapter.is_unavailable = False
    second_response = await download_app.client.get(download_url)

    # Assert
    _assert_download_problem(
        first_response, 503, "service_unavailable", "Service unavailable"
    )
    _assert_invalid_token(second_response)


async def test_download_file_returns_503_when_token_store_is_down(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_url = await _store_file_and_create_url(download_app)
    download_app.token_store.is_unavailable = True

    # Act
    response = await download_app.client.get(download_url)

    # Assert
    _assert_download_problem(
        response, 503, "service_unavailable", "Service unavailable"
    )


async def test_download_file_returns_500_when_storage_refuses_request(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange: for example a wrong secret key.
    download_url = await _store_file_and_create_url(download_app)
    download_app.storage_adapter.is_refusing_requests = True

    # Act
    response = await download_app.client.get(download_url)

    # Assert
    _assert_download_problem(response, 500, "internal_error", "Internal Server Error")


@pytest.mark.parametrize("bucket", [StorageBucket.LETTERS, StorageBucket.REPLIES])
async def test_download_file_returns_500_when_file_comes_from_another_place(
    download_app: DownloadTestApp,
    caplog: pytest.LogCaptureFixture,
    bucket: StorageBucket,
) -> None:
    allure.dynamic.story("SECURITY §5.2")

    # Arrange: somebody puts the stored bytes of one file into the place of
    # another one, in the same bucket or in another bucket.
    other_download = await _store_file(download_app)
    file_download = await _store_file(download_app, bucket=bucket)
    files = download_app.storage_adapter.files
    files[bucket, file_download.storage_path] = files[
        StorageBucket.LETTERS, other_download.storage_path
    ]
    download_url = await _create_url(download_app, file_download)

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = await download_app.client.get(download_url)

    # Assert: no byte of the file is in the answer, and there is a log line.
    _assert_download_problem(response, 500, "internal_error", "Internal Server Error")
    assert [record.getMessage() for record in caplog.records] == [
        "A file could not be decrypted."
    ]


# --- Who may frame an answer --------------------------------------------------


@pytest.mark.parametrize(
    ("path", "status_code"),
    [
        ("/test-only/inline-file", 200),
        ("/api/v1/downloads-test-only", 200),
        ("/api/v1/downloads/test-only/refused", 403),
    ],
)
async def test_answer_keeps_strict_policy_when_it_is_no_good_download(
    download_app: DownloadTestApp, path: str, status_code: int
) -> None:
    allure.dynamic.story(HEADER_STORY)

    # Arrange: answers that look like a download, but only in part.
    @download_app.application.get(path)
    async def get_inline_file_for_test() -> Response:
        return Response(
            b"invented",
            status_code=status_code,
            headers={
                "Content-Disposition": 'inline; filename="invented.pdf"',
                "Content-Security-Policy": "frame-ancestors *",
            },
        )

    # Act
    response = await download_app.client.get(path)

    # Assert: a policy that a route sets itself is still replaced.
    assert response.status_code == status_code
    assert response.headers.get_list("content-security-policy") == [STRICT_POLICY]


# --- The general rate limit ---------------------------------------------------


async def test_download_file_returns_429_and_keeps_token_when_limit_is_passed(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story("SECURITY §11")

    # Arrange: one request per minute.
    download_url = await _store_file_and_create_url(download_app)
    groups = download_app.application.state.rate_limit_groups
    download_app.application.state.rate_limit_groups = replace(
        groups, general_ip=replace(groups.general_ip, limit=1)
    )
    await download_app.client.get(f"{DOWNLOAD_PATH}{'A' * 43}")

    # Act
    refused_response = await download_app.client.get(download_url)
    download_app.clock.move_forward(timedelta(minutes=1))
    later_response = await download_app.client.get(download_url)

    # Assert: this token still works, so the answer must not repeat it.
    _assert_download_problem(refused_response, 429, "rate_limited", "Too many requests")
    assert later_response.status_code == 200


# --- No token in the logs -----------------------------------------------------


@asynccontextmanager
async def _run_real_server(application: FastAPI) -> AsyncIterator[str]:
    # A real Uvicorn on a free port, because only Uvicorn writes the access
    # line and the traceback of an unexpected error.
    server = uvicorn.Server(
        uvicorn.Config(
            application,
            host="127.0.0.1",
            port=0,
            log_config=None,
            log_level="debug",
            lifespan="off",
        )
    )
    server_task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(10):
            while not server.started:
                await asyncio.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await server_task


async def test_log_has_no_token_when_downloads_succeed_and_fail(
    download_app: DownloadTestApp, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(LOG_STORY)

    # Arrange: one token for each way through the code.
    application = download_app.application
    file_download = await _store_file(download_app)
    download_urls = [await _create_url(download_app, file_download) for _ in range(6)]
    broken_adapter = BrokenStorageAdapter()
    settings = load_settings().model_copy(update={"log_level": "DEBUG"})

    # Act: good, used again, storage down, refused, bug, not decryptable and
    # token store down.
    with keep_logging_state():
        configure_logging(settings)
        async with (
            _run_real_server(application) as address,
            httpx.AsyncClient(base_url=address, trust_env=False) as client,
        ):
            responses = [
                await client.get(download_urls[0]),
                await client.get(download_urls[0]),
            ]
            download_app.storage_adapter.is_unavailable = True
            responses.append(await client.get(download_urls[1]))
            download_app.storage_adapter.is_unavailable = False
            download_app.storage_adapter.is_refusing_requests = True
            responses.append(await client.get(download_urls[2]))
            download_app.storage_adapter.is_refusing_requests = False
            application.state.storage_adapter = broken_adapter
            responses.append(await client.get(download_urls[3]))
            application.state.storage_adapter = download_app.storage_adapter
            for place in download_app.storage_adapter.files:
                download_app.storage_adapter.files[place] = b"\x01" + bytes(60)
            responses.append(await client.get(download_urls[4]))
            download_app.token_store.is_unavailable = True
            responses.append(await client.get(download_urls[5]))

    # Assert: every way was really used, and Uvicorn wrote a line for each.
    output = capsys.readouterr().out
    statuses = [response.status_code for response in responses]
    assert statuses == [200, 404, 503, 500, 500, 500, 503]
    assert output.count(f"GET {MASKED_PATH} HTTP") == len(responses)
    assert "invented-inner-detail" in output
    assert "DecryptionFailedError" in output

    # No token is in a log line or in the body of an error.
    error_texts = "".join(response.text for response in responses[1:])
    for download_url in download_urls:
        download_token = download_url.removeprefix(DOWNLOAD_PATH)
        assert download_token not in output
        assert download_token not in error_texts
    assert "invented-inner-detail" not in error_texts


# --- The API documentation ----------------------------------------------------


async def test_openapi_describes_download_when_document_is_built(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story("API_DESIGN §1.11")

    # Act
    document = download_app.application.openapi()
    operation = document["paths"]["/api/v1/downloads/{download_token}"]["get"]

    # Assert: the name, the tag and no login.
    assert operation.get("operationId") == "download_file"
    assert operation.get("tags") == ["downloads"]
    assert "security" not in operation

    # The file is binary, in the four types of API_DESIGN §4.7.
    assert operation["responses"]["200"].get("content") == {
        content_type: {"schema": {"type": "string", "format": "binary"}}
        for content_type in (
            "image/jpeg",
            "image/png",
            "application/pdf",
            "application/zip",
        )
    }


async def test_openapi_describes_download_errors_when_document_is_built(
    download_app: DownloadTestApp,
) -> None:
    allure.dynamic.story("API_DESIGN §1.11")

    # Act
    document = download_app.application.openapi()
    responses = document["paths"]["/api/v1/downloads/{download_token}"]["get"][
        "responses"
    ]

    # Assert: any token text is accepted, so a 422 cannot happen.
    assert list(responses) == ["200", "404", "4XX", "500", "503"]
    for status_code in ("404", "4XX", "500", "503"):
        content = responses[status_code].get("content", {})
        assert list(content) == ["application/problem+json"]
        schema = content["application/problem+json"]["schema"]
        assert schema.get("required") == [
            "type",
            "title",
            "status",
            "detail",
            "instance",
            "code",
        ]
        # A reference inside this schema would point to nothing.
        assert "$ref" not in str(schema)
