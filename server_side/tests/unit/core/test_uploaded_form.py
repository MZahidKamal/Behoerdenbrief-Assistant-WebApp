"""Unit tests for the form reader in `app/core/uploaded_form.py`."""

import asyncio
import tempfile
from collections.abc import Sequence

import allure
import pytest
from fastapi.exceptions import RequestValidationError
from starlette.requests import Request
from starlette.types import Message

from app.core.request_size_limit import RequestBodyTooLargeError
from app.core.uploaded_file_checks import TooManyPagesError
from app.core.uploaded_form import (
    MalformedFormError,
    UploadTimeoutError,
    read_uploaded_files,
)
from tests.support.disk_writes import DiskWriteRefusedError, refuse_disk_writes
from tests.support.form_requests import (
    FORM_CONTENT_TYPE,
    FORM_END,
    build_form,
    build_form_part,
    build_strangely_framed_forms,
)

pytestmark = [allure.feature("server")]

MEMORY_STORY = "SECURITY §5.2"
FORM_STORY = "API_DESIGN §4.5"

THREE_MEGABYTES = 3 * 1024 * 1024

# Bytes that look like the end of a part, but are not.
TRICKY_CONTENT = b"\r\n--grenz\r\n--\r\n\x00\xff" * 5


class _SentBody:
    """A request whose body arrives in pieces; it counts what was read."""

    def __init__(
        self,
        pieces: Sequence[bytes],
        content_type: str | None = FORM_CONTENT_TYPE,
        last_message: Message | None = None,
    ) -> None:
        self._pieces = list(pieces)
        self._last_message = last_message
        self.read_count = 0
        headers = [] if content_type is None else [(b"content-type", content_type)]
        self.request = Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/",
                "headers": [
                    (name, value.encode("latin-1") if isinstance(value, str) else value)
                    for name, value in headers
                ],
            },
            self._receive,
        )

    async def _receive(self) -> Message:
        if self.read_count < len(self._pieces):
            piece = self._pieces[self.read_count]
            self.read_count += 1
            return {"type": "http.request", "body": piece, "more_body": True}
        if self._last_message is not None:
            return self._last_message
        return {"type": "http.request", "body": b"", "more_body": False}


async def _read(sent_body: _SentBody, maximum_seconds: float = 60) -> list[bytes]:
    return await read_uploaded_files(
        sent_body.request,
        field_name="pages",
        maximum_file_count=10,
        maximum_seconds=maximum_seconds,
    )


def _cut(body: bytes, piece_length: int) -> list[bytes]:
    return [
        body[start : start + piece_length]
        for start in range(0, len(body), piece_length)
    ]


@pytest.mark.parametrize("piece_length", [1, 7, 64, 100_000])
async def test_read_uploaded_files_gives_the_files_in_their_order(
    piece_length: int,
) -> None:
    allure.dynamic.story(FORM_STORY)

    # Arrange: an empty file with a name is a file too.
    contents = [b"first", TRICKY_CONTENT, b"", b"x", b"\r\n"]
    body = build_form(*[build_form_part(content) for content in contents])

    # Act
    file_contents = await _read(_SentBody(_cut(body, piece_length)))

    # Assert
    assert file_contents == contents


def test_disk_write_guard_refuses_a_temporary_file() -> None:
    allure.dynamic.story(MEMORY_STORY)

    # Act: the class that the usual form reader uses, over its memory limit.
    with (
        refuse_disk_writes() as refused_paths,
        tempfile.SpooledTemporaryFile(max_size=10) as temporary_file,
        pytest.raises(DiskWriteRefusedError),
    ):
        temporary_file.write(b"more than ten bytes")

    # Assert: so the guard would notice a file of our own code.
    assert len(refused_paths) == 1


