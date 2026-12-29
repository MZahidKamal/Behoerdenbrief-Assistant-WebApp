"""Database queries of the files that must be deleted (DATA_MODEL §3.13)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import ARRAY, Text, cast, delete, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.file_deletion.models import PendingFileDeletion
from app.integrations.storage.base import StorageBucket


@dataclass(frozen=True, kw_only=True)
class PendingFile:
    """One file that the job must delete now.

    Attributes:
        id: The row.
        bucket_name: The bucket of the file.
        storage_path: The path of the file. It holds the id of the user.
        is_last_time: Whether the row may go away after this deletion.
    """

    id: UUID
    bucket_name: str
    storage_path: str
    is_last_time: bool


async def add_pending_files(
    database_session: AsyncSession,
    bucket: StorageBucket,
    storage_paths: Sequence[str],
) -> None:
    """Insert one row per file, with one statement for any number of files.

    Args:
        database_session: The session that also deletes the rows of the files.
        bucket: The bucket of the files.
        storage_paths: The files. A file that already waits is skipped, because
            the text of a database error could show its path.
    """
    paths = func.unnest(cast(list(storage_paths), ARRAY(Text)))
    await database_session.execute(
        postgresql_insert(PendingFileDeletion)
        .from_select(
            ["bucket_name", "storage_path"], select(literal(bucket.value), paths)
        )
        .on_conflict_do_nothing()
    )


async def add_file_to_delete_later(
    database_session: AsyncSession,
    bucket: StorageBucket,
    storage_path: str,
    *,
    delay: timedelta,
) -> None:
    """Insert the row of one file that must stay for a while.

    Args:
        database_session: The session of the caller.
        bucket: The bucket of the file.
        storage_path: The file. When it already waits, its row stays as it is.
        delay: How long the job must not touch the file. The clock of the
            database counts it.
    """
    await database_session.execute(
        postgresql_insert(PendingFileDeletion)
        .values(
            bucket_name=bucket.value,
            storage_path=storage_path,
            not_before=func.now() + delay,
        )
        .on_conflict_do_nothing()
    )


async def take_back_file(
    database_session: AsyncSession,
    bucket: StorageBucket,
    storage_path: str,
    *,
    smallest_rest: timedelta,
) -> bool:
    """Remove the row of a file that the job has surely not touched yet.

    Args:
        database_session: The session that also saves the new use of the file.
        bucket: The bucket of the file.
        storage_path: The file.
        smallest_rest: How far away the time of the row must still be. A run of
            the job that starts now can then not have read the row.

    Returns:
        `False` when there is no such row, or when its time is too near.
    """
    removed_id = await database_session.scalar(
        delete(PendingFileDeletion)
        .where(
            PendingFileDeletion.bucket_name == bucket.value,
            PendingFileDeletion.storage_path == storage_path,
            PendingFileDeletion.first_deleted_at.is_(None),
            PendingFileDeletion.not_before > func.now() + smallest_rest,
        )
        .returning(PendingFileDeletion.id)
        .execution_options(synchronize_session=False)
    )
    return removed_id is not None


async def allow_deletion_now(
    database_session: AsyncSession, bucket: StorageBucket, storage_path: str
) -> None:
    """Let the next run of the job delete a file that should have stayed.

    Args:
        database_session: The session of the caller.
        bucket: The bucket of the file.
        storage_path: The file. Without a row, nothing changes.
    """
    await database_session.execute(
        update(PendingFileDeletion)
        .where(
            PendingFileDeletion.bucket_name == bucket.value,
            PendingFileDeletion.storage_path == storage_path,
        )
        .values(not_before=None)
        .execution_options(synchronize_session=False)
    )


async def list_files_to_delete(
    database_session: AsyncSession,
    *,
    kept_for: timedelta,
    after_id: UUID | None,
    limit: int,
) -> list[PendingFile]:
    """Read the next files that were never deleted or need the last deletion.

    The age is counted with the clock of the database, which also wrote the
    start time.

    Args:
        database_session: The session of the job.
        kept_for: How old a row must be before it may go away.
        after_id: The last row of the batch before, or `None` for the first.
        limit: The largest number of rows.

    Returns:
        The files in the order of their row ids.
    """
    is_last_time = PendingFileDeletion.created_at < func.now() - kept_for
    statement = (
        select(
            PendingFileDeletion.id,
            PendingFileDeletion.bucket_name,
            PendingFileDeletion.storage_path,
            is_last_time.label("is_last_time"),
        )
        .where(
            or_(PendingFileDeletion.first_deleted_at.is_(None), is_last_time),
            or_(
                PendingFileDeletion.not_before.is_(None),
                PendingFileDeletion.not_before <= func.now(),
            ),
        )
        .order_by(PendingFileDeletion.id)
        .limit(limit)
    )
    if after_id is not None:
        statement = statement.where(PendingFileDeletion.id > after_id)
    rows = await database_session.execute(statement)
    return [PendingFile(**row) for row in rows.mappings()]


async def finish_deletions(
    database_session: AsyncSession,
    *,
    row_ids_to_mark: Collection[UUID],
    row_ids_to_delete: Collection[UUID],
) -> None:
    """Save that the storage has deleted the files.

    Args:
        database_session: The session of the job.
        row_ids_to_mark: Rows that must stay for a second deletion.
        row_ids_to_delete: Rows whose file was deleted for the last time.
    """
    # Two runs can work at the same time. Both lock in one order, so they never
    # wait for each other in a circle.
    await database_session.execute(
        select(PendingFileDeletion.id)
        .where(PendingFileDeletion.id.in_([*row_ids_to_mark, *row_ids_to_delete]))
        .order_by(PendingFileDeletion.id)
        .with_for_update()
    )
    await database_session.execute(
        update(PendingFileDeletion)
        .where(PendingFileDeletion.id.in_(row_ids_to_mark))
        .values(first_deleted_at=func.now())
        .execution_options(synchronize_session=False)
    )
    await database_session.execute(
        delete(PendingFileDeletion)
        .where(PendingFileDeletion.id.in_(row_ids_to_delete))
        .execution_options(synchronize_session=False)
    )
