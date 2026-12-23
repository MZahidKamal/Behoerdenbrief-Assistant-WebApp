"""Create and use one-time download tokens that are valid for 15 minutes.

A browser cannot send our login token when it opens a file in a frame or saves
it. So a route with a login checks the ownership and creates a token for one
file, and the download endpoint accepts this token instead of a login
(API_DESIGN §1.8, SECURITY §7).

Redis never holds a token, only its SHA-256 hash as a part of the key. So
somebody who can read Redis cannot download a file. A token is 32 random bytes,
so nobody can guess it, and the hash needs no secret key.

`GETDEL` reads and deletes the value in one step. So a token works once, also
when two requests come at the same moment (MEMORY D-215).
"""

import hashlib
import logging
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Final, NoReturn, Protocol, cast, runtime_checkable

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
)
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.date_and_time import Clock
from app.core.download_path import DOWNLOAD_PATH_PREFIX
from app.core.exceptions import AppException, CommonErrorCode
from app.core.file_storage import PUBLIC_FILE_BUCKET
from app.integrations.storage.base import STORAGE_PATH_PATTERN, StorageBucket

logger = logging.getLogger(__name__)

# A fixed rule and not a setting, because the documents promise it
# (SECURITY §7, API_DESIGN §1.8).
DOWNLOAD_TOKEN_LIFETIME: Final = timedelta(minutes=15)

# Every key starts with this, so the tokens are easy to find in Redis.
DOWNLOAD_TOKEN_KEY_PREFIX: Final = "download_token"  # noqa: S105  (a key name)

# 32 random bytes are always 43 characters in URL-safe base64.
DOWNLOAD_TOKEN_RANDOM_BYTES: Final = 32
_DOWNLOAD_TOKEN_FORM: Final = re.compile("[A-Za-z0-9_-]{43}")

ZIP_CONTENT_TYPE: Final = "application/zip"

# The content types of API_DESIGN §4.7, each with the ending of its file name.
FILE_NAME_ENDINGS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "image/jpeg": "jpg",
        "image/png": "png",
        "application/pdf": "pdf",
        ZIP_CONTENT_TYPE: "zip",
    }
)

# The part before the ending. The name goes into a response header, so no
# quote, space, line break or ";" is allowed: it could change the header.
_FILE_NAME_STEM_PATTERN: Final = "[A-Za-z0-9_-]{1,100}"


class DownloadDisposition(StrEnum):
    """What the browser does with the file (the header `Content-Disposition`)."""

    # Show the file in the browser: PDF preview and page view.
    INLINE = "inline"
    # Save the file.
    ATTACHMENT = "attachment"


class DownloadNotAllowedError(Exception):
    """This file must not be offered as a download in this form.

    It is a mistake in our code and not a problem of the user, so it is no
    `AppException`. The message never repeats a value.
    """


