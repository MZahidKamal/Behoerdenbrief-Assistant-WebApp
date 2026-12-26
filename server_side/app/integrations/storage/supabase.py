"""The real storage adapter: Supabase Storage over HTTP (ARCHITECTURE §8).

Every request sends the secret key, only in the `apikey` header (MEMORY
D-183), and opens its own `httpx.AsyncClient` without retry and without
redirects, so the key never goes to another address.

The Storage API sends most errors with the HTTP status 400. The real status
and an error code are in the JSON body, so the adapter reads both (MEMORY
D-212).

No httpx or Supabase error leaves this module (RULES §7). A new error is
raised after the `except` block and not `from` the httpx error, because an
httpx text can hold a header, so also the key. Log lines hold only the
operation, the bucket, the status, the error code or the error type, never a
path, a key or the content of a file (RULES §8).
"""

import asyncio
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from itertools import batched
from typing import Final

import httpx
from pydantic import SecretStr

from app.core.date_and_time import convert_to_utc
from app.integrations.storage.base import (
    STORAGE_BUCKET_RULES,
    StorageBucket,
    StorageFileAlreadyExistsError,
    StorageFileNotFoundError,
    StorageFileTooLargeError,
    StorageRequestRefusedError,
    StorageUnavailableError,
    StoredFile,
    check_storage_path,
)

logger = logging.getLogger(__name__)

# The paths of the Storage API below the Supabase URL.
OBJECT_PATH: Final = "/storage/v1/object"
AUTHENTICATED_OBJECT_PATH: Final = "/storage/v1/object/authenticated"

# The longest wait for one step, for example for the connection or for the
# next part of the answer, in seconds.
SUPABASE_STORAGE_STEP_TIMEOUT_SECONDS: Final = 10.0
# The longest time for a whole request. Without it, a storage that sends one
# byte every few seconds could hold a request open for hours.
SUPABASE_STORAGE_REQUEST_TIMEOUT_SECONDS: Final = 60.0

# The Storage API deletes at most 1000 files per request.
MAX_FILES_PER_DELETE_REQUEST: Final = 1000

# The second list endpoint gives the full paths of all folders at once. The
# first one shows only one folder and cuts it silently after 100 files.
LIST_OBJECTS_PATH: Final = "/storage/v1/object/list-v2"
# A larger number is cut to 1000 without an error (measured on 2026-12-26).
MAX_FILES_PER_LIST_REQUEST: Final = 1000
# 100,000 files are far more than we have, so a longer list is an error.
MAX_LIST_REQUESTS: Final = 100

# The error codes of the Storage API that the adapter reads.
FILE_NOT_FOUND_ERROR_CODE: Final = "NoSuchKey"
FILE_TOO_LARGE_ERROR_CODE: Final = "EntityTooLarge"
FILE_ALREADY_EXISTS_ERROR_CODES: Final = frozenset(
    {"KeyAlreadyExists", "ResourceAlreadyExists"}
)

# A code is one word. Any other text is not logged, because it could repeat a
# part of the request.
ERROR_CODE_PATTERN: Final = re.compile("[A-Za-z]{1,50}")


@dataclass(frozen=True)
class StorageAnswer:
    """The answer of the Storage API to one request.

    Attributes:
        status_code: The real status. After an error it comes from the body
            when the body names one.
        error_code: The error code, or `None` without a readable one.
        content: The body.
    """

    status_code: int
    error_code: str | None
    content: bytes


def _read_answer(http_status: int, content: bytes) -> StorageAnswer:
    # A successful answer can be a file, so its body is not read as JSON.
    if httpx.codes.is_success(http_status):
        return StorageAnswer(http_status, None, content)

    # Errors have the form {"statusCode": "404", "code": "NoSuchKey", ...}. A
    # gateway in front of the storage can send any other text.
    try:
        body = json.loads(content)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return StorageAnswer(http_status, None, content)
    error_code = body.get("code")
    if not isinstance(error_code, str) or not ERROR_CODE_PATTERN.fullmatch(error_code):
        error_code = None

    # A failed storage stays a failed storage, whatever the body says. Only a
    # 4xx can hide another status, for example 503 for a lock timeout.
    reported_status = str(body.get("statusCode"))
    if httpx.codes.is_client_error(http_status) and re.fullmatch(
        "[45][0-9]{2}", reported_status
    ):
        return StorageAnswer(int(reported_status), error_code, content)
    return StorageAnswer(http_status, error_code, content)


async def _read_limited_content(response: httpx.Response, max_bytes: int) -> bytes:
    # The size is counted while reading, so a wrong or missing
    # `Content-Length` cannot fill the memory.
    content = bytearray()
    async for part in response.aiter_bytes():
        content += part
        if len(content) > max_bytes:
            raise StorageFileTooLargeError("The answer of the storage is too large.")
    return bytes(content)


