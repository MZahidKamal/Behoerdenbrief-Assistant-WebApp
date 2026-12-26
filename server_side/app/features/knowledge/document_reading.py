"""Turns one document of a source into chunks and a hash (RAG §4, steps 2 to 5).

Call these functions only with a file that the malware scan found clean
(SECURITY §8). They are synchronous and can take 30 seconds for a hostile
file, so the caller runs them in a thread, one document after the other.

A log line holds only the id of the source and numbers.
"""

import gc
import hashlib
import logging
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from app.core.pdf_checks import PdfNotAllowedError, count_pages_of_allowed_pdf
from app.features.knowledge.constants import (
    MAX_KNOWLEDGE_SOURCE_PDF_PAGES,
    KnowledgeSourceErrorCode,
)
from app.features.knowledge.html_extraction import (
    MIN_EXPECTED_CHARACTERS,
    MIN_EXPECTED_TEXT_SHARE,
    extract_html_page,
)
from app.features.knowledge.pdf_extraction import (
    PdfHasNoTextError,
    PdfNotReadableError,
    extract_pdf_pages,
)
from app.features.knowledge.plain_text_blocks import (
    build_blocks_from_pages,
    build_blocks_from_text,
)
from app.features.knowledge.text_blocks import TextBlock, build_whole_text
from app.features.knowledge.text_chunking import ChunkSizes, TextChunk, build_chunks
from app.features.knowledge.text_cleaning import clean_blocks, clean_pages, clean_text

logger = logging.getLogger(__name__)


class DocumentNotUsableError(Exception):
    """One document gives no chunks, and a second try would give the same.

    For the page or the file of a source, the whole source fails with this
    code. A linked PDF is only skipped (MEMORY D-330).

    Attributes:
        code: The error code that the source stores.

    Args:
        code: Why the document cannot be used.
    """

    def __init__(self, code: KnowledgeSourceErrorCode) -> None:
        super().__init__(f"A document of a knowledge source is not usable: {code}.")
        self.code = code


@dataclass(frozen=True, kw_only=True)
class ReadDocument:
    """One document that was read, ready for the embeddings.

    Attributes:
        address: The web address of the document. `None` for an uploaded file
            and for a text.
        text_digest: The SHA-256 of the whole text and of the page numbers.
        chunks: The chunks in reading order. Empty when there is no text.
        page_count: The pages of a PDF, or else `None`.
        empty_page_count: The pages of a PDF without any text, or else `None`.
    """

    address: str | None = field(repr=False)
    text_digest: bytes = field(repr=False)
    chunks: tuple[TextChunk, ...] = field(repr=False)
    page_count: int | None = None
    empty_page_count: int | None = None


def read_text_document(text: str, sizes: ChunkSizes) -> ReadDocument:
    """Read the text that an admin wrote.

    Args:
        text: The text of the source.
        sizes: The sizes of the chunks.

    Returns:
        The document.
    """
    blocks = build_blocks_from_text(clean_text(text))
    return _build_document(blocks, sizes, address=None)


def read_html_document(
    content: bytes,
    header_charset: str | None,
    sizes: ChunkSizes,
    *,
    address: str,
    knowledge_source_id: UUID,
) -> ReadDocument:
    """Read a web page, and warn when much of its text could be lost.

    Args:
        content: The page as the server sent it.
        header_charset: The charset of the `Content-Type` header.
        sizes: The sizes of the chunks.
        address: The web address of the page.
        knowledge_source_id: The source, for the log line.

    Returns:
        The document.
    """
    page = extract_html_page(content, header_charset)

    # No failure: the page can really be short, and without a main part the
    # menus count as visible text (MEMORY D-078).
    if (
        page.kept_text_share < MIN_EXPECTED_TEXT_SHARE
        or page.character_count < MIN_EXPECTED_CHARACTERS
    ):
        logger.warning(
            "A web page of a knowledge source gave little text",
            extra={
                "knowledge_source_id": knowledge_source_id,
                "kept_text_share": round(page.kept_text_share, 2),
                "character_count": page.character_count,
                "has_main_part": page.has_main_part,
            },
        )
    return _build_document(clean_blocks(page.blocks), sizes, address=address)


