"""A fake file storage in memory, for tests (ARCHITECTURE §8).

It calls no real service. It behaves like the real adapter, also for errors:
the same tests run against both. A test can read the stored bytes in `files`,
and it can make the fake act like a storage that is down (`is_unavailable`)
or that refuses every request (`is_refusing_requests`).
"""

from collections.abc import Sequence
from datetime import UTC, datetime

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


class FakeStorageAdapter:
    """The fake storage adapter. It has every method of the interface.

    Attributes:
        files: The stored bytes of every file by bucket and path. A test can
            also change them, for example to damage a file.
        is_unavailable: When `True`, every request raises
            `StorageUnavailableError`.
        is_refusing_requests: When `True`, every request raises
            `StorageRequestRefusedError`, as with a wrong key.
        creation_times: When a file of the bucket `sources` was stored, by its
            path. Only a test fills it, for example to make a file old.
    """

    def __init__(self) -> None:
        self.files: dict[tuple[StorageBucket, str], bytes] = {}
        self.creation_times: dict[str, datetime] = {}
        self.is_unavailable = False
        self.is_refusing_requests = False

    async def upload_file(
        self, bucket: StorageBucket, storage_path: str, file_content: bytes
    ) -> None:
        """Store one new file in memory.

        Args:
            bucket: The bucket of the file.
            storage_path: The path of the file in the bucket.
            file_content: The bytes to store.

        Raises:
            StoragePathInvalidError: The path has a wrong form.
            StorageUnavailableError: `is_unavailable` is `True`.
            StorageRequestRefusedError: `is_refusing_requests` is `True`.
            StorageFileTooLargeError: The file is too large for the bucket.
            StorageFileAlreadyExistsError: A file exists under this path.
        """
        check_storage_path(storage_path)
        self._raise_when_not_working()
        if len(file_content) > STORAGE_BUCKET_RULES[bucket].max_file_bytes:
            raise StorageFileTooLargeError("The file is too large for its bucket.")
        if (bucket, storage_path) in self.files:
            raise StorageFileAlreadyExistsError("A file exists under this path.")
        self.files[bucket, storage_path] = file_content

    async def download_file(self, bucket: StorageBucket, storage_path: str) -> bytes:
        """Read one file from memory.

        Args:
            bucket: The bucket of the file.
            storage_path: The path of the file in the bucket.

        Returns:
            The stored bytes.

        Raises:
            StoragePathInvalidError: The path has a wrong form.
            StorageUnavailableError: `is_unavailable` is `True`.
            StorageRequestRefusedError: `is_refusing_requests` is `True`.
            StorageFileNotFoundError: No file exists under this path.
            StorageFileTooLargeError: A test stored a file that is too large.
        """
        check_storage_path(storage_path)
        self._raise_when_not_working()
        file_content = self.files.get((bucket, storage_path))
        if file_content is None:
            raise StorageFileNotFoundError("No file exists under this path.")
        if len(file_content) > STORAGE_BUCKET_RULES[bucket].max_file_bytes:
            raise StorageFileTooLargeError("The file is too large for its bucket.")
        return file_content

    async def delete_files(
        self, bucket: StorageBucket, storage_paths: Sequence[str]
    ) -> None:
        """Delete files from memory. A missing file counts as deleted.

        Args:
            bucket: The bucket of the files.
            storage_paths: The paths of the files in the bucket.

        Raises:
            StoragePathInvalidError: A path has a wrong form. Nothing is
                deleted then.
            StorageUnavailableError: `is_unavailable` is `True`.
            StorageRequestRefusedError: `is_refusing_requests` is `True`.
        """
        for storage_path in storage_paths:
            check_storage_path(storage_path)

        # The real adapter sends no request for an empty list, so it cannot
        # fail either.
        if not storage_paths:
            return
        self._raise_when_not_working()
        for storage_path in storage_paths:
            self.files.pop((bucket, storage_path), None)

    async def list_source_files(self) -> list[StoredFile]:
        """List every file of the bucket `sources`, sorted by path.

        Returns:
            All files. A file without a time in `creation_times` is new.

        Raises:
            StorageUnavailableError: `is_unavailable` is `True`.
            StorageRequestRefusedError: `is_refusing_requests` is `True`.
        """
        self._raise_when_not_working()
        now = datetime.now(UTC)
        return [
            StoredFile(
                storage_path=storage_path,
                created_at=self.creation_times.get(storage_path, now),
            )
            for bucket, storage_path in sorted(self.files)
            if bucket == StorageBucket.SOURCES
        ]

    def _raise_when_not_working(self) -> None:
        # Every request starts here, so the two switches stop all of them.
        if self.is_unavailable:
            raise StorageUnavailableError("The fake storage is unavailable.")
        if self.is_refusing_requests:
            raise StorageRequestRefusedError("The fake storage refuses the request.")