def _raise_for_error_answer(
    answer: StorageAnswer, operation_name: str, bucket: StorageBucket
) -> None:
    if httpx.codes.is_success(answer.status_code):
        return

    # Never the message of the answer: it can repeat the path.
    logger.warning(
        "Supabase Storage gave an error answer",
        extra={
            "operation_name": operation_name,
            "bucket_name": bucket.value,
            "status_code": answer.status_code,
            "storage_error_code": answer.error_code,
        },
    )
    is_temporary = (
        answer.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR
        or answer.status_code == HTTPStatus.TOO_MANY_REQUESTS
    )
    if is_temporary:
        raise StorageUnavailableError("Supabase Storage is not available for now.")
    raise StorageRequestRefusedError("Supabase Storage refused the request.")


def _read_list_page(answer: StorageAnswer) -> tuple[list[StoredFile], str | None]:
    # The files of one page and the cursor of the next page, or `None` after
    # the last page. Nothing is skipped: whoever deletes files by this list
    # must be able to trust it, so any other form of the answer is an error.
    page: tuple[list[StoredFile], str | None] | None = None
    try:
        body = json.loads(answer.content)
        files = [_read_stored_file(entry) for entry in body["objects"]]
        has_next, next_cursor = body["hasNext"], body.get("nextCursor")
        # Folders would hide the files inside them. We ask for none.
        if not body["folders"]:
            if has_next is False:
                page = files, None
            elif has_next is True and isinstance(next_cursor, str) and next_cursor:
                page = files, next_cursor
    except ValueError, KeyError, TypeError, AttributeError:
        # The error can hold a part of the answer, so it is not attached.
        page = None
    if page is None:
        raise StorageUnavailableError(
            "Supabase Storage sent an unexpected answer to a list request."
        )
    return page


def _read_stored_file(entry: dict[str, object]) -> StoredFile:
    storage_path, created_at = entry["name"], entry["created_at"]
    if not isinstance(storage_path, str) or not isinstance(created_at, str):
        raise TypeError("An entry of the list has another form.")
    # A time without a time zone raises a ValueError.
    return StoredFile(storage_path, convert_to_utc(datetime.fromisoformat(created_at)))


