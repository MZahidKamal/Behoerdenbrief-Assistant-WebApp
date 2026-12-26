"""Keeps the knowledge sources fresh and their storage clean (RAG §10).

The hourly job reads web pages again, the daily job deletes files that no
source names, and a developer command indexes everything again.
"""

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository
from app.features.knowledge.constants import (
    MAX_RECRAWLS_PER_RUN,
    MAX_UNUSED_FILE_SHARE,
    MAX_UNUSED_FILES,
    MIN_FILES_FOR_SHARE_CHECK,
    MIN_UNUSED_FILE_AGE,
)
from app.integrations.storage.base import (
    StorageAdapter,
    StorageBucket,
    has_storage_path_form,
)

logger = logging.getLogger(__name__)


async def restart_due_web_pages(
    database_session: AsyncSession, *, now: datetime
) -> list[UUID]:
    """Put a few due web pages back to `pending`, the oldest first.

    The caller commits and then sends the task of each page. When this fails,
    the job for stuck work sends it later (ARCHITECTURE §7.9).

    Args:
        database_session: The session of the job.
        now: The current time.

    Returns:
        The ids of the pages.
    """
    return await repository.restart_due_web_pages(
        database_session, now=now, limit=MAX_RECRAWLS_PER_RUN
    )


async def restart_all_sources(
    database_session: AsyncSession,
) -> repository.RestartCounts:
    """Put all sources back to `pending`, so all of them are embedded again.

    The job for stuck work sends the tasks. Sources that the worker reads now
    are left out. A second run is safe.

    Args:
        database_session: The session of the command. The caller commits.

    Returns:
        The number of sources in each group.
    """
    return await repository.restart_all_sources(database_session)


async def delete_unused_source_files(
    database_session: AsyncSession, *, storage_adapter: StorageAdapter, now: datetime
) -> None:
    """Delete the stored PDFs that no source names (SECURITY §7).

    Such a file stays after a failed delete, after a failed commit, or after
    an upload that the storage saved too late.

    Args:
        database_session: The session of the job.
        storage_adapter: Lists and deletes the files.
        now: The current time.

    Raises:
        StorageUnavailableError: The storage is down. The next run tries again.
        StorageRequestRefusedError: The storage refuses the request.
    """
    # The files come first and the rows second. In the other order, a source
    # that is saved in between would look like a file without a row.
    stored_files = await storage_adapter.list_source_files()
    named_paths = await repository.list_storage_paths(database_session)
    unused_files = [
        stored_file
        for stored_file in stored_files
        if stored_file.storage_path not in named_paths
    ]
    file_counts = {
        "file_count": len(stored_files),
        "unused_file_count": len(unused_files),
        "named_file_count": len(named_paths),
    }

    if _looks_like_a_wrong_setup(len(stored_files), len(unused_files)):
        logger.error(
            "Too many files without a knowledge source, so none was deleted",
            extra=file_counts,
        )
        return

    # A file with another form of path does not come from our app, so nobody
    # deletes it here.
    old_paths = [
        unused_file.storage_path
        for unused_file in unused_files
        if now - unused_file.created_at > MIN_UNUSED_FILE_AGE
        and has_storage_path_form(unused_file.storage_path)
    ]
    # Ask the database once more, directly before the delete.
    paths_named_now = await repository.list_storage_paths(
        database_session, among=old_paths
    )
    paths_to_delete = [path for path in old_paths if path not in paths_named_now]
    await storage_adapter.delete_files(StorageBucket.SOURCES, paths_to_delete)
    logger.info(
        "Files without a knowledge source were deleted",
        extra={**file_counts, "deleted_file_count": len(paths_to_delete)},
    )


def _looks_like_a_wrong_setup(file_count: int, unused_file_count: int) -> bool:
    if unused_file_count > MAX_UNUSED_FILES:
        return True
    return (
        file_count >= MIN_FILES_FOR_SHARE_CHECK
        and unused_file_count > MAX_UNUSED_FILE_SHARE * file_count
    )
