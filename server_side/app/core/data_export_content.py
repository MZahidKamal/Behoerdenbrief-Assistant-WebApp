"""What a feature gives to the data export of a user (MEMORY D-371).

Each feature builds its own values, and the export writes them down. So the
`users` feature never reads the tables of another feature (ARCHITECTURE §7.1).
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from app.integrations.storage.base import StorageBucket


@dataclass(frozen=True, kw_only=True)
class ExportedFile:
    """One stored file that goes into the export as it is.

    Attributes:
        bucket: The bucket of the encrypted file.
        storage_path: Its place there. It never gets into the export.
        file_name: The name in the export. We make it, never the user.
    """

    bucket: StorageBucket
    storage_path: str
    file_name: str


# `repr=False`: the values hold the texts of the user (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ExportedContent:
    """The data of one feature about one letter.

    Attributes:
        values: What the JSON file says.
        files: The files that belong to it.
    """

    values: Mapping[str, object]
    files: tuple[ExportedFile, ...] = field(default=())


def build_json_file(values: Mapping[str, object]) -> bytes:
    """Write values as a JSON file in UTF-8 that a person can read.

    Args:
        values: Texts, numbers, dates, times, lists and objects.

    Returns:
        The content of the file.

    Raises:
        TypeError: A value has another type, for example an id of the database.
            An id has no place in the export, so the export stops.
    """
    text = json.dumps(values, ensure_ascii=False, indent=2, default=_write_date_or_time)
    return f"{text}\n".encode()


def _write_date_or_time(value: object) -> str:
    # A `datetime` is also a `date`, so it comes first.
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    # Only the type: the value itself could be personal data.
    raise TypeError(f"A {type(value).__name__} cannot be in a data export.")
