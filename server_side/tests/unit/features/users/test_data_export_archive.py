"""Unit tests: the ZIP files, the README and the JSON of a data export (T-340).

All texts are invented (SECURITY §16a).
"""

import io
import random
import tracemalloc
import zipfile
from datetime import UTC, date, datetime
from uuid import uuid4

import allure
import pytest

from app.core.data_export_content import build_json_file
from app.features.users.data_export_archive import (
    DataExportArchive,
    ExportedFileTooLargeError,
)
from app.features.users.data_export_readme import build_readme

pytestmark = [allure.feature("users"), allure.story("MEMORY D-371 (archive)")]

CREATED_AT = datetime(2026, 12, 29, 23, 30, 8, tzinfo=UTC)

# A file with a name of 3 characters needs 82 bytes and its content, so each of
# these files adds exactly 100 bytes. The README of the tests needs at most 100.
CONTENT = b"x" * 18
END_OF_LIST_BYTES = 22
THREE_FILES_BYTES = END_OF_LIST_BYTES + 300
ONE_MEBIBYTE = 1024 * 1024


class _StoredParts:
    """Keeps every ZIP file that the archive gives out."""

    def __init__(self) -> None:
        self.zip_files: list[bytes] = []

    async def store(self, zip_file: bytes) -> None:
        self.zip_files.append(zip_file)

    def list_names(self) -> list[list[str]]:
        return [list(_read_zip_file(zip_file)) for zip_file in self.zip_files]


def _read_zip_file(zip_file: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(zip_file)) as opened_file:
        # It also checks the checksum of every file.
        assert opened_file.testzip() is None
        return {name: opened_file.read(name) for name in opened_file.namelist()}


def _build_archive(parts: _StoredParts, maximum_part_bytes: int) -> DataExportArchive:
    return DataExportArchive(
        parts.store, maximum_part_bytes=maximum_part_bytes, created_at=CREATED_AT
    )


def _build_short_readme(part_count: int) -> bytes:
    return str(part_count).encode()


async def _add_group(archive: DataExportArchive, *names: str) -> None:
    archive.start_group()
    for name in names:
        await archive.add_file(name, CONTENT)


async def test_one_part_has_every_file_and_exactly_the_expected_size() -> None:
    """The size is known before the ZIP file is written."""
    parts = _StoredParts()
    archive = _build_archive(parts, 10_000)
    await _add_group(archive, "a/1", "a/2")

    part_count = await archive.finish(_build_short_readme)

    assert part_count == 1
    assert [_read_zip_file(zip_file) for zip_file in parts.zip_files] == [
        {"a/1": CONTENT, "a/2": CONTENT, "README.txt": b"1"}
    ]
    assert len(parts.zip_files[0]) == END_OF_LIST_BYTES + 2 * 100 + 97


@pytest.mark.parametrize(
    ("maximum_part_bytes", "expected_names"),
    [
        (THREE_FILES_BYTES, [["a/1", "a/2", "README.txt"]]),
        (THREE_FILES_BYTES - 1, [["a/1", "a/2"], ["README.txt"]]),
    ],
)
async def test_a_part_is_full_at_exactly_its_limit(
    maximum_part_bytes: int, expected_names: list[list[str]]
) -> None:
    """One byte less, and the last file goes to the next part."""
    parts = _StoredParts()
    archive = _build_archive(parts, maximum_part_bytes)
    await _add_group(archive, "a/1", "a/2")

    part_count = await archive.finish(_build_short_readme)

    assert parts.list_names() == expected_names
    assert part_count == len(expected_names)


async def test_a_letter_that_fits_into_one_part_is_not_split() -> None:
    """Its first file moves to the next part together with the second one."""
    parts = _StoredParts()
    archive = _build_archive(parts, THREE_FILES_BYTES)
    await _add_group(archive, "a/1", "a/2")
    await _add_group(archive, "b/1", "b/2")

    await archive.finish(_build_short_readme)

    assert parts.list_names() == [["a/1", "a/2"], ["b/1", "b/2", "README.txt"]]
    assert _read_zip_file(parts.zip_files[1])["README.txt"] == b"2"


async def test_a_letter_larger_than_a_part_is_split_between_its_files() -> None:
    """No file is lost and none is there twice."""
    parts = _StoredParts()
    archive = _build_archive(parts, THREE_FILES_BYTES)
    await _add_group(archive, "a/1")
    await _add_group(archive, "b/1", "b/2", "b/3", "b/4")

    await archive.finish(_build_short_readme)

    assert parts.list_names() == [
        ["a/1"],
        ["b/1", "b/2", "b/3"],
        ["b/4", "README.txt"],
    ]


async def test_a_file_larger_than_a_part_stops_the_export() -> None:
    """The largest file that fits is taken, and one byte more is refused."""
    parts = _StoredParts()
    archive = _build_archive(parts, 1_000)
    largest_content = b"x" * (1_000 - END_OF_LIST_BYTES - 82)
    await archive.add_file("a/1", largest_content)

    with pytest.raises(ExportedFileTooLargeError):
        await archive.add_file("a/2", largest_content + b"x")

    assert parts.zip_files == []