async def test_read_uploaded_files_never_writes_to_the_disk() -> None:
    allure.dynamic.story(MEMORY_STORY)

    # Arrange: over 1 MB, where the usual form reader starts a file.
    contents = [bytes([number]) * THREE_MEGABYTES for number in range(10)]
    body = build_form(*[build_form_part(content) for content in contents])

    # Act
    with refuse_disk_writes() as refused_paths:
        file_contents = await _read(_SentBody(_cut(body, 65_536)))

    # Assert: a plain bool, because a diff of 30 MB would be very slow.
    is_equal = file_contents == contents
    assert is_equal
    assert refused_paths == []


@pytest.mark.parametrize(
    ("wrong_part", "pointer_name"),
    [
        pytest.param(
            build_form_part(b"Text", file_name=None), "pages", id="text-not-file"
        ),
        pytest.param(
            build_form_part(b"x", field_name="title", file_name=None),
            "title",
            id="unknown-text",
        ),
        pytest.param(
            build_form_part(b"x", field_name="seite"), "seite", id="unknown-file"
        ),
        pytest.param(
            build_form_part(b"x", field_name="Pages"), "Pages", id="other-case"
        ),
    ],
)
async def test_read_uploaded_files_stops_at_the_first_wrong_part(
    wrong_part: bytes, pointer_name: str
) -> None:
    allure.dynamic.story(FORM_STORY)

    # Arrange: many bytes follow the wrong part.
    pieces = [build_form_part(b"good"), wrong_part, *[b"y" * 1000] * 50]
    sent_body = _SentBody(pieces)

    # Act
    with pytest.raises(RequestValidationError) as raised:
        await _read(sent_body)

    # Assert: the rest was never read.
    [field_error] = raised.value.errors()
    assert field_error.get("loc") == ("body", pointer_name)
    assert field_error.get("type") == "invalid_format"
    assert sent_body.read_count == 2


async def test_read_uploaded_files_accepts_ten_and_stops_at_eleven() -> None:
    allure.dynamic.story("SECURITY §8")

    # Arrange
    parts = [build_form_part(b"page") for _ in range(50)]

    # Act
    ten_files = await _read(_SentBody([build_form(*parts[:10])]))
    sent_body = _SentBody(parts)
    with pytest.raises(TooManyPagesError) as raised:
        await _read(sent_body)

    # Assert: the first file over the limit has the position 10.
    assert len(ten_files) == 10
    assert raised.value.file_position == 10
    assert sent_body.read_count == 11


GOOD_PART = build_form_part(b"good")


@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        pytest.param("multipart/form-data", build_form(GOOD_PART), id="no-boundary"),
        pytest.param(FORM_CONTENT_TYPE, b"kein Formular", id="no-form"),
        pytest.param(FORM_CONTENT_TYPE, b"", id="no-byte"),
        pytest.param(
            FORM_CONTENT_TYPE,
            b"--grenze\r\nContent-Disposition: form-data\r\n\r\nx\r\n" + FORM_END,
            id="part-without-a-name",
        ),
        pytest.param(
            FORM_CONTENT_TYPE,
            b"--grenze\r\nContent-Type: image/jpeg\r\n\r\nx\r\n" + FORM_END,
            id="part-without-a-disposition",
        ),
        pytest.param(FORM_CONTENT_TYPE, GOOD_PART[:-4], id="cut-off-in-a-file"),
        pytest.param(FORM_CONTENT_TYPE, GOOD_PART * 2, id="cut-off-after-a-file"),
        pytest.param(
            FORM_CONTENT_TYPE, GOOD_PART + b"--grenze", id="cut-off-in-the-end"
        ),
        *[
            pytest.param(FORM_CONTENT_TYPE, body, id=name)
            for name, body in build_strangely_framed_forms(
                build_form(GOOD_PART)
            ).items()
        ],
    ],
)
async def test_read_uploaded_files_refuses_a_broken_or_cut_off_form(
    content_type: str, body: bytes
) -> None:
    allure.dynamic.story("API_DESIGN §3.3")

    with pytest.raises(MalformedFormError):
        await _read(_SentBody([body], content_type))


