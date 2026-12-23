"""The buckets of the file storage and their rules (SECURITY §7).

A bucket is a named place for files. The names are the same in every
environment, so they are an enum and not settings (MEMORY D-212).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

BYTES_PER_MEBIBYTE: Final = 1024 * 1024

# An encrypted file is only random-looking bytes, so its real type is hidden.
ENCRYPTED_FILE_CONTENT_TYPE: Final = "application/octet-stream"
PDF_CONTENT_TYPE: Final = "application/pdf"


class StorageBucket(StrEnum):
    """The four private buckets (SECURITY §7)."""

    # Pages of uploaded letters, encrypted.
    LETTERS = "letters"
    # PDFs of German replies, encrypted.
    REPLIES = "replies"
    # PDFs of public official documents, stored as they are.
    SOURCES = "sources"
    # ZIP files with all data of one user, encrypted.
    EXPORTS = "exports"


@dataclass(frozen=True)
class StorageBucketRules:
    """What the storage accepts in one bucket.

    Attributes:
        max_file_bytes: The largest stored file. An encrypted file is a few
            bytes larger than the original.
        content_type: The one content type that the bucket accepts.
    """

    max_file_bytes: int
    content_type: str


# The same values as in `supabase/config.toml`; a test compares them. A letter
# page has at most 10 MB (SECURITY §8), and encryption adds some bytes. The
# other buckets have the general limit of the storage.
STORAGE_BUCKET_RULES: Final[Mapping[StorageBucket, StorageBucketRules]] = (
    MappingProxyType(
        {
            StorageBucket.LETTERS: StorageBucketRules(
                max_file_bytes=11 * BYTES_PER_MEBIBYTE,
                content_type=ENCRYPTED_FILE_CONTENT_TYPE,
            ),
            StorageBucket.REPLIES: StorageBucketRules(
                max_file_bytes=50 * BYTES_PER_MEBIBYTE,
                content_type=ENCRYPTED_FILE_CONTENT_TYPE,
            ),
            StorageBucket.SOURCES: StorageBucketRules(
                max_file_bytes=50 * BYTES_PER_MEBIBYTE,
                content_type=PDF_CONTENT_TYPE,
            ),
            StorageBucket.EXPORTS: StorageBucketRules(
                max_file_bytes=50 * BYTES_PER_MEBIBYTE,
                content_type=ENCRYPTED_FILE_CONTENT_TYPE,
            ),
        }
    )
)