async def test_an_archive_without_a_file_has_only_the_readme() -> None:
    """The smallest case still gives a ZIP file that opens."""
    parts = _StoredParts()

    part_count = await _build_archive(parts, 1_000).finish(_build_short_readme)

    assert part_count == 1
    assert parts.list_names() == [["README.txt"]]


async def test_random_files_never_pass_the_limit_and_none_is_lost() -> None:
    """Many invented accounts, from no letter to twelve."""
    split_letter_count = 0
    for seed in range(300):
        numbers = random.Random(seed)  # noqa: S311  # Only test sizes.
        parts = _StoredParts()
        archive = _build_archive(parts, 2_000)
        expected_files: dict[str, bytes] = {}
        for letter_number in range(seed % 13):
            archive.start_group()
            for page_number in range(numbers.randint(0, 6)):
                name = f"letters/{letter_number}/{page_number}"
                expected_files[name] = numbers.randbytes(numbers.randint(0, 1_800))
                await archive.add_file(name, expected_files[name])

        part_count = await archive.finish(_build_short_readme)

        opened_parts = [_read_zip_file(zip_file) for zip_file in parts.zip_files]
        assert part_count == len(parts.zip_files), seed
        assert max(len(zip_file) for zip_file in parts.zip_files) <= 2_000, seed
        assert opened_parts[-1].pop("README.txt") == str(part_count).encode(), seed
        names = [name for part in opened_parts for name in part]
        assert names == list(expected_files), seed
        for part in opened_parts:
            for name, content in part.items():
                assert content == expected_files[name], seed

        folders = [{name.rsplit("/", 1)[0] for name in part} for part in opened_parts]
        split_letter_count += sum(
            len(first & second)
            for first, second in zip(folders, folders[1:], strict=False)
        )
    # The rare case really happened.
    assert split_letter_count > 50


async def test_a_split_letter_is_not_in_the_memory_twice() -> None:
    """The files leave the memory while their part is written."""
    part_sizes: list[int] = []

    async def forget_part(zip_file: bytes) -> None:
        part_sizes.append(len(zip_file))

    archive = DataExportArchive(
        forget_part, maximum_part_bytes=16 * ONE_MEBIBYTE, created_at=CREATED_AT
    )
    archive.start_group()
    tracemalloc.start()
    try:
        for number in range(48):
            await archive.add_file(f"a/{number}", bytes(ONE_MEBIBYTE))
        await archive.finish(_build_short_readme)
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert len(part_sizes) == 4
    # Measured: 1.2 parts, and 2.1 parts when the files stay in the memory.
    assert peak_bytes < 1.6 * 16 * ONE_MEBIBYTE


async def test_the_files_show_the_time_of_berlin() -> None:
    """The ZIP format has no time zone, and it is already the next day there."""
    parts = _StoredParts()

    await _build_archive(parts, 1_000).finish(_build_short_readme)

    with zipfile.ZipFile(io.BytesIO(parts.zip_files[0])) as opened_file:
        assert opened_file.infolist()[0].date_time == (2026, 12, 30, 0, 30, 8)


def test_the_readme_has_the_day_and_the_number_in_both_languages() -> None:
    """English and Bengali, with line ends that every editor shows."""
    text = build_readme(created_on=date(2026, 12, 29), part_count=3).decode()

    english_text, bengali_text = text.split("\r\n\r\n\r\n")
    assert "Created on: 2026-12-29\r\n" in english_text
    assert "Number of ZIP files (parts): 3\r\n" in english_text
    assert "the app does not protect them" in english_text
    assert "তৈরির তারিখ: 2026-12-29\r\n" in bengali_text
    assert "ZIP ফাইলের সংখ্যা (অংশ): 3\r\n" in bengali_text
    assert "অ্যাপ এগুলোকে আর সুরক্ষা দেয় না" in bengali_text
    assert (
        "- cases.json: অফিসে আপনার চলমান বিষয়গুলো (Vorgang), "
        "সেগুলোর নম্বর ও যোগাযোগের তথ্য\r\n"
    ) in bengali_text
    assert "{" not in text
    assert "\n" not in text.replace("\r\n", "")


def test_the_json_keeps_bengali_text_and_umlauts_readable() -> None:
    """A person can read the file in a text editor."""
    json_file = build_json_file(
        {"city": "Köln", "summary": "সারাংশ", "day": date(2026, 12, 29), "at": CREATED_AT}
    )

    assert json_file.decode() == (
        "{\n"
        '  "city": "Köln",\n'
        '  "summary": "সারাংশ",\n'
        '  "day": "2026-12-29",\n'
        '  "at": "2026-12-29T23:30:08+00:00"\n'
        "}\n"
    )


def test_the_json_refuses_an_id_of_the_database() -> None:
    """An id that slips into the values stops the export."""
    with pytest.raises(TypeError):
        build_json_file({"id": uuid4()})
