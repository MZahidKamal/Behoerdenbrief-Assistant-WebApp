"""Read the files of an upload form, only into memory (SECURITY §5.2).

FastAPI reads a form before the route starts, and it writes every file over
1 MB to a temporary file on the disk. Both are wrong for letters: nobody may
make the server read 30 MB before the access checks, and a letter must never
reach the disk without encryption.

So a route calls `read_uploaded_files` itself, after its checks. The size limit
of the whole request (`request_size_limit.py`) also limits the memory here.
"""

import asyncio
from collections.abc import AsyncGenerator
from typing import Final

from fastapi.exceptions import RequestValidationError
from python_multipart.multipart import parse_options_header
from starlette.datastructures import Headers
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect, Request

from app.core.exceptions import AppException, CommonErrorCode, FieldErrorCode
from app.core.uploaded_file_checks import TooManyPagesError

_FILE_FORM_MEDIA_TYPE: Final = b"multipart/form-data"


class MalformedFormError(AppException):
    """The form is broken, or its end never arrived."""

    code = CommonErrorCode.MALFORMED_REQUEST
    status = 400
    title = "Malformed request"

    def __init__(self) -> None:
        super().__init__("The form data is broken or not complete.")


class UploadTimeoutError(AppException):
    """The client sent its form too slowly, so the server stopped reading."""

    # Not 408: after a 408 on a reused connection, Chrome sends the whole upload
    # again by itself. It would take a second place and count twice for the
    # upload rate limit (MEMORY D-226).
    code = CommonErrorCode.REQUEST_TIMEOUT
    status = 400
    title = "Request timeout"


async def read_uploaded_files(
    request: Request,
    *,
    field_name: str,
    maximum_file_count: int,
    maximum_seconds: float,
) -> list[bytes]:
    """Read all files of one form field into memory.

    The form may have only this field. Reading stops at the first wrong part,
    so no client can fill the memory with parts that nobody needs. The file
    name and the content type of the client are never kept (SECURITY §7).

    Args:
        request: The request; nothing has read its body yet.
        field_name: The name of the only allowed field.
        maximum_file_count: The most files that the field may have.
        maximum_seconds: The time for the whole body, from the first read. It
            also ends a client that sends one byte from time to time.

    Returns:
        The bytes of each file, in the order of the form.

    Raises:
        RequestValidationError: There is no file, a text in place of a file,
            or an unknown field.
        TooManyPagesError: There are more files than allowed.
        MalformedFormError: The form is broken or cut off.
        UploadTimeoutError: The body did not arrive in time.
    """
    # Another kind of body has no files, so we do not read it.
    media_type, _ = parse_options_header(request.headers.get("content-type"))
    if media_type != _FILE_FORM_MEDIA_TYPE:
        raise _build_missing_file_error(field_name)

    parser = _MemoryFormParser(
        request.headers,
        request.stream(),
        allowed_field_name=field_name,
        maximum_file_count=maximum_file_count,
    )
    try:
        async with asyncio.timeout(maximum_seconds):
            await parser.parse()
    except TimeoutError as error:
        raise UploadTimeoutError from error
    except (MultiPartException, ClientDisconnect) as error:
        raise MalformedFormError from error

    # The library accepts a form without its last line. Then the last file is
    # missing, and the user would get a letter without its last page.
    if not parser.is_complete:
        raise MalformedFormError
    if not parser.file_contents:
        raise _build_missing_file_error(field_name)
    return parser.file_contents


class _MemoryFormParser(MultiPartParser):
    """Collect the files of a form in memory, never in a temporary file.

    The base class finds the parts of the form. These methods replace the ones
    that would create an `UploadFile`, which always has a temporary file.
    """

    def __init__(
        self,
        headers: Headers,
        stream: AsyncGenerator[bytes],
        *,
        allowed_field_name: str,
        maximum_file_count: int,
    ) -> None:
        super().__init__(headers, stream)
        self._allowed_field_name = allowed_field_name
        self._maximum_file_count = maximum_file_count
        self._current_content = bytearray()
        self._has_file_name = False
        self.file_contents: list[bytes] = []
        self.is_complete = False

    def on_headers_finished(self) -> None:
        _, options = parse_options_header(self._current_part.content_disposition)
        if b"name" not in options:
            raise MultiPartException("A part of the form has no name.")

        # A text or another field is wrong, whatever comes after it.
        field_name = options[b"name"].decode("utf-8", errors="replace")
        if field_name != self._allowed_field_name or b"filename" not in options:
            raise RequestValidationError(
                [
                    {
                        "type": FieldErrorCode.INVALID_FORMAT,
                        "loc": ("body", field_name),
                        "msg": "Only files in the documented field are allowed.",
                    }
                ]
            )
        if len(self.file_contents) == self._maximum_file_count:
            raise TooManyPagesError(file_position=self._maximum_file_count)

        # Only whether there is a name counts, never the name itself.
        self._has_file_name = options[b"filename"] != b""
        self._current_content = bytearray()

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        self._current_content += data[start:end]

    def on_part_end(self) -> None:
        # A browser sends an empty part without a name when the user chose no
        # file. That is no file.
        if self._has_file_name or self._current_content:
            self.file_contents.append(bytes(self._current_content))
        self._current_content = bytearray()

    def on_end(self) -> None:
        self.is_complete = True


def _build_missing_file_error(field_name: str) -> RequestValidationError:
    return RequestValidationError(
        [{"type": "missing", "loc": ("body", field_name), "msg": "Field required"}]
    )
