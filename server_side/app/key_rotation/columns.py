"""Give the encrypted columns of all tables the current key (SECURITY §5.3).

The columns come from the table models, so a new table is covered by itself.
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

from sqlalchemy import Column, Table, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

# Only with this import the metadata holds every table.
from app import database_models  # noqa: F401
from app.core.database import Base
from app.core.encryption import (
    DecryptionFailedError,
    EncryptionKeys,
    reencrypt_column_value,
)
from app.core.key_rotation import find_window_end, has_other_key_version
from app.core.repeated_save import save_in_own_transaction
from app.key_rotation.progress import StepResult

ENCRYPTED_COLUMN_ENDING: Final = "_encrypted"

# The text of a document must change in the same UPDATE as the path of its PDF
# (MEMORY D-336). `replies/key_rotation_service.py` does both.
COLUMNS_THAT_CHANGE_WITH_A_FILE: Final = frozenset(
    {("reply_documents", "german_text_encrypted")}
)

# Few rows, because all of them are locked until the end of the transaction.
ROWS_PER_BATCH: Final = 25


@dataclass(frozen=True, kw_only=True)
class EncryptedTable:
    """A table with encrypted columns.

    Attributes:
        table: The table.
        id_column: Its primary key, which every value is bound to.
        columns: The encrypted columns that change alone.
    """

    table: Table
    id_column: Column[Any]
    columns: tuple[Column[Any], ...]


def list_encrypted_tables() -> tuple[EncryptedTable, ...]:
    """Find every table with encrypted columns that change alone.

    Returns:
        The tables in the order of their names.
    """
    encrypted_tables = []
    for table_name, table in sorted(Base.metadata.tables.items()):
        columns = tuple(
            column
            for column in table.columns
            if column.name.endswith(ENCRYPTED_COLUMN_ENDING)
            and (table_name, column.name) not in COLUMNS_THAT_CHANGE_WITH_A_FILE
        )
        if columns:
            # A key of two columns would stop the start of the worker here.
            [id_column] = table.primary_key.columns
            encrypted_tables.append(
                EncryptedTable(table=table, id_column=id_column, columns=columns)
            )
    return tuple(encrypted_tables)


async def change_next_rows(
    encrypted_table: EncryptedTable,
    after_id: UUID | None,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    encryption_keys: EncryptionKeys,
) -> StepResult:
    """Encrypt the old values of the next rows again, in one short transaction.

    The rows are locked before they are read, so no change of a user gets lost.
    A row that somebody else has locked is left out. The count at the end of the
    run finds it.

    Args:
        encrypted_table: The table.
        after_id: The `last_id` of the step before.
        session_factory: Gives the short session.
        encryption_keys: The keys, with the old ones.

    Returns:
        How many values have the current key now. A value that cannot be read
        stays as it is and is only logged here.
    """

    async def change(session: AsyncSession) -> StepResult:
        window_end = await find_window_end(session, encrypted_table.id_column, after_id)
        if window_end is None:
            return StepResult()
        statement = _select_old_rows(
            encrypted_table, after_id, window_end, encryption_keys.current_version
        )
        rows = (
            # `FOR NO KEY UPDATE SKIP LOCKED`
            await session.execute(
                statement.with_for_update(key_share=True, skip_locked=True)
            )
        ).all()
        changed_count = 0
        for row in rows:
            new_values, _unreadable_count = await asyncio.to_thread(
                _reencrypt_row, encrypted_table, row._mapping, encryption_keys
            )
            if new_values:
                await session.execute(
                    update(encrypted_table.table)
                    .where(encrypted_table.id_column == row[0])
                    .values(new_values)
                )
                changed_count += len(new_values)
        return StepResult(
            last_id=_get_last_id([row[0] for row in rows], window_end),
            changed_count=changed_count,
        )

    return await save_in_own_transaction(session_factory, change)


async def count_next_rows(
    encrypted_table: EncryptedTable,
    after_id: UUID | None,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    encryption_keys: EncryptionKeys,
) -> StepResult:
    """Count the old values that are left in the next rows. It changes nothing.

    Args:
        encrypted_table: The table.
        after_id: The `last_id` of the step before.
        session_factory: Gives the short session.
        encryption_keys: The keys, with the old ones.

    Returns:
        How many old values can be read, and how many cannot.
    """

    async def read(
        session: AsyncSession,
    ) -> tuple[UUID | None, list[Mapping[Any, Any]]]:
        window_end = await find_window_end(session, encrypted_table.id_column, after_id)
        if window_end is None:
            return None, []
        rows = await session.execute(
            _select_old_rows(
                encrypted_table, after_id, window_end, encryption_keys.current_version
            )
        )
        return window_end, [row._mapping for row in rows]

    window_end, rows = await save_in_own_transaction(session_factory, read)
    if window_end is None:
        return StepResult()
    still_old_count = 0
    unreadable_count = 0
    for row in rows:
        new_values, unreadable_values = await asyncio.to_thread(
            _reencrypt_row, encrypted_table, row, encryption_keys
        )
        still_old_count += len(new_values)
        unreadable_count += unreadable_values
    return StepResult(
        last_id=_get_last_id(
            [row[encrypted_table.id_column] for row in rows], window_end
        ),
        still_old_count=still_old_count,
        unreadable_count=unreadable_count,
    )


def _get_last_id(old_row_ids: Sequence[UUID], window_end: UUID) -> UUID:
    # A full batch can leave old rows behind it in the same window.
    if len(old_row_ids) == ROWS_PER_BATCH:
        return old_row_ids[-1]
    return window_end


def _select_old_rows(
    encrypted_table: EncryptedTable,
    after_id: UUID | None,
    window_end: UUID,
    current_version: int,
) -> Any:
    statement = (
        select(encrypted_table.id_column, *encrypted_table.columns)
        .where(
            encrypted_table.id_column <= window_end,
            or_(
                *(
                    has_other_key_version(column, current_version)
                    for column in encrypted_table.columns
                )
            ),
        )
        .order_by(encrypted_table.id_column)
        .limit(ROWS_PER_BATCH)
    )
    if after_id is None:
        return statement
    return statement.where(encrypted_table.id_column > after_id)


def _reencrypt_row(
    encrypted_table: EncryptedTable,
    row: Mapping[Any, Any],
    encryption_keys: EncryptionKeys,
) -> tuple[dict[str, bytes], int]:
    # Returns the new values by column name, and how many cannot be read.
    current_first_byte = bytes([encryption_keys.current_version])
    new_values: dict[str, bytes] = {}
    unreadable_count = 0
    for column in encrypted_table.columns:
        old_value = row[column]
        if old_value is None or old_value[:1] == current_first_byte:
            continue
        try:
            new_values[column.name] = reencrypt_column_value(
                old_value,
                encrypted_table.table.name,
                column.name,
                row[encrypted_table.id_column],
                encryption_keys,
            )
        except DecryptionFailedError:
            # `encryption.py` has logged the table, the column and the row.
            unreadable_count += 1
    return new_values, unreadable_count
