"""How a feature describes its stored files for a new encryption key.

The work itself is in `app/key_rotation/`. It must change paths in the tables of
two features, and only a feature may change its own tables (RULES §4.2). So each
of them gives three functions, and this module has the types for them.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import ColumnElement, LargeBinary, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.integrations.storage.base import StorageBucket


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
class RotatedFiles:
    """The files of one table and how to change them.

    Attributes:
        table_name: The table, for the log.
        path_column_name: The column of `storage_path`, for the log.
        text_column_name: The column of `text_encrypted`, or `None`.
        bucket: The bucket of the files.
        find_next: Finds the first row after an id whose file has another key
            than the given version.
        lock_row: Locks one row, and first its letter, so a deletion of the
            letter waits. `None` when the row is gone or in use.
        save_new_file: Changes the locked row from the first to the second
            value, with the given key version, in one UPDATE.
    """

    table_name: str
    path_column_name: str
    text_column_name: str | None
    bucket: StorageBucket
    find_next: Callable[[AsyncSession, int, UUID | None], Awaitable[OldFile | None]]
    lock_row: Callable[[AsyncSession, UUID], Awaitable[RowWithFile | None]]
    save_new_file: Callable[
        [AsyncSession, RowWithFile, RowWithFile, int], Awaitable[None]
    ]
