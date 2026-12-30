"""Give the stored files of letters and replies the current key (SECURITY §5.3).

The encryption binds a file to its path, so a new key always needs a new path.
The order of the steps keeps every file, also when the worker dies between two
of them:

1. Read the old file and encrypt it again in memory.
2. Put the new path on the list of files to delete, for one hour later.
3. Store the new file, read it back and compare the content.
4. In one transaction: check that nobody changed the row, save the new path,
   take the new path off the list and put the old path on it.

No transaction is open while the storage works.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.encryption import (
    DecryptionFailedError,
    EncryptionKeys,
    reencrypt_column_value,
)
from app.core.file_storage import (
    ReencryptedFile,
    StoredFileDiffersError,
    build_path_beside,
    reencrypt_stored_file,
    store_reencrypted_file,
)
from app.core.key_rotation import FoundFile, RotatedFiles, RowWithFile
from app.core.repeated_save import save_in_own_transaction
from app.features.file_deletion import service as file_deletion_service
from app.integrations.storage.base import (
    StorageAdapter,
    StorageAdapterError,
    StorageUnavailableError,
)
from app.key_rotation.progress import StepResult

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class FileTools:
    """The outside parts for the work on files.

    Attributes:
        session_factory: Gives the short sessions.
        storage_adapter: Reads and stores the encrypted files.
        encryption_keys: The keys, with the old ones.
    """

    session_factory: async_sessionmaker[AsyncSession]
    storage_adapter: StorageAdapter
    encryption_keys: EncryptionKeys


async def change_next_file(
    files: RotatedFiles, after_id: UUID | None, *, tools: FileTools
) -> StepResult:
    """Give the next old file the current key.

    Args:
        files: The files of one table.
        after_id: The `last_id` of the step before.
        tools: The outside parts.

    Returns:
        One changed file, or none when the window has no old file, or when the
        file is in use, cannot be read, or was changed or deleted meanwhile. The
        count at the end of the run finds every file that is left.

    Raises:
        StorageUnavailableError: The storage is down. The row is unchanged.
        SaveFailedError: The database is down.
    """
    found = await _find_next(files, after_id, tools)
    old_file = found.old_file
    if old_file is None:
        # The next step looks behind this window. Without a row it is the end.
        return StepResult(last_id=found.last_id)
    old_row = old_file.row
    if old_file.is_in_use:
        return StepResult(last_id=old_row.row_id)

    reencrypted = await _reencrypt(files, old_row, tools)
    if reencrypted is None:
        return StepResult(last_id=old_row.row_id)
    new_row, file = reencrypted

    # Before the file exists: a worker that dies later leaves nothing behind.
    await save_in_own_transaction(
        tools.session_factory,
        lambda session: file_deletion_service.delete_file_later(
            session, files.bucket, new_row.storage_path
        ),
    )
    try:
        await store_reencrypted_file(
            file,
            storage_adapter=tools.storage_adapter,
            encryption_keys=tools.encryption_keys,
        )
    except StorageUnavailableError:
        raise
    except (
        StorageAdapterError,
        StoredFileDiffersError,
        DecryptionFailedError,
    ) as error:
        # The old file is good. For example, the storage is full.
        _log_problem(
            "A file could not get the current key",
            files,
            files.path_column_name,
            old_row,
            error,
        )
        return StepResult(last_id=old_row.row_id)

    is_changed = await _save_new_row(files, old_row, new_row, tools)
    return StepResult(last_id=old_row.row_id, changed_count=int(is_changed))


async def count_next_file(
    files: RotatedFiles, after_id: UUID | None, *, tools: FileTools
) -> StepResult:
    """Look at the next file that still has an old key. It changes nothing.

    Args:
        files: The files of one table.
        after_id: The `last_id` of the step before.
        tools: The outside parts.

    Returns:
        One readable or one unreadable old file, or none when the window has no
        old file.

    Raises:
        StorageUnavailableError: The storage is down.
        SaveFailedError: The database is down.
    """
    found = await _find_next(files, after_id, tools)
    old_file = found.old_file
    if old_file is None:
        return StepResult(last_id=found.last_id)
    if old_file.is_in_use or await _reencrypt(files, old_file.row, tools) is not None:
        return StepResult(last_id=found.last_id, still_old_count=1)
    return StepResult(last_id=found.last_id, unreadable_count=1)


async def _find_next(
    files: RotatedFiles, after_id: UUID | None, tools: FileTools
) -> FoundFile:
    return await save_in_own_transaction(
        tools.session_factory,
        lambda session: files.find_next(
            session, tools.encryption_keys.current_version, after_id
        ),
    )


async def _reencrypt(
    files: RotatedFiles, old_row: RowWithFile, tools: FileTools
) -> tuple[RowWithFile, ReencryptedFile] | None:
    # Everything in memory. `None` when the text or the file cannot be read.
    new_path = build_path_beside(old_row.storage_path)
    column_name = files.path_column_name
    try:
        new_text = None
        if files.text_column_name is not None and old_row.text_encrypted is not None:
            column_name = files.text_column_name
            new_text = reencrypt_column_value(
                old_row.text_encrypted,
                files.table_name,
                column_name,
                old_row.row_id,
                tools.encryption_keys,
            )
        column_name = files.path_column_name
        file = await reencrypt_stored_file(
            files.bucket,
            old_row.storage_path,
            new_path,
            storage_adapter=tools.storage_adapter,
            encryption_keys=tools.encryption_keys,
        )
    except StorageUnavailableError:
        raise
    except (StorageAdapterError, DecryptionFailedError) as error:
        _log_problem(
            "A stored file or its text could not be read",
            files,
            column_name,
            old_row,
            error,
        )
        return None
    new_row = RowWithFile(
        row_id=old_row.row_id, storage_path=new_path, text_encrypted=new_text
    )
    return new_row, file


async def _save_new_row(
    files: RotatedFiles, old_row: RowWithFile, new_row: RowWithFile, tools: FileTools
) -> bool:
    async def save(session: AsyncSession) -> bool:
        current_row = await files.lock_row(session, old_row.row_id)
        # The commit of the try before has worked, only its answer got lost.
        if current_row == new_row:
            return True
        # The row is gone, or somebody else has given it another file or text.
        if current_row != old_row:
            await file_deletion_service.drop_new_file(
                session, files.bucket, new_row.storage_path
            )
            return False
        if not await file_deletion_service.keep_new_file(
            session, files.bucket, new_row.storage_path
        ):
            # This took nearly an hour. The job may delete the new file now.
            return False
        await files.save_new_file(
            session, old_row, new_row, tools.encryption_keys.current_version
        )
        await file_deletion_service.delete_file_later(
            session, files.bucket, old_row.storage_path
        )
        return True

    return await save_in_own_transaction(tools.session_factory, save)


def _log_problem(
    message: str,
    files: RotatedFiles,
    column_name: str,
    row: RowWithFile,
    error: Exception,
) -> None:
    # Never the path and never the text of the error (SECURITY §15).
    logger.error(
        message,
        extra={
            "table_name": files.table_name,
            "column_name": column_name,
            "row_id": str(row.row_id),
            "error_type": type(error).__name__,
        },
    )
