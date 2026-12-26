"""The interface to the file storage, with its buckets, errors and path check.

A bucket is a named place for files. The names are the same in every
environment, so they are an enum and not settings (MEMORY D-212).

Services never call Supabase Storage directly. The real adapter
(`supabase.py`) and the fake for tests (`fake.py`) both have the methods of
`StorageAdapter` (ARCHITECTURE §8, RULES §4.1). An adapter stores the bytes
that it gets. Encryption happens before, in `app/core/file_storage.py`.

No error type of the provider leaves an adapter (RULES §7). Error messages
and log lines of an adapter never hold a path, a key or the content of a file.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Final, Protocol, runtime_checkable

from app.core.exceptions import TemporaryError

BYTES_PER_MEBIBYTE: Final = 1024 * 1024

# Two or three lowercase UUIDs, joined by "/" (SECURITY §7). `[0-9a-f]` also
# excludes "..", "%", and a user file name, so no path can leave its folder.
_UUID_PATTERN: Final = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
STORAGE_PATH_PATTERN: Final = re.compile(f"{_UUID_PATTERN}(?:/{_UUID_PATTERN}){{1,2}}")

# An encrypted file is only random-looking bytes, so its real type is hidden.
ENCRYPTED_FILE_CONTENT_TYPE: Final = "application/octet-stream"
PDF_CONTENT_TYPE: Final = "application/pdf"


class StorageBucket(StrEnum):
    """The four private buckets (SECURITY §7)."""

    # Pages of uploaded letters, encrypted.
    LETTERS = "letters"
    # PDFs of German replies, encrypted.
    REPLIES = "replies"
    # PDFs of public official documents, stored as they are.
    SOURCES = "sources"
    # ZIP files with all data of one user, encrypted.
    EXPORTS = "exports"


@dataclass(frozen=True)
class StorageBucketRules:
    """What the storage accepts in one bucket.

    Attributes:
        max_file_bytes: The largest stored file. An encrypted file is a few
            bytes larger than the original.
        content_type: The one content type that the bucket accepts.
    """

    max_file_bytes: int
    content_type: str


# The same values as in `supabase/config.toml`; a test compares them. A letter
# page has at most 10 MB (SECURITY §8), and encryption adds some bytes. The
# other buckets have the general limit of the storage.
STORAGE_BUCKET_RULES: Final[Mapping[StorageBucket, StorageBucketRules]] = (
    MappingProxyType(
        {
            StorageBucket.LETTERS: StorageBucketRules(
                max_file_bytes=11 * BYTES_PER_MEBIBYTE,
                content_type=ENCRYPTED_FILE_CONTENT_TYPE,
            ),
            StorageBucket.REPLIES: StorageBucketRules(
                max_file_bytes=50 * BYTES_PER_MEBIBYTE,
                content_type=ENCRYPTED_FILE_CONTENT_TYPE,
            ),
            StorageBucket.SOURCES: StorageBucketRules(
                max_file_bytes=50 * BYTES_PER_MEBIBYTE,
                content_type=PDF_CONTENT_TYPE,
            ),
            StorageBucket.EXPORTS: StorageBucketRules(
                max_file_bytes=50 * BYTES_PER_MEBIBYTE,
                content_type=ENCRYPTED_FILE_CONTENT_TYPE,
            ),
        }
    )
)


class StorageAdapterError(Exception):
    """The base of every error that a storage adapter raises."""


class StorageUnavailableError(StorageAdapterError, TemporaryError):
    """The storage cannot be reached, is too slow, fails or is too busy.

    It is the only temporary storage error, so only here a background task
    runs its work again (RULES §7).
    """


class StorageFileNotFoundError(StorageAdapterError):
    """No file exists under this path."""


class StorageFileAlreadyExistsError(StorageAdapterError):
    """A file exists under this path. An upload never overwrites it."""


class StorageFileTooLargeError(StorageAdapterError):
    """The file is larger than its bucket allows."""


class StorageRequestRefusedError(StorageAdapterError):
    """The storage refuses the request, for example because of a wrong key.

    The same request would be refused again, so it is not temporary.
    """


class StoragePathInvalidError(StorageAdapterError):
    """The path is not two or three lowercase UUIDs joined by "/"."""


@dataclass(frozen=True)
class StoredFile:
    """One entry of the list of a bucket.

    Attributes:
        storage_path: The path in the bucket, exactly as the storage names it.
            A file that somebody else stored can have any form of path.
        created_at: When the storage got the file, with a time zone.
    """

    storage_path: str = field(repr=False)
    created_at: datetime


def has_storage_path_form(storage_path: str) -> bool:
    """Tell whether our app could have stored a file under this path.

    Args:
        storage_path: The path of a file inside its bucket.

    Returns:
        True for two or three lowercase UUIDs joined by "/".
    """
    # `fullmatch` checks the whole text, also a line break at the end.
    return STORAGE_PATH_PATTERN.fullmatch(storage_path) is not None


def check_storage_path(storage_path: str) -> None:
    """Check the form of a path. Every adapter does this before a request.

    Args:
        storage_path: The path of a file inside its bucket.

    Raises:
        StoragePathInvalidError: The path has another form. The message does
            not repeat the path.
    """
    if not has_storage_path_form(storage_path):
        raise StoragePathInvalidError(
            "A storage path must be two or three lowercase UUIDs joined by '/'."
        )


@runtime_checkable
class StorageAdapter(Protocol):
    """What the backend needs from the file storage.

    Every method can raise `StorageUnavailableError`,
    `StorageRequestRefusedError` and `StoragePathInvalidError`.
    """

    async def upload_file(
        self, bucket: StorageBucket, storage_path: str, file_content: bytes
    ) -> None:
        """Store one new file. An existing file is never overwritten.

        When the storage answers too late, the file can be stored although
        this method raises `StorageUnavailableError`.

        Args:
            bucket: The bucket of the file.
            storage_path: The path of the file in the bucket.
            file_content: The bytes to store, already encrypted if needed.

        Raises:
            StorageFileAlreadyExistsError: A file exists under this path.
            StorageFileTooLargeError: The file is too large for the bucket.
        """
        ...

    async def download_file(self, bucket: StorageBucket, storage_path: str) -> bytes:
        """Read one whole file.

        Args:
            bucket: The bucket of the file.
            storage_path: The path of the file in the bucket.

        Returns:
            The stored bytes.

        Raises:
            StorageFileNotFoundError: No file exists under this path.
            StorageFileTooLargeError: The answer is larger than the bucket
                allows. Reading stops at the limit.
        """
        ...

    async def delete_files(
        self, bucket: StorageBucket, storage_paths: Sequence[str]
    ) -> None:
        """Delete files of one bucket. It is safe to repeat.

        A missing file counts as deleted. An empty list sends no request.

        Args:
            bucket: The bucket of the files.
            storage_paths: The paths of the files in the bucket.
        """
        ...

    async def list_source_files(self) -> list[StoredFile]:
        """List every file of the bucket `sources`.

        It takes no bucket on purpose. The job that deletes files without a
        row uses this list, and it must never see the letters of a user.

        Returns:
            All files, complete. When one part of the list cannot be read, the
            method raises an error and never returns the rest.
        """
        ...
