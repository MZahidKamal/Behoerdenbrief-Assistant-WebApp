"""Unit tests: read one document and build the hash of a source (RAG §4)."""

import contextlib
import gc
import logging
import weakref
from uuid import uuid4

import allure
import pytest

from app.features.knowledge import document_reading
from app.features.knowledge.document_reading import (
    DocumentNotUsableError,
    ReadDocument,
    build_content_hash,
    read_html_document,
    read_pdf_document,
    read_text_document,
)
from app.features.knowledge.pdf_extraction import PdfNotReadableError
from app.features.knowledge.text_chunking import ChunkSizes
from tests.support.knowledge_ingestion import build_html, build_pdf

pytestmark = [allure.feature("knowledge")]

HASH_STORY = "RAG §4"
WARNING_STORY = "MEMORY D-078"

SIZES = ChunkSizes(target_tokens=50, max_tokens=80, overlap_tokens=0)
SOURCE_ID = uuid4()
ADDRESS = "https://amt.example.test/hilfe"
LONG_TEXT = "Der Antrag ist kostenlos. " * 40


def _build_document(address: str | None, digest: bytes) -> ReadDocument:
    return ReadDocument(address=address, text_digest=digest, chunks=())


# The hash.


def test_content_hash_is_the_same_for_another_order_of_documents() -> None:
    allure.dynamic.story(HASH_STORY)
    first = _build_document("https://a.example/", b"1")
    second = _build_document("https://b.example/", b"2")

    assert build_content_hash([first, second], ["https://c.example/", ADDRESS]) == (
        build_content_hash([second, first], [ADDRESS, "https://c.example/"])
    )


def test_content_hash_never_lets_two_documents_flow_together() -> None:
    allure.dynamic.story(HASH_STORY)

    # Arrange: put one after the other, all of them have the same bytes.
    content_hashes = {
        build_content_hash(documents, [])
        for documents in [
            [_build_document("a", b"bc")],
            [_build_document("ab", b"c")],
            [_build_document("a", b"b"), _build_document("c", b"")],
            [_build_document(None, b"abc")],
            [],
        ]
    }

    # Assert
    assert len(content_hashes) == 5
    assert all(len(content_hash) == 64 for content_hash in content_hashes)


def test_content_hash_changes_when_a_document_is_only_kept() -> None:
    allure.dynamic.story(HASH_STORY)
    page = _build_document(ADDRESS, b"1")
    linked_pdf = _build_document("https://a.example/a.pdf", b"2")

    # The PDF is there, it is kept after a short failure, or it is gone.
    content_hashes = {
        build_content_hash([page, linked_pdf], []),
        build_content_hash([page], ["https://a.example/a.pdf"]),
        build_content_hash([page], []),
    }

    assert len(content_hashes) == 3


def test_text_digest_changes_with_text_and_with_page_number() -> None:
    allure.dynamic.story(HASH_STORY)

    # Arrange: the same text on page 1, on page 2, and another text.
    digests = {
        read_pdf_document(
            build_pdf(*pages), SIZES, address=None, knowledge_source_id=SOURCE_ID
        ).text_digest
        for pages in [
            ("Der Antrag ist kostenlos.",),
            (None, "Der Antrag ist kostenlos."),
            ("Der Antrag kostet 10 Euro.",),
        ]
    }

    assert len(digests) == 3


# Text and web page.


def test_read_text_document_gives_chunks_without_address_and_pages() -> None:
    allure.dynamic.story(HASH_STORY)
    document = read_text_document("Der Antrag ist kostenlos.", SIZES)

    assert [chunk.content for chunk in document.chunks] == ["Der Antrag ist kostenlos."]
    assert document.address is None
    assert (document.page_count, document.empty_page_count) == (None, None)


def test_read_text_document_gives_no_chunk_for_an_empty_text() -> None:
    allure.dynamic.story(HASH_STORY)

    assert read_text_document("", SIZES).chunks == ()


def test_read_html_document_gives_only_characters_the_database_can_store() -> None:
    allure.dynamic.story(HASH_STORY)

    # Act: half of a character pair, and the character zero.
    document = read_html_document(
        build_html("Der &#xD800;Antrag&#0; ist &#xDFFF;da."),
        "utf-8",
        SIZES,
        address=ADDRESS,
        knowledge_source_id=SOURCE_ID,
    )

    # Assert
    [chunk] = document.chunks
    assert "\x00" not in chunk.content
    assert chunk.content.encode("utf-8")


