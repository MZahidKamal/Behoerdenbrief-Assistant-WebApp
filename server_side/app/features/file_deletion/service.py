"""Delete stored files whose rows are gone (ARCHITECTURE §7.4, PRD H-04, H-05).

After a deletion, no row of a letter names its files any more. So the deletion
writes their places into its own table, in the same transaction. The job then
deletes the files, and it tries again until the storage has done it.

This feature imports no other feature, so each of them can use it.
"""

import logging
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import open_own_transaction, run_after_commit
from app.features.file_deletion import repository
from app.features.file_deletion.constants import (
    DELETE_PENDING_FILES_TASK_NAME,
    PENDING_FILES_LOCK_TIMEOUT,
    PENDING_FILES_PER_BATCH,
    PENDING_ROWS_KEPT_FOR,
    REPLACED_FILE_KEPT_FOR,
    SMALLEST_REST_TO_TAKE_BACK,
)
from app.features.file_deletion.repository import PendingFile
from app.integrations.storage.base import (
    StorageAdapter,
    StorageAdapterError,
    StorageBucket,
    StorageUnavailableError,
)

logger = logging.getLogger(__name__)


async def add_pending_files(
    database_session: AsyncSession,
    *,
    letter_paths: Sequence[str] = (),
    reply_paths: Sequence[str] = (),
) -> None:
    """Remember files that must be deleted. The caller commits.

    Args:
        database_session: The session that also deletes the rows of the files.
        letter_paths: Pages of letters, in the bucket `letters`.
        reply_paths: PDFs of reply documents, in the bucket `replies`.
    """
    for bucket, storage_paths in (
        (StorageBucket.LETTERS, letter_paths),
        (StorageBucket.REPLIES, reply_paths),
    ):
        if storage_paths:
            await repository.add_pending_files(database_session, bucket, storage_paths)


async def delete_file_later(
    database_session: AsyncSession, bucket: StorageBucket, storage_path: str
) -> None:
    """Remember a file that goes away in one hour. The caller commits.

    It has two uses (SECURITY §5.3). A replaced file stays for everybody who
    still holds its path. And a new file is on the list before it is stored, so
    it goes away by itself when the worker dies before a row names it.

    Args:
        database_session: The session of the caller.
        bucket: The bucket of the file.
        storage_path: The file.
    """
    await repository.add_file_to_delete_later(
        database_session, bucket, storage_path, delay=REPLACED_FILE_KEPT_FOR
    )


async def keep_new_file(
    database_session: AsyncSession, bucket: StorageBucket, storage_path: str
) -> bool:
    """Take a new file off the list, because a row names it now.

    Args:
        database_session: The session that also saves the path in its row.
        bucket: The bucket of the file.
        storage_path: The file from `delete_file_later`.

    Returns:
        `False` when the job may already delete the file. Then no row may name
        it.
    """
    return await repository.take_back_file(
        database_session, bucket, storage_path, smallest_rest=SMALLEST_REST_TO_TAKE_BACK
    )


async def drop_new_file(
    database_session: AsyncSession, bucket: StorageBucket, storage_path: str
) -> None:
    """Let the next run of the job delete a new file that nobody needs.

    Args:
        database_session: The session of the caller.
        bucket: The bucket of the file.
        storage_path: The file from `delete_file_later`. When a row already
            names it, it is not on the list any more, and nothing happens.
    """
    await repository.allow_deletion_now(database_session, bucket, storage_path)


def send_deletion_after_commit(
    database_session: AsyncSession, task_sender: BackgroundTaskSender
) -> None:
    """Start the job after the commit, so the files go away at once.

    When the queue is down, the hourly run of the job does the work.

    Args:
        database_session: The session of the deletion.
        task_sender: Puts the task into the queue.
    """
    run_after_commit(
        database_session,
        lambda: task_sender.send_task(DELETE_PENDING_FILES_TASK_NAME),
    )


async def delete_pending_files(
    session_factory: async_sessionmaker[AsyncSession], storage_adapter: StorageAdapter
) -> int:
    """Delete all files that wait, one batch after the other.

    A young row stays after the first deletion, because an upload that was
    already running can still store its file. The row goes away only after a
    deletion that started when it was old enough.

    No transaction is open while the storage works. When the worker dies
    between the file and the row, the next run deletes the file again; the
    storage treats a missing file as deleted.

    Args:
        session_factory: Gives the short sessions of the job.
        storage_adapter: Deletes the files.

    Returns:
        How many files the storage has deleted in this run.
    """
    deleted_count = 0
    last_id: UUID | None = None
    while True:
        async with open_own_transaction(
            session_factory, lock_timeout=PENDING_FILES_LOCK_TIMEOUT
        ) as database_session:
            batch = await repository.list_files_to_delete(
                database_session,
                kept_for=PENDING_ROWS_KEPT_FOR,
                after_id=last_id,
                limit=PENDING_FILES_PER_BATCH,
            )
        if not batch:
            return deleted_count
        last_id = batch[-1].id

        for bucket in StorageBucket:
            files = [file for file in batch if file.bucket_name == bucket]
            if not files:
                continue
            try:
                await storage_adapter.delete_files(
                    bucket, [file.storage_path for file in files]
                )
            except StorageAdapterError as error:
                # Only the type: a path holds the id of the user (RULES §8).
                logger.warning(
                    "Files could not be deleted and wait for the next run",
                    extra={
                        "error_type": type(error).__name__,
                        "file_count": len(files),
                    },
                )
                if isinstance(error, StorageUnavailableError):
                    return deleted_count
                # Refused files must not hold up the files after them.
                continue
            await _finish_deletions(session_factory, files)
            deleted_count += len(files)


async def _finish_deletions(
    session_factory: async_sessionmaker[AsyncSession], files: Sequence[PendingFile]
) -> None:
    async with open_own_transaction(
        session_factory, lock_timeout=PENDING_FILES_LOCK_TIMEOUT
    ) as database_session:
        await repository.finish_deletions(
            database_session,
            row_ids_to_mark=[file.id for file in files if not file.is_last_time],
            row_ids_to_delete=[file.id for file in files if file.is_last_time],
        )
