"""Database queries of the data exports (DATA_MODEL §3.9, MEMORY D-371).

The rows of `data_export_files` are the only place that knows where the files
are. So a row goes away only after its file, and only when no worker can still
store something for the export.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, delete, exists, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.constants import OPEN_DATA_EXPORT_STATUSES, DataExportStatus
from app.features.users.models import DataExport, DataExportFile


@dataclass(frozen=True, kw_only=True)
class ExportFile:
    """One ZIP file of an export, without its place in the storage."""

    data_export_id: UUID
    part_number: int
    size_bytes: int


async def add_queued_export(
    database_session: AsyncSession, user_id: UUID
) -> DataExport | None:
    """Insert an export that waits, when the user has no open one.

    When another request inserts at the same moment, this statement waits until
    that one has ended. So two requests never make two exports.

    Args:
        database_session: The session of the request.
        user_id: The account.

    Returns:
        The new export, or `None` when there is an open one.
    """
    return await database_session.scalar(
        postgresql_insert(DataExport)
        .values(user_id=user_id, export_status=DataExportStatus.QUEUED)
        .on_conflict_do_nothing(
            index_elements=[DataExport.user_id],
            # Fixed SQL, never parameters: after some calls on one connection
            # Postgres plans without their values. Then it cannot see that this
            # is the condition of the index, and every insert fails.
            index_where=text("export_status IN ('queued', 'processing')"),
        )
        .returning(DataExport)
    )


async def find_open_export(
    database_session: AsyncSession, user_id: UUID
) -> DataExport | None:
    """Load the export of a user that waits or that is being built.

    Args:
        database_session: The session of the request.
        user_id: The account.

    Returns:
        The export, or `None`. The database allows only one.
    """
    return await database_session.scalar(
        select(DataExport).where(
            DataExport.user_id == user_id,
            DataExport.export_status.in_(OPEN_DATA_EXPORT_STATUSES),
        )
    )


async def list_exports_of_user(
    database_session: AsyncSession, user_id: UUID, *, limit: int
) -> list[DataExport]:
    """Load the exports of a user, the newest first.

    Args:
        database_session: The session of the request.
        user_id: The account.
        limit: How many exports to load at most.

    Returns:
        The exports in every status.
    """
    data_exports = await database_session.scalars(
        select(DataExport)
        .where(DataExport.user_id == user_id)
        .order_by(DataExport.created_at.desc(), DataExport.id.desc())
        .limit(limit)
    )
    return list(data_exports)


async def find_export_of_user(
    database_session: AsyncSession, data_export_id: UUID, user_id: UUID
) -> DataExport | None:
    """Load one export of this user.

    Args:
        database_session: The session of the request.
        data_export_id: The export.
        user_id: The user who must own it.

    Returns:
        The export, or `None` when this user has none with this id.
    """
    return await database_session.scalar(
        select(DataExport).where(
            DataExport.id == data_export_id, DataExport.user_id == user_id
        )
    )


async def list_files(
    database_session: AsyncSession, data_export_ids: Collection[UUID]
) -> list[ExportFile]:
    """Read the numbers and sizes of the files of several exports.

    Args:
        database_session: The session of the request.
        data_export_ids: The exports.

    Returns:
        The files in the order of their numbers.
    """
    rows = await database_session.execute(
        select(
            DataExportFile.data_export_id,
            DataExportFile.part_number,
            DataExportFile.size_bytes,
        )
        .where(DataExportFile.data_export_id.in_(data_export_ids))
        .order_by(DataExportFile.part_number)
    )
    return [ExportFile(**row) for row in rows.mappings()]


async def list_storage_paths(
    database_session: AsyncSession, data_export_ids: Collection[UUID]
) -> list[str]:
    """Read where the files of exports are, in the order of their numbers.

    Args:
        database_session: The session of the caller.
        data_export_ids: The exports.

    Returns:
        The paths in the bucket `exports`.
    """
    storage_paths = await database_session.scalars(
        select(DataExportFile.storage_path)
        .where(DataExportFile.data_export_id.in_(data_export_ids))
        .order_by(DataExportFile.data_export_id, DataExportFile.part_number)
    )
    return list(storage_paths)


async def lock_exports_of_user(database_session: AsyncSession, user_id: UUID) -> None:
    """Lock all exports of a user, always in the same order.

    Two transactions can change the exports of one user: a finished work and a
    deletion. Both call this first, so they never wait for each other in a
    circle.

    Args:
        database_session: The session of the caller.
        user_id: The account.
    """
    await database_session.execute(
        select(DataExport.id)
        .where(DataExport.user_id == user_id)
        .order_by(DataExport.id)
        .with_for_update(key_share=True)
    )


async def end_exports_of_user(
    database_session: AsyncSession, user_id: UUID, *, now: datetime
) -> list[UUID]:
    """Expire every export of a user that is open or ready.

    Args:
        database_session: The session of the caller.
        user_id: The account.
        now: The moment from which nobody can download them.

    Returns:
        The exports that this call has ended.
    """
    return await _expire_exports(
        database_session,
        user_id,
        (*OPEN_DATA_EXPORT_STATUSES, DataExportStatus.READY),
        now,
    )


async def end_ready_exports_of_user(
    database_session: AsyncSession, user_id: UUID, *, now: datetime
) -> list[UUID]:
    """Expire the ready exports of a user, because a newer one is finished.

    Args:
        database_session: The session that also saves the new export.
        user_id: The account.
        now: The moment from which nobody can download them.

    Returns:
        The exports that this call has ended.
    """
    return await _expire_exports(
        database_session, user_id, (DataExportStatus.READY,), now
    )


async def _expire_exports(
    database_session: AsyncSession,
    user_id: UUID,
    statuses: Sequence[DataExportStatus],
    now: datetime,
) -> list[UUID]:
    data_export_ids = await database_session.scalars(
        update(DataExport)
        .where(DataExport.user_id == user_id, DataExport.export_status.in_(statuses))
        .values(
            export_status=DataExportStatus.EXPIRED,
            # Never later than before. An open export has no time yet, and
            # Postgres then takes only `now`.
            expires_at=func.least(DataExport.expires_at, now),
        )
        .returning(DataExport.id)
        .execution_options(synchronize_session=False)
    )
    return list(data_export_ids)


# The worker knows only the id of a row whose owner was checked when it was
# saved. Never call the functions below for a request.


async def find_export_owner(
    database_session: AsyncSession, data_export_id: UUID
) -> UUID | None:
    """Read whose data an export has, for the worker.

    Args:
        database_session: The session of the worker.
        data_export_id: The export.

    Returns:
        The account, or `None` when the export is gone.
    """
    return await database_session.scalar(
        select(DataExport.user_id).where(DataExport.id == data_export_id)
    )


async def keep_running_export(
    database_session: AsyncSession, data_export_id: UUID
) -> bool:
    """Lock an export and tell whether it is still being built.

    Nobody can end the export until the caller's transaction ends.

    Args:
        database_session: The session of the worker.
        data_export_id: The export.

    Returns:
        `False` when somebody has ended it, or when it is gone.
    """
    export_status = await database_session.scalar(
        select(DataExport.export_status)
        .where(DataExport.id == data_export_id)
        .with_for_update(key_share=True)
    )
    return export_status == DataExportStatus.PROCESSING


async def add_file(
    database_session: AsyncSession,
    data_export_id: UUID,
    *,
    part_number: int,
    storage_path: str,
    size_bytes: int,
) -> None:
    """Insert the row of a file that will be stored after the commit.

    Args:
        database_session: The session of the worker.
        data_export_id: The export.
        part_number: The number in the order in which the parts are built.
        storage_path: Where the file will be.
        size_bytes: The size of the ZIP file before the encryption.
    """
    database_session.add(
        DataExportFile(
            data_export_id=data_export_id,
            part_number=part_number,
            storage_path=storage_path,
            size_bytes=size_bytes,
        )
    )
    await database_session.flush()


async def delete_file_rows(
    database_session: AsyncSession, storage_paths: Collection[str]
) -> None:
    """Delete the rows of files that are gone from the storage.

    Args:
        database_session: The session of the worker.
        storage_paths: The files. A row that came later is not touched.
    """
    await database_session.execute(
        delete(DataExportFile)
        .where(DataExportFile.storage_path.in_(storage_paths))
        .execution_options(synchronize_session=False)
    )


async def set_export_ready(
    database_session: AsyncSession,
    data_export_id: UUID,
    *,
    part_count: int,
    expires_at: datetime,
) -> None:
    """Finish an export: turn its part numbers round and set it to ready.

    Args:
        database_session: The session of the worker, after
            `keep_running_export`.
        data_export_id: The export.
        part_count: The number of its parts.
        expires_at: Until when the user can download it.
    """
    # The part that was built last has the README, so it becomes part 1.
    await database_session.execute(
        update(DataExportFile)
        .where(DataExportFile.data_export_id == data_export_id)
        .values(part_number=part_count + 1 - DataExportFile.part_number)
        .execution_options(synchronize_session=False)
    )
    await database_session.execute(
        update(DataExport)
        .where(DataExport.id == data_export_id)
        .values(export_status=DataExportStatus.READY, expires_at=expires_at)
        .execution_options(synchronize_session=False)
    )


async def list_exports_to_clean(
    database_session: AsyncSession,
    *,
    now: datetime,
    file_rows_kept_for: timedelta,
) -> list[UUID]:
    """List the exports whose files must go away, the oldest first.

    Args:
        database_session: The session of the hourly job.
        now: The time that decides whether a ready export is over.
        file_rows_kept_for: How long an ended export was not changed, before its
            rows may go away. Before that, a worker could still store a file.

    Returns:
        Ready exports whose time is over, and ended exports that still have rows
        of files.
    """
    has_file_rows = exists().where(DataExportFile.data_export_id == DataExport.id)
    data_export_ids = await database_session.scalars(
        select(DataExport.id)
        .where(
            or_(
                and_(
                    DataExport.export_status == DataExportStatus.READY,
                    DataExport.expires_at <= now,
                ),
                and_(
                    DataExport.export_status.in_(
                        [DataExportStatus.EXPIRED, DataExportStatus.FAILED]
                    ),
                    # The trigger writes `updated_at` with the time of the
                    # database, so the age is counted with the same clock.
                    DataExport.updated_at < func.now() - file_rows_kept_for,
                    has_file_rows,
                ),
            )
        )
        .order_by(DataExport.created_at, DataExport.id)
    )
    return list(data_export_ids)


async def set_ready_export_expired(
    database_session: AsyncSession, data_export_id: UUID
) -> None:
    """Expire one ready export whose files are gone. Its end time stays.

    Args:
        database_session: The session of the hourly job.
        data_export_id: The export. In another status it is not changed.
    """
    await database_session.execute(
        update(DataExport)
        .where(
            DataExport.id == data_export_id,
            DataExport.export_status == DataExportStatus.READY,
        )
        .values(export_status=DataExportStatus.EXPIRED)
        .execution_options(synchronize_session=False)
    )
