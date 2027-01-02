"""Start, show, download and end the data exports of a user (PRD H-06, H-04).

This module never imports the `letters` feature: the deletion of a letter calls
`end_all_exports_of_user`, so `letters` must be able to import it.
The work itself is in `data_export_build_service.py`.
"""

import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import open_own_transaction, run_after_commit
from app.core.date_and_time import Clock, get_berlin_calendar_day
from app.core.download_tokens import (
    ZIP_CONTENT_TYPE,
    DownloadDisposition,
    DownloadTokenResponse,
    DownloadTokenStore,
    FileDownload,
    create_download_token,
)
from app.core.rate_limit import RateLimiter
from app.core.rate_limit_groups import RateLimitGroups
from app.features.users import data_export_repository as repository
from app.features.users.constants import (
    DATA_EXPORT_FILE_ROWS_KEPT_FOR,
    EXPORT_USER_DATA_TASK_NAME,
    DataExportStatus,
)
from app.features.users.exceptions import (
    DataExportExpiredError,
    DataExportNotFoundError,
    DataExportNotReadyError,
)
from app.features.users.models import DataExport
from app.features.users.service import keep_account_open
from app.integrations.storage.base import (
    StorageAdapter,
    StorageAdapterError,
    StorageBucket,
)

logger = logging.getLogger(__name__)

# The list has no pages. At 3 exports per day, a ready one is always in it.
MAXIMUM_LISTED_EXPORTS: Final = 30

# Nobody holds the row of an ended export for long.
_LOCK_TIMEOUT: Final = timedelta(seconds=5)


@dataclass(frozen=True, kw_only=True)
class DataExportPart:
    """One ZIP file that the user can download."""

    part_number: int
    size_bytes: int


@dataclass(frozen=True, kw_only=True)
class DataExportDetails:
    """One export as its owner sees it (API_DESIGN §4.3)."""

    id: UUID
    export_status: str
    created_at: datetime
    expires_at: datetime | None
    parts: tuple[DataExportPart, ...]


async def start_data_export(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    rate_limiter: RateLimiter,
    rate_limit_groups: RateLimitGroups,
    task_sender: BackgroundTaskSender,
) -> DataExportDetails:
    """Start a new export, or give the open one back.

    Args:
        database_session: The session of the request.
        user_id: The account.
        rate_limiter: Counts only a really new export.
        rate_limit_groups: The export limit is in it.
        task_sender: Sends the task for the background work.

    Returns:
        The new export, or the one that waits or is being built already.

    Raises:
        RateLimitExceededError: Too many new exports today. Nothing is saved.
        RateLimitServiceUnavailableError: Redis is down. Nothing is saved.
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
    """
    await keep_account_open(database_session, user_id)
    while True:
        new_export = await repository.add_queued_export(database_session, user_id)
        if new_export is not None:
            break
        open_export = await repository.find_open_export(database_session, user_id)
        if open_export is not None:
            return _build_details(open_export, open_export.export_status, ())
        # The open export ended between the two statements. Try again.

    # After the insert, so a click on an open export costs nothing. A refusal
    # rolls the insert back.
    await rate_limiter.check_rate_limit(rate_limit_groups.export, str(user_id))
    # When the queue is down, the job for stuck work sends the task again.
    run_after_commit(
        database_session,
        partial(task_sender.send_task, EXPORT_USER_DATA_TASK_NAME, new_export.id),
    )
    return _build_details(new_export, new_export.export_status, ())


async def list_data_exports(
    database_session: AsyncSession, *, user_id: UUID, clock: Clock
) -> list[DataExportDetails]:
    """List the exports of a user, the newest first.

    Args:
        database_session: The session of the request.
        user_id: The account.
        clock: Decides whether an export is over, also when the job is late.

    Returns:
        The exports. Only a ready one has parts.
    """
    now = clock.now()
    data_exports = await repository.list_exports_of_user(
        database_session, user_id, limit=MAXIMUM_LISTED_EXPORTS
    )
    shown_statuses = {
        data_export.id: _get_shown_status(data_export, now)
        for data_export in data_exports
    }
    files = await repository.list_files(
        database_session,
        [
            data_export_id
            for data_export_id, shown_status in shown_statuses.items()
            if shown_status == DataExportStatus.READY
        ],
    )
    parts: defaultdict[UUID, list[DataExportPart]] = defaultdict(list)
    for file in files:
        parts[file.data_export_id].append(
            DataExportPart(part_number=file.part_number, size_bytes=file.size_bytes)
        )
    return [
        _build_details(
            data_export, shown_statuses[data_export.id], parts[data_export.id]
        )
        for data_export in data_exports
    ]


