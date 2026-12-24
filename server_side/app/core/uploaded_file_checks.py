"""Check the size, the real type and the pages of uploaded files (SECURITY §8).

A file name and the content type of a browser can say anything, so they are
never an input here. Only the first bytes of the file decide what it is.

This module is in `core/`, because letters and knowledge sources use the same
checks, and a feature must not use the inside of another feature. It talks to
no outside system, so it is no integration (ARCHITECTURE §5).

The functions are plain and synchronous: no database, no storage, no settings.
The caller runs them in a thread (RULES §4.3).
"""

from collections.abc import Sequence, Set
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from app.core.exceptions import AppException
from app.core.pdf_checks import PdfNotAllowedError, count_pages_of_allowed_pdf
from app.core.request_size_limit import BYTES_PER_MEGABYTE

# The largest single file (SECURITY §8). MB means the same as in the limit of
# the whole request.
MAX_UPLOADED_FILE_BYTES: Final = 10 * BYTES_PER_MEGABYTE

# A letter has at most 10 pages, and every file has at least one (SECURITY §8).
MAX_LETTER_PAGES: Final = 10
MAX_UPLOADED_FILES: Final = 10

_JPEG_START: Final = b"\xff\xd8\xff"
_PNG_START: Final = b"\x89PNG\r\n\x1a\n"
_PDF_START: Final = b"%PDF-"

# HEIC, AVIF and MP4 files have the same container. It starts with a box: four
# bytes for its size, the word "ftyp", the main brand, four bytes for a version
# and then more brands. A brand has four letters and names a kind of content.
_FILE_TYPE_BOX_WORD: Final = b"ftyp"
_BRAND_LENGTH: Final = 4
_SMALLEST_FILE_TYPE_BOX_BYTES: Final = 16

# A camera writes about ten brands. The limit stops a file that is one endless
# list of brands.
_LARGEST_FILE_TYPE_BOX_BYTES: Final = 1024

# `heic` and `heix` are still images in the HEVC format. `mif1` only says
# "still images", so it needs one of the two others next to it.
_HEIC_BRANDS: Final = frozenset({b"heic", b"heix"})
_STILL_IMAGE_MAIN_BRANDS: Final = _HEIC_BRANDS | {b"mif1"}

# One of these brands anywhere in the box refuses the file: AVIF images, image
# sequences and videos.
_REFUSED_BRANDS: Final = frozenset(
    {
        b"avif",
        b"avis",
        b"msf1",
        b"hevc",
        b"hevx",
        b"hevm",
        b"hevs",
        b"isom",
        b"iso2",
        b"iso3",
        b"iso4",
        b"iso5",
        b"iso6",
        b"mp41",
        b"mp42",
        b"avc1",
        b"qt  ",
        b"M4V ",
        b"3gp4",
        b"3gp5",
    }
)


class UploadedFileType(StrEnum):
    """The allowed types; the values are the content types of `letter_pages`."""

    JPEG = "image/jpeg"
    PNG = "image/png"
    HEIC = "image/heic"
    PDF = "application/pdf"


# What a letter may be made of (SECURITY §8).
LETTER_FILE_TYPES: Final = frozenset(UploadedFileType)


class UploadedFileErrorCode(StrEnum):
    """The error codes of the upload checks (API_DESIGN §4.5)."""

    FILE_TOO_LARGE = "file_too_large"
    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"
    TOO_MANY_PAGES = "too_many_pages"
    INVALID_PDF = "invalid_pdf"


class UploadedFileError(AppException):
    """Base class: one uploaded file is not allowed.

    Attributes:
        file_position: The position of the file in the list of the request. The
            first file is 0. The API answer does not contain it yet (T-215).

    Args:
        file_position: The position of the file that was the cause.
    """

    def __init__(self, file_position: int) -> None:
        super().__init__()
        self.file_position = file_position


class FileTooLargeError(UploadedFileError):
    """The file is larger than 10 MB."""

    code = UploadedFileErrorCode.FILE_TOO_LARGE
    status = 413
    title = "File is larger than 10 MB"


class UnsupportedFileTypeError(UploadedFileError):
    """The content of the file is not JPEG, PNG, HEIC or PDF."""

    code = UploadedFileErrorCode.UNSUPPORTED_FILE_TYPE
    status = 415
    title = "File is not a JPEG, PNG, HEIC or PDF"


class TooManyPagesError(UploadedFileError):
    """All files together have too many pages.

    The position is the file with the first page over the limit.
    """

    code = UploadedFileErrorCode.TOO_MANY_PAGES
    status = 422
    title = "Upload has too many pages"


class InvalidPdfError(UploadedFileError):
    """The PDF is encrypted, damaged, or has a part that is not allowed."""

    code = UploadedFileErrorCode.INVALID_PDF
    status = 422
    title = "PDF is encrypted, damaged or has parts that are not allowed"


@dataclass(frozen=True, slots=True)
class CheckedFile:
    """What the checks found out about one file.

    Attributes:
        file_type: The real type of the file.
        page_count: The number of pages. An image is one page.
    """

    file_type: UploadedFileType
    page_count: int