def read_pdf_document(
    file_content: bytes,
    sizes: ChunkSizes,
    *,
    address: str | None,
    knowledge_source_id: UUID,
) -> ReadDocument:
    """Check a PDF and read it, and warn about its pages without text.

    A crawled PDF gets here the same checks as an uploaded one.

    Args:
        file_content: The bytes of the PDF.
        sizes: The sizes of the chunks.
        address: The web address of the PDF, or `None` for an uploaded file.
        knowledge_source_id: The source, for the log line.

    Returns:
        The document with the number of its pages.

    Raises:
        DocumentNotUsableError: The PDF is refused, damaged or too long, or it
            has no text.
    """
    pages = _read_pages_or_error_code(file_content)

    # The objects of the PDF reader point at each other, so Python keeps them
    # until its next collection. A hostile file leaves up to 750 MB behind, and
    # a web page can link to ten of them (MEMORY D-330).
    gc.collect()
    if isinstance(pages, KnowledgeSourceErrorCode):
        raise DocumentNotUsableError(pages)

    # Count before the cleaning: it can empty a page that had only a header.
    empty_page_count = sum(not page.strip() for page in pages)
    if empty_page_count:
        logger.warning(
            "A PDF of a knowledge source has pages without text",
            extra={
                "knowledge_source_id": knowledge_source_id,
                "page_count": len(pages),
                "empty_page_count": empty_page_count,
            },
        )
    return _build_document(
        build_blocks_from_pages(clean_pages(pages)),
        sizes,
        address=address,
        page_count=len(pages),
        empty_page_count=empty_page_count,
    )


def build_content_hash(
    documents: Iterable[ReadDocument], kept_addresses: Collection[str]
) -> str:
    """Build the one hash over all documents of a source (RAG §4, step 4).

    The order is fixed, so the same documents always give the same hash. Each
    part is written with its length, so two documents never flow into each
    other. A PDF whose old chunks stay after a short failure is written with a
    mark and without a text. So the hash is another one when it comes back.

    Args:
        documents: The documents that were read now.
        kept_addresses: The addresses of the PDFs whose old chunks stay.

    Returns:
        The SHA-256 as 64 lowercase hexadecimal characters.
    """
    entries = [
        ((document.address or "").encode(), document.text_digest)
        for document in documents
    ]
    entries += [(address.encode(), b"kept") for address in kept_addresses]
    return _build_digest(part for entry in sorted(entries) for part in entry).hex()


def _read_pages_or_error_code(
    file_content: bytes,
) -> Sequence[str] | KnowledgeSourceErrorCode:
    # It returns the code and raises nothing, because an error would hold the
    # whole PDF reader in memory, and the caller wants to free it.
    try:
        page_count = count_pages_of_allowed_pdf(file_content)
        if page_count > MAX_KNOWLEDGE_SOURCE_PDF_PAGES:
            return KnowledgeSourceErrorCode.PDF_NOT_READABLE
        return extract_pdf_pages(file_content)
    except PdfNotAllowedError, PdfNotReadableError:
        return KnowledgeSourceErrorCode.PDF_NOT_READABLE
    except PdfHasNoTextError:
        return KnowledgeSourceErrorCode.NO_TEXT_LAYER


def _build_document(
    blocks: Sequence[TextBlock],
    sizes: ChunkSizes,
    *,
    address: str | None,
    page_count: int | None = None,
    empty_page_count: int | None = None,
) -> ReadDocument:
    chunks = tuple(build_chunks(blocks, sizes))

    # The whole text has no page numbers. Without them, a text that moved to
    # another page would keep chunks that name the wrong page.
    page_numbers = [str(chunk.page_number) for chunk in chunks]
    text_digest = _build_digest(
        part.encode() for part in (build_whole_text(blocks), *page_numbers)
    )
    return ReadDocument(
        address=address,
        text_digest=text_digest,
        chunks=chunks,
        page_count=page_count,
        empty_page_count=empty_page_count,
    )


def _build_digest(parts: Iterable[bytes]) -> bytes:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.digest()