class SupabaseStorageAdapter:
    """The storage adapter for Supabase Storage (ARCHITECTURE §8).

    It has every method of `StorageAdapter`.

    Args:
        supabase_url: The Supabase address, for example `http://127.0.0.1:54321`.
        secret_key: The secret key. Only the backend has it (SECURITY §7).
        http_transport: Only for tests: a fake transport, so no network is
            used. `None` uses the real network.
    """

    def __init__(
        self,
        supabase_url: str,
        secret_key: SecretStr,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # The settings keep the URL with a final "/"; the paths add their own.
        self._supabase_url = supabase_url.rstrip("/")
        self._secret_key = secret_key
        self._http_transport = http_transport

    async def upload_file(
        self, bucket: StorageBucket, storage_path: str, file_content: bytes
    ) -> None:
        """Store one new file. An existing file is never overwritten.

        Args:
            bucket: The bucket of the file.
            storage_path: The path of the file in the bucket.
            file_content: The bytes to store, already encrypted if needed.

        Raises:
            StoragePathInvalidError: The path has a wrong form.
            StorageFileAlreadyExistsError: A file exists under this path.
            StorageFileTooLargeError: The file is too large for the bucket.
            StorageRequestRefusedError: Supabase refuses the request.
            StorageUnavailableError: Supabase cannot be reached or fails.
        """
        check_storage_path(storage_path)
        answer = await self._send_request(
            "POST",
            f"{OBJECT_PATH}/{bucket}/{storage_path}",
            "upload_file",
            bucket,
            headers={
                "Content-Type": STORAGE_BUCKET_RULES[bucket].content_type,
                # "true" would overwrite an existing file.
                "x-upsert": "false",
            },
            content=file_content,
        )
        if answer.error_code in FILE_ALREADY_EXISTS_ERROR_CODES:
            raise StorageFileAlreadyExistsError("A file exists under this path.")
        if answer.error_code == FILE_TOO_LARGE_ERROR_CODE:
            raise StorageFileTooLargeError("The file is too large for its bucket.")
        _raise_for_error_answer(answer, "upload_file", bucket)

    async def download_file(self, bucket: StorageBucket, storage_path: str) -> bytes:
        """Read one whole file.

        Args:
            bucket: The bucket of the file.
            storage_path: The path of the file in the bucket.

        Returns:
            The stored bytes.

        Raises:
            StoragePathInvalidError: The path has a wrong form.
            StorageFileNotFoundError: No file exists under this path.
            StorageFileTooLargeError: The answer is larger than the bucket
                allows. Reading stops at the limit.
            StorageRequestRefusedError: Supabase refuses the request. A
                missing bucket counts as this too, because then the setup is
                wrong and not only one file is gone.
            StorageUnavailableError: Supabase cannot be reached or fails.
        """
        check_storage_path(storage_path)
        answer = await self._send_request(
            "GET",
            f"{AUTHENTICATED_OBJECT_PATH}/{bucket}/{storage_path}",
            "download_file",
            bucket,
        )
        if answer.error_code == FILE_NOT_FOUND_ERROR_CODE:
            raise StorageFileNotFoundError("No file exists under this path.")
        _raise_for_error_answer(answer, "download_file", bucket)
        return answer.content

    async def delete_files(
        self, bucket: StorageBucket, storage_paths: Sequence[str]
    ) -> None:
        """Delete files of one bucket. A missing file counts as deleted.

        More than 1000 files need several requests. When a later request
        fails, the first files are already deleted; the caller repeats the
        whole call.

        Args:
            bucket: The bucket of the files.
            storage_paths: The paths of the files in the bucket.

        Raises:
            StoragePathInvalidError: A path has a wrong form. Nothing is
                deleted then.
            StorageRequestRefusedError: Supabase refuses the request.
            StorageUnavailableError: Supabase cannot be reached or fails.
        """
        # Check every path before the first request.
        for storage_path in storage_paths:
            check_storage_path(storage_path)

        # An empty list has no batch, so it sends no request.
        for path_batch in batched(
            storage_paths, MAX_FILES_PER_DELETE_REQUEST, strict=False
        ):
            answer = await self._send_request(
                "DELETE",
                f"{OBJECT_PATH}/{bucket}",
                "delete_files",
                bucket,
                headers={"Content-Type": "application/json"},
                content=json.dumps({"prefixes": path_batch}).encode("utf-8"),
            )
            _raise_for_error_answer(answer, "delete_files", bucket)
            self._check_deleted_files(answer, len(path_batch), bucket)

    async def list_source_files(self) -> list[StoredFile]:
        """List every file of the bucket `sources`, page by page.

        The Storage API gives at most 1000 files per answer. It also cuts a
        larger limit without a sign, so only `hasNext` tells the end.

        Returns:
            All files, complete. A missing bucket looks like an empty one.

        Raises:
            StorageRequestRefusedError: Supabase refuses the request.
            StorageUnavailableError: Supabase cannot be reached or fails, or
                an answer is not complete or has another form.
        """
        bucket = StorageBucket.SOURCES
        stored_files: list[StoredFile] = []
        cursor: str | None = None
        for _ in range(MAX_LIST_REQUESTS):
            options: dict[str, object] = {"limit": MAX_FILES_PER_LIST_REQUEST}
            if cursor is not None:
                options["cursor"] = cursor
            answer = await self._send_request(
                "POST",
                f"{LIST_OBJECTS_PATH}/{bucket}",
                "list_source_files",
                bucket,
                headers={"Content-Type": "application/json"},
                content=json.dumps(options).encode("utf-8"),
            )
            _raise_for_error_answer(answer, "list_source_files", bucket)
            page_files, cursor = _read_list_page(answer)
            stored_files.extend(page_files)
            if cursor is None:
                return stored_files
        raise StorageUnavailableError("The list of Supabase Storage has no end.")

    def _check_deleted_files(
        self, answer: StorageAnswer, requested_file_count: int, bucket: StorageBucket
    ) -> None:
        # The answer is a list with only the files that were really there. It
        # is no error when some are missing, so only the counts are logged.
        try:
            deleted_files = json.loads(answer.content)
        except ValueError:
            deleted_files = None
        if not isinstance(deleted_files, list):
            raise StorageUnavailableError(
                "Supabase Storage sent an unexpected answer to a delete request."
            )
        if len(deleted_files) < requested_file_count:
            logger.info(
                "Some files were already missing before the delete",
                extra={
                    "bucket_name": bucket.value,
                    "requested_file_count": requested_file_count,
                    "deleted_file_count": len(deleted_files),
                },
            )

    async def _send_request(
        self,
        method: str,
        path: str,
        operation_name: str,
        bucket: StorageBucket,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
    ) -> StorageAnswer:
        max_answer_bytes = STORAGE_BUCKET_RULES[bucket].max_file_bytes
        request_headers = {
            "apikey": self._secret_key.get_secret_value(),
            # No compression, so the counted bytes are the stored bytes.
            "Accept-Encoding": "identity",
            **(headers or {}),
        }
        try:
            async with (
                asyncio.timeout(SUPABASE_STORAGE_REQUEST_TIMEOUT_SECONDS),
                httpx.AsyncClient(
                    base_url=self._supabase_url,
                    transport=self._http_transport,
                    timeout=SUPABASE_STORAGE_STEP_TIMEOUT_SECONDS,
                    follow_redirects=False,
                ) as http_client,
                http_client.stream(
                    method, path, headers=request_headers, content=content
                ) as response,
            ):
                answer_content = await _read_limited_content(response, max_answer_bytes)
                return _read_answer(response.status_code, answer_content)
        except (httpx.HTTPError, TimeoutError) as error:
            error_type_name = type(error).__name__

        # Outside the `except` block, so the httpx error is not attached to
        # the new one (see the module docstring).
        logger.warning(
            "Supabase Storage could not be reached",
            extra={
                "operation_name": operation_name,
                "bucket_name": bucket.value,
                "error_type": error_type_name,
            },
        )
        raise StorageUnavailableError("Supabase Storage could not be reached.")
