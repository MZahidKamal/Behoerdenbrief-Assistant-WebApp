"""Unit tests for the one-time tokens in `app/core/download_tokens.py`.

The tests use a store in memory and a clock that the test moves forward, so
none of them needs Redis or waits (RULES §10.2). The Redis store has its own
tests in `tests/integration/test_redis_download_token_store.py`.
"""

import hashlib
import json
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import allure
import pytest

from app.core.download_tokens import (
    DownloadDisposition,
    DownloadNotAllowedError,
    DownloadTokenResponse,
    DownloadTokenStoreUnavailableError,
    FileDownload,
    create_download_token,
    take_file_download,
)
from app.integrations.storage.base import StorageBucket
from tests.support.in_memory_download_token_store import InMemoryDownloadTokenStore
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
DOWNLOAD_STORY = "SECURITY §7"
LOG_STORY = "SECURITY §15"

# With part of a second, so a test sees that the end time has whole seconds.
START = datetime(2026, 12, 23, 12, 0, 0, 250000, tzinfo=UTC)
END = datetime(2026, 12, 23, 12, 15, 0, tzinfo=UTC)
FIFTEEN_MINUTES_IN_SECONDS = 900

DOWNLOAD_PATH = "/api/v1/downloads/"

# Invented ids.
STORAGE_PATH = (
    "11111111-1111-4111-8111-111111111111/"
    "22222222-2222-4222-8222-222222222222/"
    "33333333-3333-4333-8333-333333333333"
)
LETTER_PAGE = FileDownload(
    bucket=StorageBucket.LETTERS,
    storage_path=STORAGE_PATH,
    content_type="application/pdf",
    file_name="letter_page_1.pdf",
    disposition=DownloadDisposition.INLINE,
)


@pytest.fixture
def token_store() -> InMemoryDownloadTokenStore:
    """Give an empty token store.

    Returns:
        The store in memory.
    """
    return InMemoryDownloadTokenStore()


@pytest.fixture
def clock() -> ManualClock:
    """Give a clock that stands still until the test moves it.

    Returns:
        The clock.
    """
    return ManualClock(START)


def _get_token(download_token_response: DownloadTokenResponse) -> str:
    return download_token_response.download_url.removeprefix(DOWNLOAD_PATH)


async def _create_token(
    token_store: InMemoryDownloadTokenStore,
    clock: ManualClock,
    file_download: FileDownload = LETTER_PAGE,
) -> str:
    return _get_token(
        await create_download_token(
            file_download, download_token_store=token_store, clock=clock
        )
    )


# --- Create -------------------------------------------------------------------