async def create_data_export_download_token(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    data_export_id: UUID,
    part_number: int,
    download_token_store: DownloadTokenStore,
    clock: Clock,
) -> DownloadTokenResponse:
    """Create a one-time token for one ZIP file of an export (API_DESIGN §1.8).

    Args:
        database_session: The session of the request.
        user_id: The user who asks.
        data_export_id: The export.
        part_number: The number of the ZIP file, from 1.
        download_token_store: Stores the token.
        clock: Decides whether the export is over, and gives the end time of
            the token.

    Returns:
        The path of the download and its end time.

    Raises:
        DataExportNotFoundError: This user has no such export, or the export
            has no part with this number.
        DataExportNotReadyError: The export is not finished, or it failed.
        DataExportExpiredError: The time of the export is over.
    """
    # The owner comes first: every other answer would show that the id exists.
    data_export = await repository.find_export_of_user(
        database_session, data_export_id, user_id
    )
    if data_export is None:
        raise DataExportNotFoundError
    shown_status = _get_shown_status(data_export, clock.now())
    if shown_status == DataExportStatus.EXPIRED:
        raise DataExportExpiredError
    if shown_status != DataExportStatus.READY:
        raise DataExportNotReadyError(shown_status)

    # A ready export has the numbers from 1 without a gap.
    storage_paths = await repository.list_storage_paths(
        database_session, [data_export_id]
    )
    if part_number > len(storage_paths):
        raise DataExportNotFoundError

    day = get_berlin_calendar_day(data_export.created_at).isoformat()
    file_download = FileDownload(
        bucket=StorageBucket.EXPORTS,
        storage_path=storage_paths[part_number - 1],
        content_type=ZIP_CONTENT_TYPE,
        file_name=(
            f"behoerdenbrief-data-{day}-part-{part_number}-of-{len(storage_paths)}.zip"
        ),
        disposition=DownloadDisposition.ATTACHMENT,
    )
    return await create_download_token(
        file_download, download_token_store=download_token_store, clock=clock
    )


async def end_all_exports_of_user(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    storage_adapter: StorageAdapter,
    clock: Clock,
) -> None:
    """End every export of a user and delete its files (PRD H-04).

    The deletion of a letter and of an account call it in their own
    transaction, after they have deleted the data. So no export with the
    deleted data can become ready afterwards: the work locks its letters before
    it ends, and it stops when its own row is not running any more.

    From the commit on, nobody gets a new download. The files are deleted right
    after the commit. The rows with their places stay, and the hourly job deletes
    the files once more: a worker could store its last file in this moment.

    Args:
        database_session: The session of the caller. Its commit counts.
        user_id: The account.
        storage_adapter: Deletes the files.
        clock: Gives the end time.
    """
    await repository.lock_exports_of_user(database_session, user_id)
    data_export_ids = await repository.end_exports_of_user(
        database_session, user_id, now=clock.now()
    )
    await delete_files_after_commit(database_session, data_export_ids, storage_adapter)


async def delete_files_after_commit(
    database_session: AsyncSession,
    data_export_ids: Sequence[UUID],
    storage_adapter: StorageAdapter,
) -> None:
    """Delete the files of ended exports as soon as the caller has committed.

    Args:
        database_session: The session that has ended the exports.
        data_export_ids: The exports.
        storage_adapter: Deletes the files.
    """
    storage_paths = await repository.list_storage_paths(
        database_session, data_export_ids
    )

    async def delete_committed_files() -> None:
        # When it does not work, the hourly job finds the rows of the files.
        await delete_files(storage_adapter, storage_paths)

    if storage_paths:
        run_after_commit(database_session, delete_committed_files)


async def delete_files(
    storage_adapter: StorageAdapter, storage_paths: Sequence[str]
) -> bool:
    """Delete files of exports from the storage. A missing file is no problem.

    Args:
        storage_adapter: Deletes the files.
        storage_paths: The files. Their rows must stay until this has worked.

    Returns:
        `False` when the storage did not do it. The hourly job tries again.
    """
    try:
        await storage_adapter.delete_files(StorageBucket.EXPORTS, storage_paths)
    except StorageAdapterError as error:
        # Only the type: a path holds the id of the user (SECURITY §15).
        logger.warning(
            "The files of a data export could not be deleted yet",
            extra={
                "error_type": type(error).__name__,
                "file_count": len(storage_paths),
            },
        )
        return False
    return True


async def delete_expired_data_exports(
    database_session: AsyncSession,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    storage_adapter: StorageAdapter,
    clock: Clock,
) -> int:
    """Delete the files of all exports that are over (PRD H-06, SECURITY §16.4).

    For each export the files go first, and then the status and the rows of the
    files change in one short transaction. So a crash in between only means that
    the next run does it again. The export itself stays, without its files.

    When the storage is down, the job stops, and the next run goes on.

    Args:
        database_session: The session of the task. It only reads.
        session_factory: Gives the short transaction of each export.
        storage_adapter: Deletes the files.
        clock: Decides which exports are over.

    Returns:
        The number of exports that are clean now.
    """
    data_export_ids = await repository.list_exports_to_clean(
        database_session,
        now=clock.now(),
        file_rows_kept_for=DATA_EXPORT_FILE_ROWS_KEPT_FOR,
    )
    cleaned_count = 0
    for data_export_id in data_export_ids:
        storage_paths = await repository.list_storage_paths(
            database_session, [data_export_id]
        )
        if not await delete_files(storage_adapter, storage_paths):
            break
        async with open_own_transaction(
            session_factory, lock_timeout=_LOCK_TIMEOUT
        ) as own_session:
            await repository.set_ready_export_expired(own_session, data_export_id)
            await repository.delete_file_rows(own_session, storage_paths)
        cleaned_count += 1
    return cleaned_count


def _get_shown_status(data_export: DataExport, now: datetime) -> str:
    # The database has a time for every ready export. From this moment the
    # export is over, also when the hourly job has not run yet.
    if (
        data_export.export_status == DataExportStatus.READY
        and data_export.expires_at is not None
        and data_export.expires_at <= now
    ):
        return DataExportStatus.EXPIRED
    return data_export.export_status


def _build_details(
    data_export: DataExport, shown_status: str, parts: Sequence[DataExportPart]
) -> DataExportDetails:
    return DataExportDetails(
        id=data_export.id,
        export_status=shown_status,
        created_at=data_export.created_at,
        expires_at=data_export.expires_at,
        parts=tuple(parts),
    )