@pytest.mark.parametrize(
    ("content", "expected_fields"),
    [
        (build_html(LONG_TEXT), None),
        (build_html("Kurz."), (1.0, 5, True)),
        (b"", (0.0, 0, False)),
        (
            f"<main><nav>{LONG_TEXT}</nav><p>{LONG_TEXT}</p></main>".encode(),
            # 40 sentences with 22 characters each; spaces do not count.
            (0.5, 880, True),
        ),
    ],
    ids=["good_page", "short_page", "empty_page", "small_share"],
)
def test_read_html_document_warns_when_it_keeps_little_text(
    caplog: pytest.LogCaptureFixture,
    content: bytes,
    expected_fields: tuple[float, int, bool] | None,
) -> None:
    allure.dynamic.story(WARNING_STORY)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        read_html_document(
            content, None, SIZES, address=ADDRESS, knowledge_source_id=SOURCE_ID
        )

    # Assert: the line has only the id and numbers.
    assert [
        (
            vars(record).get("knowledge_source_id"),
            (
                vars(record).get("kept_text_share"),
                vars(record).get("character_count"),
                vars(record).get("has_main_part"),
            ),
        )
        for record in caplog.records
    ] == ([] if expected_fields is None else [(SOURCE_ID, expected_fields)])
    assert all(
        ADDRESS not in str(value) and "Antrag" not in str(value)
        for record in caplog.records
        for value in vars(record).values()
    )


# PDF.


def test_read_pdf_document_counts_pages_and_warns_about_empty_ones(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(WARNING_STORY)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        document = read_pdf_document(
            build_pdf(None, "Der Antrag ist kostenlos.", None),
            SIZES,
            address=ADDRESS,
            knowledge_source_id=SOURCE_ID,
        )

    # Assert
    assert (document.page_count, document.empty_page_count) == (3, 2)
    assert document.address == ADDRESS
    assert [chunk.page_number for chunk in document.chunks] == [2]
    [record] = caplog.records
    assert (
        vars(record).get("knowledge_source_id"),
        vars(record).get("page_count"),
        vars(record).get("empty_page_count"),
    ) == (SOURCE_ID, 3, 2)


def test_read_pdf_document_does_not_warn_when_every_page_has_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(WARNING_STORY)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        document = read_pdf_document(
            build_pdf("Eins.", "Zwei."),
            SIZES,
            address=None,
            knowledge_source_id=SOURCE_ID,
        )

    # Assert
    assert (document.page_count, document.empty_page_count) == (2, 0)
    assert caplog.records == []


@pytest.mark.parametrize(
    ("page_count", "is_allowed"),
    [(2, True), (3, False)],
)
def test_read_pdf_document_counts_the_pages_before_it_reads_them(
    monkeypatch: pytest.MonkeyPatch, page_count: int, is_allowed: bool
) -> None:
    allure.dynamic.story("SECURITY §8")

    # Arrange
    monkeypatch.setattr(document_reading, "MAX_KNOWLEDGE_SOURCE_PDF_PAGES", 2)
    read_files: list[bytes] = []

    def remember_file(file_content: bytes) -> list[str]:
        read_files.append(file_content)
        return ["Eins."]

    monkeypatch.setattr(document_reading, "extract_pdf_pages", remember_file)
    file_content = build_pdf(*["Eins."] * page_count)

    # Act and assert
    if is_allowed:
        read_pdf_document(
            file_content, SIZES, address=None, knowledge_source_id=SOURCE_ID
        )
    else:
        with pytest.raises(DocumentNotUsableError) as raised:
            read_pdf_document(
                file_content, SIZES, address=None, knowledge_source_id=SOURCE_ID
            )
        assert raised.value.code == "pdf_not_readable"
    assert read_files == ([file_content] if is_allowed else [])


@pytest.mark.parametrize(
    ("file_content", "expected_code"),
    [
        (b"", "pdf_not_readable"),
        (b"no pdf", "pdf_not_readable"),
        (build_pdf(None, None), "no_text_layer"),
    ],
)
def test_read_pdf_document_names_the_reason_without_the_inner_error(
    file_content: bytes, expected_code: str
) -> None:
    allure.dynamic.story("RULES §8")

    # Act
    with pytest.raises(DocumentNotUsableError) as raised:
        read_pdf_document(
            file_content, SIZES, address=None, knowledge_source_id=SOURCE_ID
        )

    # Assert
    assert raised.value.code == expected_code
    assert raised.value.__context__ is None


class _Reader:
    # Like the reader of pypdf: its objects point at each other.
    def __init__(self) -> None:
        self.reader = self


@pytest.mark.parametrize("is_readable", [True, False])
def test_read_pdf_document_frees_the_memory_of_its_reader(
    monkeypatch: pytest.MonkeyPatch, is_readable: bool
) -> None:
    allure.dynamic.story("SECURITY §8")
    readers: list[weakref.ref[_Reader]] = []

    def read_pages(_file_content: bytes) -> list[str]:
        # The variable stays in the frame, and an error holds the frame.
        reader = _Reader()
        readers.append(weakref.ref(reader))
        if not is_readable:
            raise PdfNotReadableError
        return ["Eins."]

    monkeypatch.setattr(document_reading, "extract_pdf_pages", read_pages)

    # Act: without the automatic collection, so the result is not luck.
    gc.disable()
    try:
        with contextlib.suppress(DocumentNotUsableError):
            read_pdf_document(
                build_pdf("Eins."), SIZES, address=None, knowledge_source_id=SOURCE_ID
            )
        living_readers = [reader() for reader in readers]
    finally:
        gc.enable()

    # Assert
    assert living_readers == [None]