async def test_create_download_token_returns_path_and_end_when_file_is_allowed(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    download_token_response = await create_download_token(
        LETTER_PAGE, download_token_store=token_store, clock=clock
    )

    # Assert: the form of API_DESIGN §1.8, with whole seconds (§1.4). 32
    # random bytes are 43 characters in URL-safe base64.
    assert download_token_response.model_dump(mode="json") == {
        "download_url": DOWNLOAD_PATH + _get_token(download_token_response),
        "expires_at": "2026-12-23T12:15:00Z",
    }
    assert len(_get_token(download_token_response)) == 43


async def test_create_download_token_stores_only_hash_when_token_is_new(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    download_token = await _create_token(token_store, clock)

    # Assert: the key is the hash, and the value does not hold the token.
    token_hash = hashlib.sha256(download_token.encode("ascii")).hexdigest()
    assert list(token_store.values) == [f"download_token:{token_hash}"]
    assert download_token.encode("ascii") not in b"".join(token_store.values.values())


async def test_create_download_token_stores_these_fields_when_token_is_new(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    await _create_token(token_store, clock)

    # Assert: nothing more than the download needs.
    (stored_value,) = token_store.values.values()
    assert json.loads(stored_value) == {
        "bucket": "letters",
        "storage_path": STORAGE_PATH,
        "content_type": "application/pdf",
        "file_name": "letter_page_1.pdf",
        "disposition": "inline",
        "expires_at": "2026-12-23T12:15:00Z",
    }


async def test_create_download_token_sets_15_minutes_expiry_when_token_is_new(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    await _create_token(token_store, clock)

    # Assert
    assert list(token_store.expiry_seconds_by_key.values()) == [
        FIFTEEN_MINUTES_IN_SECONDS
    ]


async def test_create_download_token_returns_new_token_when_called_twice(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    first_token = await _create_token(token_store, clock)
    second_token = await _create_token(token_store, clock)

    # Assert
    assert first_token != second_token


def test_download_token_response_hides_path_when_printed() -> None:
    allure.dynamic.story(LOG_STORY)

    # Arrange
    download_token_response = DownloadTokenResponse(
        download_url=f"{DOWNLOAD_PATH}invented-token", expires_at=END
    )

    # Act
    printed_text = repr(download_token_response) + str(download_token_response)

    # Assert: a log line with this object does not show the token.
    assert "invented-token" not in printed_text


# --- What a download may be ---------------------------------------------------


@pytest.mark.parametrize(
    ("content_type", "file_name", "disposition"),
    [
        ("image/jpeg", "letter_page_1.jpg", DownloadDisposition.INLINE),
        ("image/png", "letter_page_10.png", DownloadDisposition.INLINE),
        ("application/pdf", "reply_draft_TR-2026_1.pdf", DownloadDisposition.INLINE),
        ("application/pdf", "reply_TR-2026_v2.pdf", DownloadDisposition.ATTACHMENT),
        ("application/zip", "data_export_2026-12-23.zip", "attachment"),
    ],
)
def test_file_download_accepts_values_when_type_and_name_fit(
    content_type: str, file_name: str, disposition: DownloadDisposition
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act: the names of API_DESIGN §1.8.
    file_download = replace(
        LETTER_PAGE,
        content_type=content_type,
        file_name=file_name,
        disposition=DownloadDisposition(disposition),
    )

    # Assert
    assert file_download.file_name == file_name


def test_file_download_raises_error_when_bucket_is_sources() -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act and assert: its files are not encrypted and need no token.
    with pytest.raises(DownloadNotAllowedError, match="bucket"):
        replace(LETTER_PAGE, bucket=StorageBucket.SOURCES)


@pytest.mark.parametrize(
    "content_type",
    ["text/html", "image/svg+xml", "image/heic", "application/pdf\r\nX: y", ""],
)
def test_file_download_raises_error_when_content_type_is_unknown(
    content_type: str,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act and assert: a page in HTML or SVG could run scripts.
    with pytest.raises(DownloadNotAllowedError, match="content type"):
        replace(LETTER_PAGE, content_type=content_type)


@pytest.mark.parametrize(
    "file_name",
    [
        "",
        ".pdf",
        "letter_page_1",
        "letter_page_1.PDF",
        "letter_page_1.jpg",
        "letter_page_1.exe.pdf",
        "letter page 1.pdf",
        "../letter_page_1.pdf",
        "letter/page_1.pdf",
        'letter"; filename="evil.pdf',
        "letter;page.pdf",
        "letter_page_1.pdf\n",
        "letter\r\nSet-Cookie: a=b.pdf",
        "Führerschein.pdf",
        "letter_page_১.pdf",
        "a" * 101 + ".pdf",
    ],
)
def test_file_download_raises_error_when_file_name_is_unsafe(file_name: str) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act: the name goes into a header, so it must not change the header.
    with pytest.raises(DownloadNotAllowedError, match="file name") as error_information:
        replace(LETTER_PAGE, file_name=file_name)

    # Assert: the message does not repeat the name.
    assert file_name == "" or file_name not in str(error_information.value)


def test_file_download_raises_error_when_zip_is_inline() -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act and assert
    with pytest.raises(DownloadNotAllowedError, match="ZIP"):
        FileDownload(
            bucket=StorageBucket.EXPORTS,
            storage_path=STORAGE_PATH,
            content_type="application/zip",
            file_name="data_export_2026-12-23.zip",
            disposition=DownloadDisposition.INLINE,
        )


@pytest.mark.parametrize("storage_path", ["", "letter.pdf", f"../{STORAGE_PATH}"])
def test_file_download_raises_error_when_storage_path_is_wrong(
    storage_path: str,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act and assert
    with pytest.raises(DownloadNotAllowedError, match="path"):
        replace(LETTER_PAGE, storage_path=storage_path)


# --- Use ----------------------------------------------------------------------


async def test_take_file_download_returns_file_when_token_is_valid(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_token = await _create_token(token_store, clock)

    # Act
    file_download = await take_file_download(
        download_token, download_token_store=token_store, clock=clock
    )

    # Assert
    assert file_download == LETTER_PAGE


async def test_take_file_download_returns_none_when_token_was_used(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_token = await _create_token(token_store, clock)
    await take_file_download(
        download_token, download_token_store=token_store, clock=clock
    )

    # Act
    second_result = await take_file_download(
        download_token, download_token_store=token_store, clock=clock
    )

    # Assert
    assert second_result is None


@pytest.mark.parametrize(
    ("moment", "is_valid"),
    [
        (END - timedelta(microseconds=1), True),
        (END, False),
        (END + timedelta(seconds=1), False),
    ],
    ids=["just_before_the_end", "at_the_end", "after_the_end"],
)
async def test_take_file_download_checks_end_time_when_store_kept_the_value(
    token_store: InMemoryDownloadTokenStore,
    clock: ManualClock,
    moment: datetime,
    is_valid: bool,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange: the store in memory never deletes a value by time.
    download_token = await _create_token(token_store, clock)
    clock.move_forward(moment - START)

    # Act
    file_download = await take_file_download(
        download_token, download_token_store=token_store, clock=clock
    )

    # Assert
    assert (file_download is not None) == is_valid


async def test_take_file_download_returns_none_when_token_is_unknown(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    file_download = await take_file_download(
        "A" * 43, download_token_store=token_store, clock=clock
    )

    # Assert: the store was asked, because the form is right.
    assert file_download is None
    assert len(token_store.taken_keys) == 1


@pytest.mark.parametrize(
    "download_token",
    ["", "short", "A" * 42, "A" * 44, "A" * 42 + "=", "A" * 42 + "é", "A" * 43 + "\n"],
)
async def test_take_file_download_skips_store_when_token_form_is_impossible(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock, download_token: str
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Act
    file_download = await take_file_download(
        download_token, download_token_store=token_store, clock=clock
    )

    # Assert
    assert file_download is None
    assert token_store.taken_keys == []


@pytest.mark.parametrize(
    "changed_fields",
    [
        {"bucket": "sources"},
        {"bucket": "unknown"},
        {"storage_path": "../secret-text"},
        {"content_type": "text/html"},
        {"file_name": 'secret-text".pdf'},
        {"disposition": "other"},
        {"expires_at": "2026-12-23T12:15:00"},
        {"expires_at": 1798028100},
        {"expires_at": None},
        {"user_id": "secret-text"},
    ],
)
async def test_take_file_download_returns_none_when_stored_field_is_wrong(
    token_store: InMemoryDownloadTokenStore,
    clock: ManualClock,
    caplog: pytest.LogCaptureFixture,
    changed_fields: dict[str, object],
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange: somebody changed the value in Redis.
    download_token = await _create_token(token_store, clock)
    ((key, stored_value),) = token_store.values.items()
    changed_value = json.loads(stored_value) | changed_fields
    token_store.values[key] = json.dumps(changed_value).encode("utf-8")

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        file_download = await take_file_download(
            download_token, download_token_store=token_store, clock=clock
        )

    # Assert: an invalid token and one line without the content.
    assert file_download is None
    _assert_one_line_about_damaged_value(caplog, download_token)


@pytest.mark.parametrize(
    "stored_value", [b"", b"secret-text", b"\xff\xfe", b"[]", b"null", b"{}"]
)
async def test_take_file_download_returns_none_when_stored_value_is_damaged(
    token_store: InMemoryDownloadTokenStore,
    clock: ManualClock,
    caplog: pytest.LogCaptureFixture,
    stored_value: bytes,
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_token = await _create_token(token_store, clock)
    (key,) = token_store.values
    token_store.values[key] = stored_value

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        file_download = await take_file_download(
            download_token, download_token_store=token_store, clock=clock
        )

    # Assert
    assert file_download is None
    _assert_one_line_about_damaged_value(caplog, download_token)


def _assert_one_line_about_damaged_value(
    caplog: pytest.LogCaptureFixture, download_token: str
) -> None:
    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert record.getMessage() == "The stored value of a download token is damaged."
    all_values = " ".join(str(value) for value in vars(record).values())
    assert "secret-text" not in all_values
    assert STORAGE_PATH not in all_values
    assert download_token not in all_values


# --- The store is down --------------------------------------------------------


async def test_create_download_token_raises_503_when_store_is_unavailable(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    token_store.is_unavailable = True

    # Act
    with pytest.raises(DownloadTokenStoreUnavailableError) as error_information:
        await _create_token(token_store, clock)

    # Assert
    assert error_information.value.status == 503
    assert error_information.value.code == "service_unavailable"


async def test_take_file_download_raises_503_when_store_is_unavailable(
    token_store: InMemoryDownloadTokenStore, clock: ManualClock
) -> None:
    allure.dynamic.story(DOWNLOAD_STORY)

    # Arrange
    download_token = await _create_token(token_store, clock)
    token_store.is_unavailable = True

    # Act and assert: never "unknown token", because we do not know it.
    with pytest.raises(DownloadTokenStoreUnavailableError):
        await take_file_download(
            download_token, download_token_store=token_store, clock=clock
        )