async def test_read_uploaded_files_refuses_a_form_when_the_client_leaves() -> None:
    allure.dynamic.story("API_DESIGN §3.3")

    # Arrange: the connection ends in the middle.
    sent_body = _SentBody([GOOD_PART], last_message={"type": "http.disconnect"})

    # Act and assert: no unexpected error, so no line in the error log.
    with pytest.raises(MalformedFormError):
        await _read(sent_body)


@pytest.mark.parametrize(
    ("content_type", "body", "read_count"),
    [
        pytest.param(FORM_CONTENT_TYPE, FORM_END, 1, id="form-without-parts"),
        pytest.param(
            FORM_CONTENT_TYPE,
            build_form(build_form_part(b"", file_name="")),
            1,
            id="no-file-chosen-in-a-browser",
        ),
        # These are no forms with files, so nobody reads them.
        pytest.param(None, build_form(GOOD_PART), 0, id="no-content-type"),
        pytest.param("application/json", b"{}", 0, id="json"),
        pytest.param(
            "application/x-www-form-urlencoded", b"pages=x", 0, id="simple-form"
        ),
    ],
)
async def test_read_uploaded_files_needs_at_least_one_file(
    content_type: str | None, body: bytes, read_count: int
) -> None:
    allure.dynamic.story(FORM_STORY)

    # Arrange
    sent_body = _SentBody([body], content_type)

    # Act
    with pytest.raises(RequestValidationError) as raised:
        await _read(sent_body)

    # Assert
    [field_error] = raised.value.errors()
    assert field_error.get("loc") == ("body", "pages")
    assert field_error.get("type") == "missing"
    assert sent_body.read_count == read_count


async def test_read_uploaded_files_keeps_a_file_with_an_empty_name() -> None:
    allure.dynamic.story(FORM_STORY)

    # Arrange: the name is never used, so only the content counts.
    body = build_form(build_form_part(b"content", file_name=""))

    # Act and assert
    assert await _read(_SentBody([body])) == [b"content"]


@pytest.mark.parametrize("charset", ["undefined", "unicode_escape", "é", "x" * 5000])
async def test_read_uploaded_files_ignores_the_charset_of_the_client(
    charset: str,
) -> None:
    allure.dynamic.story(FORM_STORY)

    # Arrange
    content_type = f"{FORM_CONTENT_TYPE}; charset={charset}"
    sent_body = _SentBody([build_form(GOOD_PART)], content_type)

    # Act and assert
    assert await _read(sent_body) == [b"good"]


async def test_read_uploaded_files_passes_on_the_limit_of_the_request() -> None:
    allure.dynamic.story("API_DESIGN §1.8")

    # Arrange: the size limit of all requests stops the body while it arrives.
    async def _receive_too_much() -> Message:
        raise RequestBodyTooLargeError(max_upload_request_mb=30)

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [(b"content-type", FORM_CONTENT_TYPE.encode())],
        },
        _receive_too_much,
    )

    # Act and assert: still the 413, never a 400.
    with pytest.raises(RequestBodyTooLargeError):
        await read_uploaded_files(
            request, field_name="pages", maximum_file_count=10, maximum_seconds=60
        )


async def test_read_uploaded_files_stops_a_client_that_sends_too_slowly() -> None:
    allure.dynamic.story("API_DESIGN §1.9")

    # Arrange: a piece arrives all the time, so a limit for one piece would
    # never end this client. The whole body needs about one second.
    pieces = _cut(build_form(build_form_part(b"x" * 1000)), 10)

    async def _receive_slowly() -> Message:
        await asyncio.sleep(0.01)
        piece = pieces.pop(0) if pieces else b""
        return {"type": "http.request", "body": piece, "more_body": bool(pieces)}

    sent_body = _SentBody([])
    sent_body.request = Request(sent_body.request.scope, _receive_slowly)

    # Act
    with pytest.raises(UploadTimeoutError) as error_info:
        await _read(sent_body, maximum_seconds=0.1)

    # Assert: the limit came while the client was still sending.
    assert (error_info.value.status, error_info.value.code) == (400, "request_timeout")
    assert pieces != []
