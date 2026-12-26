"""A fake storage that a test can watch and interrupt (MEMORY D-178)."""

from collections.abc import Awaitable, Callable, Sequence

from app.integrations.storage.base import (
    StorageBucket,
    StorageUnavailableError,
    StoredFile,
)
from app.integrations.storage.fake import FakeStorageAdapter

# A step of the test that runs in the middle of a request.
TestStep = Callable[[], Awaitable[None]]


class ObservedStorageAdapter(FakeStorageAdapter):
    """The fake storage with places where a test can do something.

    Attributes:
        after_upload: Runs when a file was just stored and the app has not gone
            on yet. An error of it reaches the app like an error of the upload.
        after_list: Runs when the files were just listed.
        before_delete: Runs before files are deleted.
        is_delete_failing: When `True`, only the delete fails. The file stays.
        upload_count: How many files were stored.
        deleted_paths: The paths of all deletes that worked, in their order.
    """

    def __init__(self) -> None:
        super().__init__()
        self.after_upload: TestStep | None = None
        self.after_list: TestStep | None = None
        self.before_delete: TestStep | None = None
        self.is_delete_failing = False
        self.upload_count = 0
        self.deleted_paths: list[str] = []

    async def list_source_files(self) -> list[StoredFile]:
        """List the files of the bucket `sources`, then run the step of the test.

        Returns:
            The files as they were before the step.
        """
        stored_files = await super().list_source_files()
        if self.after_list is not None:
            await self.after_list()
        return stored_files

    async def upload_file(
        self, bucket: StorageBucket, storage_path: str, file_content: bytes
    ) -> None:
        """Store one new file, then run the step of the test.

        Args:
            bucket: The bucket of the file.
            storage_path: The path of the file in the bucket.
            file_content: The bytes to store.
        """
        await super().upload_file(bucket, storage_path, file_content)
        self.upload_count += 1
        if self.after_upload is not None:
            await self.after_upload()

    async def delete_files(
        self, bucket: StorageBucket, storage_paths: Sequence[str]
    ) -> None:
        """Run the step of the test, then delete the files.

        Args:
            bucket: The bucket of the files.
            storage_paths: The paths of the files in the bucket.

        Raises:
            StorageUnavailableError: `is_delete_failing` is `True`.
        """
        if self.before_delete is not None:
            await self.before_delete()
        if self.is_delete_failing:
            raise StorageUnavailableError("The fake storage deletes nothing.")
        await super().delete_files(bucket, storage_paths)
        self.deleted_paths.extend(storage_paths)

    def list_source_paths(self) -> set[str]:
        """List the paths of all files in the bucket `sources`.

        Returns:
            The paths.
        """
        return {path for bucket, path in self.files if bucket == StorageBucket.SOURCES}