class DownloadTokenStoreUnavailableError(AppException):
    """The token store cannot be reached, is too slow or refuses the command.

    No token is accepted then, because we cannot know if it was used
    (`503 service_unavailable`, API_DESIGN §4.7).
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"


@dataclass(frozen=True)
class FileDownload:
    """One stored file and how the browser gets it.

    The values are checked when the object is built, so an object with a
    wrong value cannot exist.

    Attributes:
        bucket: The bucket of the file. Never `sources`: its files are public
            documents that are not encrypted.
        storage_path: The path from `store_encrypted_file`.
        content_type: The type of the original file, one of
            `FILE_NAME_ENDINGS`.
        file_name: The name for the user, from API_DESIGN §1.8. It holds no
            personal data and has the ending of the content type.
        disposition: Show or save. A ZIP file is always saved.

    Raises:
        DownloadNotAllowedError: A value breaks one of these rules.
    """

    bucket: StorageBucket
    storage_path: str
    content_type: str
    file_name: str
    disposition: DownloadDisposition

    def __post_init__(self) -> None:
        if self.bucket == PUBLIC_FILE_BUCKET:
            raise DownloadNotAllowedError("This bucket has no downloads.")
        if STORAGE_PATH_PATTERN.fullmatch(self.storage_path) is None:
            raise DownloadNotAllowedError("The storage path has a wrong form.")

        # Any other type, for example HTML, could run scripts in the browser.
        ending = FILE_NAME_ENDINGS.get(self.content_type)
        if ending is None:
            raise DownloadNotAllowedError("This content type has no downloads.")

        # `fullmatch` checks the whole name, also a line break at the end.
        if re.fullmatch(rf"{_FILE_NAME_STEM_PATTERN}\.{ending}", self.file_name) is (
            None
        ):
            raise DownloadNotAllowedError("The file name has a wrong form.")
        if (
            self.content_type == ZIP_CONTENT_TYPE
            and self.disposition != DownloadDisposition.ATTACHMENT
        ):
            raise DownloadNotAllowedError("A ZIP file can only be saved.")


class DownloadTokenResponse(BaseModel):
    """The answer of every route that creates a download token (API_DESIGN §1.8).

    Attributes:
        download_url: The path of the download with the token. It is hidden
            when the object is printed, because the token works like a
            password for this file.
        expires_at: The moment when the token stops working.
    """

    download_url: str = Field(repr=False)
    expires_at: AwareDatetime


class _StoredDownload(BaseModel):
    # The value in Redis. Strict: no type is converted, and no field may be
    # missing or new. An error text of Pydantic does not repeat the value.
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    bucket: StorageBucket
    storage_path: str
    content_type: str
    file_name: str
    disposition: DownloadDisposition
    expires_at: AwareDatetime


@runtime_checkable
class DownloadTokenStore(Protocol):
    """Where the token values live. The real one is Redis; tests use a fake."""

    async def save_value(self, key: str, value: str, expiry_seconds: int) -> None:
        """Store one value that is deleted by itself after some time.

        Args:
            key: The key of the token.
            value: The text to store.
            expiry_seconds: How long the value lives.

        Raises:
            DownloadTokenStoreUnavailableError: The store cannot be reached.
        """
        ...

    async def take_value(self, key: str) -> bytes | None:
        """Return one value and delete it in the same step.

        Args:
            key: The key of the token.

        Returns:
            The value, or `None` when the key does not exist.

        Raises:
            DownloadTokenStoreUnavailableError: The store cannot be reached.
        """
        ...


class RedisDownloadTokenStore:
    """Token values in Redis (SECURITY §7).

    A new error is raised after the `except` block, so no Redis error is
    attached to it (RULES §7). The log line has no key and no value.

    Args:
        redis_client: The Redis client. The app creates one for all requests.
    """

    def __init__(self, redis_client: Redis) -> None:
        self._redis_client = redis_client

    async def save_value(self, key: str, value: str, expiry_seconds: int) -> None:
        """Store one value with its expiry, in one command.

        Args:
            key: The key of the token.
            value: The text to store.
            expiry_seconds: After this time Redis deletes the value.

        Raises:
            DownloadTokenStoreUnavailableError: Redis cannot be reached,
                answers too slowly or refuses the command.
        """
        try:
            await self._redis_client.set(key, value, ex=expiry_seconds)
            return
        except RedisError as error:
            error_type_name = type(error).__name__
        _raise_store_unavailable("save_value", error_type_name)

    async def take_value(self, key: str) -> bytes | None:
        """Return one value and delete it with one `GETDEL`.

        Args:
            key: The key of the token.

        Returns:
            The value, or `None` when the key does not exist.

        Raises:
            DownloadTokenStoreUnavailableError: Redis cannot be reached,
                answers too slowly or refuses the command.
        """
        try:
            # Our client does not decode answers, so a value is always bytes.
            return cast("bytes | None", await self._redis_client.getdel(key))
        except RedisError as error:
            error_type_name = type(error).__name__
        _raise_store_unavailable("take_value", error_type_name)


async def create_download_token(
    file_download: FileDownload,
    *,
    download_token_store: DownloadTokenStore,
    clock: Clock,
) -> DownloadTokenResponse:
    """Create a one-time token for one file.

    IMPORTANT: this function does not know the user and checks no rights. The
    caller must check first that the file belongs to the user (SECURITY §7,
    API_DESIGN §2.3). Whoever has the token gets the file.

    Args:
        file_download: The file and how the browser gets it.
        download_token_store: Keeps the value under the hash of the token.
        clock: Tells "now" for the end time.

    Returns:
        The path with the token, and the end time. The token exists only here;
        never log it.

    Raises:
        DownloadTokenStoreUnavailableError: The store cannot be reached
            (`503 service_unavailable`).
    """
    download_token = secrets.token_urlsafe(DOWNLOAD_TOKEN_RANDOM_BYTES)

    # Whole seconds, as in every answer (API_DESIGN §1.4). So the token ends
    # up to one second early and never later than Redis deletes it.
    expires_at = (clock.now() + DOWNLOAD_TOKEN_LIFETIME).replace(microsecond=0)

    stored_download = _StoredDownload(
        bucket=file_download.bucket,
        storage_path=file_download.storage_path,
        content_type=file_download.content_type,
        file_name=file_download.file_name,
        disposition=file_download.disposition,
        expires_at=expires_at,
    )
    await download_token_store.save_value(
        _build_download_token_key(download_token),
        stored_download.model_dump_json(),
        int(DOWNLOAD_TOKEN_LIFETIME.total_seconds()),
    )
    return DownloadTokenResponse(
        download_url=f"{DOWNLOAD_PATH_PREFIX}{download_token}", expires_at=expires_at
    )


async def take_file_download(
    download_token: str, *, download_token_store: DownloadTokenStore, clock: Clock
) -> FileDownload | None:
    """Use a token: find its file and delete the token.

    Args:
        download_token: The token from the request, with any content.
        download_token_store: Holds the value of the token.
        clock: Tells "now" for the check of the end time.

    Returns:
        The file, or `None` when the token is unknown, used, too old, damaged
        or no token at all. The caller gives the same answer in every case.

    Raises:
        DownloadTokenStoreUnavailableError: The store cannot be reached
            (`503 service_unavailable`).
    """
    # A text that can never be a token does not reach Redis.
    if _DOWNLOAD_TOKEN_FORM.fullmatch(download_token) is None:
        return None

    stored_value = await download_token_store.take_value(
        _build_download_token_key(download_token)
    )
    if stored_value is None:
        return None

    # The value is checked again, as if it came from outside: a changed value
    # must not open another kind of file or change a header.
    try:
        stored_download = _StoredDownload.model_validate_json(stored_value)
        file_download = FileDownload(
            bucket=stored_download.bucket,
            storage_path=stored_download.storage_path,
            content_type=stored_download.content_type,
            file_name=stored_download.file_name,
            disposition=stored_download.disposition,
        )
    except ValidationError, DownloadNotAllowedError:
        logger.warning("The stored value of a download token is damaged.")
        return None

    # Redis deletes old values too. Our own check uses the clock of the app
    # and holds also when a key has no expiry by mistake.
    if clock.now() >= stored_download.expires_at:
        return None
    return file_download


def _build_download_token_key(download_token: str) -> str:
    token_hash = hashlib.sha256(download_token.encode("ascii")).hexdigest()
    return f"{DOWNLOAD_TOKEN_KEY_PREFIX}:{token_hash}"


def _raise_store_unavailable(operation_name: str, error_type_name: str) -> NoReturn:
    logger.warning(
        "The download token store is unavailable.",
        extra={"operation_name": operation_name, "error_type": error_type_name},
    )
    raise DownloadTokenStoreUnavailableError()
