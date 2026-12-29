"""Put the files of a data export into ZIP files of a limited size (MEMORY D-371).

The files come one after the other. A finished ZIP file goes to the storage at
once. So the memory never holds more than one part and one more file, however
many letters a user has.

The files are stored without compression: images and PDFs do not get smaller,
and the size of a part is then known before it is written.
"""

import io
import zipfile
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from app.core.date_and_time import BERLIN_TIME_ZONE

README_FILE_NAME: Final = "README.txt"

# The sizes of the ZIP format: the header before each file, its entry in the
# list at the end, and the end of that list. Both headers hold the file name.
_LOCAL_HEADER_BYTES: Final = 30
_LIST_ENTRY_BYTES: Final = 46
_END_OF_LIST_BYTES: Final = 22

# The text of the README has the number of parts. Its place is measured with
# this number, so it is always large enough.
_LARGEST_PART_COUNT: Final = 9_999

StorePart = Callable[[bytes], Awaitable[None]]


class ExportedFileTooLargeError(Exception):
    """One single file is larger than a whole part, so it fits nowhere."""


# `repr=False`: the content is personal data (SECURITY §15).
@dataclass(frozen=True, kw_only=True, repr=False)
class ArchiveEntry:
    """One file inside a ZIP file.

    Attributes:
        name: The path in the ZIP file, only with ASCII characters.
        content: The content.
    """

    name: str
    content: bytes

    @property
    def size_in_zip(self) -> int:
        """The bytes that this file adds to a ZIP file."""
        header_bytes = _LOCAL_HEADER_BYTES + _LIST_ENTRY_BYTES
        return header_bytes + 2 * len(self.name.encode()) + len(self.content)


class DataExportArchive:
    """Collects files and gives them out as ZIP files of a limited size.

    The files of one letter are a group. A group stays in one part when it fits.
    A group that is larger than a part is split between its files.

    Args:
        store_part: Stores one finished ZIP file. The first call gets the part
            that is built first.
        maximum_part_bytes: The largest ZIP file.
        created_at: The time that the files in the ZIP file show.
    """

    def __init__(
        self, store_part: StorePart, *, maximum_part_bytes: int, created_at: datetime
    ) -> None:
        self._store_part = store_part
        self._maximum_part_bytes = maximum_part_bytes
        # The ZIP format has no time zone, so it gets the local time.
        self._shown_time = created_at.astimezone(BERLIN_TIME_ZONE)
        self._entries: list[ArchiveEntry] = []
        self._group_start = 0
        self._stored_part_count = 0

    def start_group(self) -> None:
        """Begin a new group. The next files belong together."""
        self._group_start = len(self._entries)

    async def add_file(self, name: str, content: bytes) -> None:
        """Add one file to the current group.

        Args:
            name: The path in the ZIP file.
            content: The content.

        Raises:
            ExportedFileTooLargeError: The file alone is larger than a part.
        """
        entry = ArchiveEntry(name=name, content=content)
        await self._make_room(entry.size_in_zip)
        self._entries.append(entry)

    async def finish(self, build_readme: Callable[[int], bytes]) -> int:
        """Add the README to the current group and store the last part.

        Only now the number of parts is known, so the README comes last.

        Args:
            build_readme: Builds the text for a number of parts.

        Returns:
            The number of all parts, the last one included.
        """
        largest_readme = ArchiveEntry(
            name=README_FILE_NAME, content=build_readme(_LARGEST_PART_COUNT)
        )
        await self._make_room(largest_readme.size_in_zip)
        part_count = self._stored_part_count + 1
        self._entries.append(
            ArchiveEntry(name=README_FILE_NAME, content=build_readme(part_count))
        )
        await self._store_first_entries(len(self._entries))
        return part_count

    async def _make_room(self, new_bytes: int) -> None:
        if _END_OF_LIST_BYTES + new_bytes > self._maximum_part_bytes:
            raise ExportedFileTooLargeError("A file is larger than a whole part.")
        if self._fits(self._entries, new_bytes):
            return
        # The group moves to the next part, when it fits there together with the
        # new file. Otherwise it is split here. No variable may hold the list of
        # the group: its files would stay in memory while the part is written.
        is_group_moved = self._group_start > 0 and self._fits(
            self._entries[self._group_start :], new_bytes
        )
        await self._store_first_entries(
            self._group_start if is_group_moved else len(self._entries)
        )

    def _fits(self, entries: Iterable[ArchiveEntry], new_bytes: int) -> bool:
        used_bytes = sum(entry.size_in_zip for entry in entries)
        return _END_OF_LIST_BYTES + used_bytes + new_bytes <= self._maximum_part_bytes

    async def _store_first_entries(self, entry_count: int) -> None:
        part_entries = deque(self._entries[:entry_count])
        self._entries = self._entries[entry_count:]
        self._group_start = 0
        await self._store_part(self._build_zip_file(part_entries))
        self._stored_part_count += 1

    def _build_zip_file(self, part_entries: deque[ArchiveEntry]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as zip_file:
            # Each file leaves the memory after it is written. Otherwise the
            # part would be there twice.
            while part_entries:
                entry = part_entries.popleft()
                zip_file.writestr(
                    zipfile.ZipInfo(entry.name, self._shown_time.timetuple()[:6]),
                    entry.content,
                )
        return buffer.getvalue()
