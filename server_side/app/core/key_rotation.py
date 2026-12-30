"""How a feature describes its stored files for a new encryption key.

The work itself is in `app/key_rotation/`. It must change paths in the tables of
two features, and only a feature may change its own tables (RULES §4.2). So each
of them gives three functions, and this module has the types for them.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

from sqlalchemy import ColumnElement, LargeBinary, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.integrations.storage.base import StorageBucket

# How many rows one search looks at. Each search takes a few milliseconds then,
# far below its time limit, also on a much slower disk (MEMORY D-376).
ROWS_PER_WINDOW: Final = 500


def has_other_key_version(
    encrypted_column: ColumnElement[bytes | None] | InstrumentedAttribute[bytes | None],
    key_version: int,
) -> ColumnElement[bool]:
    """Build the condition that a value was not encrypted with this key.

    Args:
        encrypted_column: A column whose values start with their key version.
        key_version: The version of the current key.

    Returns:
        The condition. An empty column (NULL) does not fulfil it. A value
        without any byte does: `substring` gives no byte then, while
        `get_byte` would end the whole query with an error.
    """
    first_byte = func.substring(encrypted_column, 1, 1, type_=LargeBinary)
    return first_byte != bytes([key_version])


async def find_window_end(
    database_session: AsyncSession,
    id_column: ColumnElement[UUID] | InstrumentedAttribute[UUID],
    after_id: UUID | None,
) -> UUID | None:
    """Find the last id of the next few rows of a table, old and new ones.

    The search for old values then looks only at the rows up to this id. So one
    statement never reads a whole large table, also when no old value is left.
    The range has no gaps: a row that comes into it before the search is found,
    and a row behind it belongs to the next window.

    Args:
        database_session: The session that also searches the window.
        id_column: The primary key of the table.
        after_id: The end of the window before, or `None` for the first one.

    Returns:
        The id, or `None` when no row is left.
    """
    window = select(id_column.label("row_id")).order_by(id_column)
    if after_id is not None:
        window = window.where(id_column > after_id)
    # Postgres has no `max` for a UUID.
    window_ids = window.limit(ROWS_PER_WINDOW).subquery()
    window_end: UUID | None = await database_session.scalar(
        select(window_ids.c.row_id).order_by(window_ids.c.row_id.desc()).limit(1)
    )
    return window_end


@dataclass(frozen=True, kw_only=True)
class RowWithFile:
    """What a row knows about its file. Two equal ones mean: nothing changed.

    Attributes:
        row_id: The row.
        storage_path: The path of the file. It holds the id of the user.
        text_encrypted: The text that must change together with the file.
            `None` for a row without such a text.
    """

    row_id: UUID
    storage_path: str = field(repr=False)
    text_encrypted: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True, kw_only=True)
class OldFile:
    """A row whose file has an old key.

    Attributes:
        row: The row and its file.
        is_in_use: Whether other work is changing the row now. Then the file
            must wait for the next run.
    """

    row: RowWithFile
    is_in_use: bool


@dataclass(frozen=True, kw_only=True)
class FoundFile:
    """The result of one search in one window of rows.

    Attributes:
        last_id: The next search starts behind this row: the row of the file, or
            the end of the window when no file was found. `None` when no row is
            left.
        old_file: The first old file of the window, or `None`.
    """

    last_id: UUID | None = None
    old_file: OldFile | None = None


@dataclass(frozen=True, kw_only=True)
class RotatedFiles:
    """The files of one table and how to change them.

    Attributes:
        table_name: The table, for the log.
        path_column_name: The column of `storage_path`, for the log.
        text_column_name: The column of `text_encrypted`, or `None`.
        bucket: The bucket of the files.
        find_next: Looks in the next window after an id for the first row whose
            file has another key than the given version.
        lock_row: Locks one row, and first its letter, so a deletion of the
            letter waits. `None` when the row is gone or in use.
        save_new_file: Changes the locked row from the first to the second
            value, with the given key version, in one UPDATE.
    """

    table_name: str
    path_column_name: str
    text_column_name: str | None
    bucket: StorageBucket
    find_next: Callable[[AsyncSession, int, UUID | None], Awaitable[FoundFile]]
    lock_row: Callable[[AsyncSession, UUID], Awaitable[RowWithFile | None]]
    save_new_file: Callable[
        [AsyncSession, RowWithFile, RowWithFile, int], Awaitable[None]
    ]
