"""Check the size and the real type of an uploaded file (SECURITY §8).

A file name and the content type of a browser can say anything, so they are
never an input here. Only the first bytes of the file decide what it is.

This module is in `core/`, because letters and knowledge sources use the same
checks, and a feature must not use the inside of another feature. It talks to
no outside system, so it is no integration (ARCHITECTURE §5).

The functions are plain and synchronous: no database, no storage, no settings.
The caller runs them in a thread (RULES §4.3).
"""

from enum import StrEnum
from typing import Final

from app.core.exceptions import AppException
from app.core.request_size_limit import BYTES_PER_MEGABYTE

# The largest single file (SECURITY §8). MB means the same as in the limit of
# the whole request.
MAX_UPLOADED_FILE_BYTES: Final = 10 * BYTES_PER_MEGABYTE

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


class UploadedFileErrorCode(StrEnum):
    """The error codes of the upload checks (API_DESIGN §4.5)."""

    FILE_TOO_LARGE = "file_too_large"
    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"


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