def check_uploaded_files(
    file_contents: Sequence[bytes],
    *,
    maximum_page_count: int = MAX_LETTER_PAGES,
    allowed_file_types: Set[UploadedFileType] = LETTER_FILE_TYPES,
) -> list[CheckedFile]:
    """Check all files of one upload and count their pages.

    The quick checks of all files come first, so no PDF is read when another
    file is wrong anyway.

    Args:
        file_contents: The bytes of the files, in the order of the request.
        maximum_page_count: The most pages of all files together. A letter has
            at most 10; the upload of a knowledge source passes its own limit.
        allowed_file_types: The types that the caller accepts. A letter can be
            all four; a knowledge source is only a PDF.

    Returns:
        The type and the pages of each file, in the same order.

    Raises:
        TooManyPagesError: More than 10 files, or too many pages in total.
        FileTooLargeError: A file is larger than 10 MB.
        UnsupportedFileTypeError: A file has no allowed type.
        InvalidPdfError: A PDF is encrypted, damaged or not allowed.
    """
    if len(file_contents) > MAX_UPLOADED_FILES:
        raise TooManyPagesError(file_position=MAX_UPLOADED_FILES)

    file_types: list[UploadedFileType] = []
    for file_position, file_content in enumerate(file_contents):
        file_type = check_file_size_and_type(file_content, file_position)
        if file_type not in allowed_file_types:
            raise UnsupportedFileTypeError(file_position)
        file_types.append(file_type)

    # Stop at the first page over the limit, so later PDFs are not read.
    checked_files: list[CheckedFile] = []
    total_page_count = 0
    for file_position, (file_type, file_content) in enumerate(
        zip(file_types, file_contents, strict=True)
    ):
        page_count = 1
        if file_type == UploadedFileType.PDF:
            page_count = _count_pdf_pages(file_content, file_position)
        total_page_count += page_count
        if total_page_count > maximum_page_count:
            raise TooManyPagesError(file_position)
        checked_files.append(CheckedFile(file_type, page_count))
    return checked_files


def check_file_size_and_type(
    file_content: bytes, file_position: int
) -> UploadedFileType:
    """Check the size of one file and find its real type.

    Args:
        file_content: The bytes of the file.
        file_position: The position of the file in the list, for the error.

    Returns:
        The type that the content shows.

    Raises:
        FileTooLargeError: The file is larger than 10 MB.
        UnsupportedFileTypeError: The content has no allowed type, or the file
            is empty.
    """
    # The order of SECURITY §8: first the size, then the type.
    if len(file_content) > MAX_UPLOADED_FILE_BYTES:
        raise FileTooLargeError(file_position)

    file_type = detect_file_type(file_content)
    if file_type is None:
        raise UnsupportedFileTypeError(file_position)
    return file_type


def detect_file_type(file_content: bytes) -> UploadedFileType | None:
    """Find the type of a file from its first bytes.

    A file can be made so that two programs read it as two types. Here the
    start decides, and every later step reads the file only as this type.

    Args:
        file_content: The bytes of the file.

    Returns:
        The type, or `None` when it is not allowed.
    """
    if file_content.startswith(_JPEG_START):
        return UploadedFileType.JPEG
    if file_content.startswith(_PNG_START):
        return UploadedFileType.PNG

    # Some programs accept bytes before "%PDF-". We do not: such a file could
    # also be something else.
    if file_content.startswith(_PDF_START):
        return UploadedFileType.PDF
    if _is_heic_still_image(file_content):
        return UploadedFileType.HEIC
    return None


def _count_pdf_pages(file_content: bytes, file_position: int) -> int:
    try:
        return count_pages_of_allowed_pdf(file_content)
    except PdfNotAllowedError as error:
        raise InvalidPdfError(file_position) from error


def _is_heic_still_image(file_content: bytes) -> bool:
    main_brand, all_brands = _read_brands(file_content)
    return (
        main_brand in _STILL_IMAGE_MAIN_BRANDS
        and not _HEIC_BRANDS.isdisjoint(all_brands)
        and _REFUSED_BRANDS.isdisjoint(all_brands)
    )


def _read_brands(file_content: bytes) -> tuple[bytes, frozenset[bytes]]:
    # No box of the right form at the start gives no brands.
    no_brands = (b"", frozenset[bytes]())
    if file_content[4:8] != _FILE_TYPE_BOX_WORD:
        return no_brands

    # The size must fit the file, and the brands must fill the box exactly.
    # The special sizes 0 and 1 of the format are too small and so refused.
    box_size = int.from_bytes(file_content[:4], "big")
    largest_box_size = min(len(file_content), _LARGEST_FILE_TYPE_BOX_BYTES)
    if (
        not _SMALLEST_FILE_TYPE_BOX_BYTES <= box_size <= largest_box_size
        or box_size % _BRAND_LENGTH != 0
    ):
        return no_brands

    # Bytes 12 to 15 are the version and no brand.
    main_brand = file_content[8:12]
    other_brands = (
        file_content[start : start + _BRAND_LENGTH]
        for start in range(16, box_size, _BRAND_LENGTH)
    )
    return main_brand, frozenset({main_brand, *other_brands})
