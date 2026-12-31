"""Task tests: index knowledge sources of all types (T-184 to T-186).

The real task runs in the runtime of a worker on the TestDB. The parts outside
of the database are fakes (`tests/support/knowledge_ingestion.py`).
"""

import asyncio
import logging
from datetime import timedelta
from functools import partial
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import (
    BackgroundWorkStoppedError,
    WorkStopReason,
    do_background_work,
)
from app.features.knowledge import (
    document_reading,
    ingestion_service,
    repository,
    tasks,
)
from app.features.knowledge.constants import (
    RECRAWL_INTERVAL_DEFAULT_DAYS,
    RECRAWL_INTERVAL_SETTING_KEY,
)
from app.features.knowledge.models import (
    ApplicationSetting,
    KnowledgeChunk,
    KnowledgeSource,
)
from app.features.transactions.models import TokenUsage
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawlFailureReason,
    SkippedLinkedPdf,
    create_crawl_error,
)
from app.integrations.embeddings.base import (
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider, count_fake_tokens
from app.integrations.malware_scanner.base import MalwareScanResult
from tests.support.error_reports import run_error_reports
from tests.support.knowledge_ingestion import (
    FAKE_MODEL_NAME,
    FAKE_PROVIDER_NAME,
    FIRST_PDF_ADDRESS,
    INDEXING_TIME,
    PAGE_ADDRESS,
    SECOND_PDF_ADDRESS,
    IngestionWorld,
    SavedIndexing,
    Step,
    add_source,
    build_pdf,
    change_source_columns,
    crawl_html,
    crawl_pdf,
    install_ingestion_world,
    make_source_wait_again,
    read_indexing,
    run_indexing,
)
from tests.support.pdf_text_samples import build_text_pdf
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("knowledge")]

INGESTION_STORY = "RAG §4"
TASK_STORY = "ARCHITECTURE §7.3"
SCAN_STORY = "SECURITY §8"

PAGE_TEXT = "Der Antrag ist kostenlos."
FIRST_PDF_TEXT = "Die Frist ist ein Monat."
SECOND_PDF_TEXT = "Bitte bringen Sie den Ausweis mit."
NOT_A_READABLE_PDF = b"%PDF-1.7\nbroken"


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> IngestionWorld:
    """Give the fakes around the real task, on the empty TestDB."""
    return install_ingestion_world(monkeypatch, worker_runtime_on_test_database)


def _read_texts(saved: SavedIndexing) -> list[tuple[str | None, str]]:
    return [(chunk.document_url, chunk.content) for chunk in saved.chunks]


def _read_requests(world: IngestionWorld) -> list[EmbeddingRequest]:
    return world.provider.received_requests


def _count_sent_tokens(world: IngestionWorld) -> int:
    return sum(
        count_fake_tokens(text)
        for request in _read_requests(world)
        for text in request.texts
    )


async def _delete_source(world: IngestionWorld, knowledge_source_id: UUID) -> None:
    async def delete_row(session: AsyncSession) -> None:
        await session.execute(
            delete(KnowledgeSource).where(KnowledgeSource.id == knowledge_source_id)
        )

    await use_own_session(world.database_url, delete_row)


def _set_crawl(
    world: IngestionWorld, *results: CrawledDocument | SkippedLinkedPdf
) -> None:
    world.crawl_results[PAGE_ADDRESS] = results


# Good sources of each type.


def test_index_source_saves_everything_for_a_text(world: IngestionWorld) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: two paragraphs that are too long for one chunk.
    paragraphs = [f"{word} " * 30 + "Ende." for word in ("Antrag", "Bescheid")]
    source_id = add_source(world, "text", text_content="\n\n".join(paragraphs))

    # Act
    assert run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("indexed", None)
    assert [chunk.chunk_position for chunk in saved.chunks] == [0, 1]
    assert [chunk.content for chunk in saved.chunks] == paragraphs
    assert {chunk.document_url for chunk in saved.chunks} == {None}
    assert {chunk.authority_id for chunk in saved.chunks} == {saved.source.authority_id}
    assert saved.source.content_hash is not None
    assert saved.source.last_indexed_at == INDEXING_TIME
    assert saved.source.next_crawl_at is None
    assert saved.counts == (None, None, None)
    assert saved.input_tokens == [_count_sent_tokens(world)]


def test_index_source_records_the_tokens_as_knowledge_ingestion(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange
    source_id = add_source(world, "text", text_content=PAGE_TEXT)

    # Act
    run_indexing(source_id)

    # Assert
    async def read_usage(session: AsyncSession) -> TokenUsage:
        return (await session.scalars(select(TokenUsage))).one()

    usage = asyncio.run(use_own_session(world.database_url, read_usage))
    assert usage.operation_type == "knowledge_ingestion"
    assert usage.knowledge_source_id == source_id
    assert (usage.provider_name, usage.model_name) == (
        FAKE_PROVIDER_NAME,
        FAKE_MODEL_NAME,
    )
    assert (usage.input_tokens, usage.output_tokens) == (_count_sent_tokens(world), 0)
    assert (usage.used_fallback, usage.prompt_version) == (False, None)


def test_index_source_saves_pages_and_counts_for_a_pdf(
    world: IngestionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: the second of three pages has no text.
    file_content = build_pdf(FIRST_PDF_TEXT, None, SECOND_PDF_TEXT)
    source_id = add_source(world, "pdf", file_content=file_content)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        assert run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == ("indexed", None)
    assert saved.counts == (3, 1, None)
    assert saved.chunks[0].page_number == 1
    assert world.unscanned_reads == []
    [record] = caplog.records
    assert vars(record).get("page_count") == 3
    assert vars(record).get("empty_page_count") == 1
    assert vars(record).get("knowledge_source_id") == source_id


def test_index_source_saves_the_page_and_its_linked_pdfs(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange
    _set_crawl(
        world,
        crawl_html(PAGE_TEXT),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(FIRST_PDF_TEXT, None)),
        crawl_pdf(SECOND_PDF_ADDRESS, build_pdf(SECOND_PDF_TEXT)),
    )
    source_id = add_source(world, "url")

    # Act
    assert run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("indexed", None)
    assert _read_texts(saved) == [
        (PAGE_ADDRESS, PAGE_TEXT),
        (FIRST_PDF_ADDRESS, FIRST_PDF_TEXT),
        (SECOND_PDF_ADDRESS, SECOND_PDF_TEXT),
    ]
    assert [chunk.page_number for chunk in saved.chunks] == [None, 1, 1]
    assert saved.counts == (3, 1, 0)
    assert saved.source.next_crawl_at == INDEXING_TIME + timedelta(
        days=RECRAWL_INTERVAL_DEFAULT_DAYS
    )
    assert world.unscanned_reads == []
    assert len(world.read_files) == 3


# Scan before read, and files that cannot be used.


@pytest.mark.parametrize(
    ("scan_result", "expected_code"),
    [
        (MalwareScanResult.INFECTED, "malware_detected"),
        (MalwareScanResult.NOT_FULLY_SCANNED, "pdf_not_readable"),
    ],
)
def test_index_source_never_reads_a_pdf_without_a_clean_scan(
    world: IngestionWorld, scan_result: MalwareScanResult, expected_code: str
) -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange
    file_content = build_pdf(FIRST_PDF_TEXT)
    world.scanner.results[file_content] = scan_result
    source_id = add_source(world, "pdf", file_content=file_content)

    # Act
    assert not run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == ("failed", expected_code)
    assert saved.chunks == []
    assert world.read_files == []


@pytest.mark.parametrize(
    ("scan_result", "expected_code"),
    [
        (MalwareScanResult.INFECTED, "malware_detected"),
        (MalwareScanResult.NOT_FULLY_SCANNED, "fetch_failed"),
    ],
)
def test_index_source_never_reads_a_web_page_without_a_clean_scan(
    world: IngestionWorld, scan_result: MalwareScanResult, expected_code: str
) -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange
    page = crawl_html(PAGE_TEXT)
    world.scanner.results[page.content] = scan_result
    _set_crawl(world, page, crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(FIRST_PDF_TEXT)))
    source_id = add_source(world, "url")

    # Act
    assert not run_indexing(source_id)

    # Assert
    assert read_indexing(world, source_id).status == ("failed", expected_code)
    assert world.read_files == []


@pytest.mark.parametrize(
    ("file_content", "expected_code"),
    [
        (NOT_A_READABLE_PDF, "pdf_not_readable"),
        (build_pdf("Eins", "Zwei", "Drei"), "pdf_not_readable"),
        (build_pdf(None), "no_text_layer"),
        (build_text_pdf([b"0 0 10 10 re f"]), "no_text_layer"),
    ],
    ids=["broken", "too_many_pages", "empty_page", "only_a_picture"],
)
def test_index_source_fails_with_its_code_for_an_unusable_pdf(
    world: IngestionWorld,
    monkeypatch: pytest.MonkeyPatch,
    file_content: bytes,
    expected_code: str,
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: three pages are already too many.
    monkeypatch.setattr(document_reading, "MAX_KNOWLEDGE_SOURCE_PDF_PAGES", 2)
    source_id = add_source(world, "pdf", file_content=file_content)

    # Act
    run_indexing(source_id)

    # Assert: one start only, because a new try gives the same.
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("failed", expected_code)
    assert saved.source.work_start_count == 1
    assert _read_requests(world) == []


@pytest.mark.parametrize("broken_part", ["scanner", "storage"])
def test_index_source_tries_again_when_scanner_or_storage_is_down(
    world: IngestionWorld, broken_part: str
) -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange
    source_id = add_source(world, "pdf", file_content=build_pdf(FIRST_PDF_TEXT))
    part = world.scanner if broken_part == "scanner" else world.storage
    part.is_unavailable = True

    # Act and assert: all four tries fail, and nobody reads the file.
    run_indexing(source_id)
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("failed", "internal_error")
    assert saved.source.work_start_count == 4
    assert world.read_files == []

    # Act and assert: later it works.
    part.is_unavailable = False
    make_source_wait_again(world, source_id)
    assert run_indexing(source_id)
    assert read_indexing(world, source_id).status == ("indexed", None)


def test_index_source_fails_once_when_its_file_is_lost(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the row is there, but the storage has no file.
    source_id = add_source(world, "pdf")

    # Act
    run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("failed", "pdf_not_readable")
    assert saved.source.work_start_count == 1


def test_index_source_ends_quietly_when_file_and_row_are_gone(
    world: IngestionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the admin deletes the source just before the download.
    source_id = add_source(world, "pdf")
    world.actions[Step.DOWNLOAD] = partial(_delete_source, world, source_id)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        assert run_indexing(source_id)

    # Assert
    assert read_indexing(world, source_id).status is None
    assert caplog.records == []


# Web pages.


@pytest.mark.parametrize(
    ("reason", "expected_code", "expected_start_count"),
    [
        (CrawlFailureReason.ROBOTS_DISALLOWED, "robots_disallowed", 1),
        (CrawlFailureReason.UNEXPECTED_STATUS, "fetch_failed", 1),
        (CrawlFailureReason.SERVER_NOT_AVAILABLE, "fetch_failed", 4),
    ],
)
def test_failed_new_crawl_keeps_the_old_chunks(
    world: IngestionWorld,
    reason: CrawlFailureReason,
    expected_code: str,
    expected_start_count: int,
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: the source is indexed, and then the page fails.
    _set_crawl(
        world,
        crawl_html(PAGE_TEXT),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(FIRST_PDF_TEXT, None)),
    )
    source_id = add_source(world, "url")
    run_indexing(source_id)
    before = read_indexing(world, source_id)
    world.crawl_results[PAGE_ADDRESS] = create_crawl_error(reason)
    make_source_wait_again(world, source_id)

    # Act
    run_indexing(source_id)

    # Assert: only the status changes. The counts still describe the chunks.
    after = read_indexing(world, source_id)
    assert before.source is not None
    assert after.source is not None
    assert after.status == ("failed", expected_code)
    assert after.source.work_start_count == expected_start_count
    assert [chunk.id for chunk in after.chunks] == [chunk.id for chunk in before.chunks]
    assert len(after.chunks) == 2
    assert after.counts == before.counts == (2, 1, 0)
    assert after.source.content_hash == before.source.content_hash


@pytest.mark.parametrize(
    "bad_result",
    [
        crawl_pdf(FIRST_PDF_ADDRESS, NOT_A_READABLE_PDF),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf("Eins", "Zwei", "Drei")),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(None)),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf("Infiziert.")),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf("Nicht ganz geprüft.")),
        crawl_pdf("http://amt.example.test/eins.pdf", build_pdf(FIRST_PDF_TEXT)),
        crawl_pdf("javascript:alert(1)", build_pdf(FIRST_PDF_TEXT)),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf("Antrag " * 40, "Bescheid " * 30)),
        SkippedLinkedPdf(
            address=FIRST_PDF_ADDRESS, reason=CrawlFailureReason.UNEXPECTED_STATUS
        ),
        SkippedLinkedPdf(
            address=FIRST_PDF_ADDRESS, reason=CrawlFailureReason.CONNECTION_FAILED
        ),
    ],
    ids=[
        "broken",
        "too_many_pages",
        "no_text",
        "infected",
        "not_fully_scanned",
        "no_https",
        "script_address",
        "too_many_chunks",
        "not_found",
        "never_fetched",
    ],
)
def test_bad_linked_pdf_is_skipped_and_counted(
    world: IngestionWorld,
    monkeypatch: pytest.MonkeyPatch,
    bad_result: CrawledDocument | SkippedLinkedPdf,
) -> None:
    allure.dynamic.story("MEMORY D-330")

    # Arrange: three pages are too many, and so are three chunks.
    monkeypatch.setattr(document_reading, "MAX_KNOWLEDGE_SOURCE_PDF_PAGES", 2)
    monkeypatch.setattr(ingestion_service, "MAX_CHUNKS_PER_SOURCE", 2)
    world.scanner.results = {
        build_pdf("Infiziert."): MalwareScanResult.INFECTED,
        build_pdf("Nicht ganz geprüft."): MalwareScanResult.NOT_FULLY_SCANNED,
    }
    good_pdf = crawl_pdf(SECOND_PDF_ADDRESS, build_pdf(SECOND_PDF_TEXT))
    _set_crawl(world, crawl_html(PAGE_TEXT), bad_result, good_pdf)
    source_id = add_source(world, "url")

    # Act
    assert run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == ("indexed", None)
    assert _read_texts(saved) == [
        (PAGE_ADDRESS, PAGE_TEXT),
        (SECOND_PDF_ADDRESS, SECOND_PDF_TEXT),
    ]
    assert saved.counts == (1, 0, 1)
    assert world.unscanned_reads == []


def test_linked_pdf_with_only_page_numbers_is_skipped(world: IngestionWorld) -> None:
    allure.dynamic.story("MEMORY D-330")

    # Arrange: the cleaning removes the page numbers, and nothing is left.
    _set_crawl(
        world,
        crawl_html(PAGE_TEXT),
        crawl_pdf(FIRST_PDF_ADDRESS, build_pdf("Seite 1", "Seite 2", "Seite 3")),
    )
    source_id = add_source(world, "url")

    # Act
    assert run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert _read_texts(saved) == [(PAGE_ADDRESS, PAGE_TEXT)]
    assert saved.counts == (None, None, 1)


def test_linked_pdf_keeps_its_chunks_after_a_short_failure(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: page and two PDFs are indexed.
    page = crawl_html(PAGE_TEXT)
    first_pdf = crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(FIRST_PDF_TEXT))
    second_pdf = crawl_pdf(SECOND_PDF_ADDRESS, build_pdf(SECOND_PDF_TEXT))
    _set_crawl(world, page, first_pdf, second_pdf)
    source_id = add_source(world, "url")
    run_indexing(source_id)
    first_crawl = read_indexing(world, source_id)

    # Act: the first PDF fails for a short time, the second one is gone.
    _set_crawl(
        world,
        page,
        SkippedLinkedPdf(
            address=FIRST_PDF_ADDRESS, reason=CrawlFailureReason.CONNECTION_FAILED
        ),
        SkippedLinkedPdf(
            address=SECOND_PDF_ADDRESS, reason=CrawlFailureReason.UNEXPECTED_STATUS
        ),
    )
    make_source_wait_again(world, source_id)
    run_indexing(source_id)

    # Assert: the old chunk stays with its id and position.
    second_crawl = read_indexing(world, source_id)
    assert _read_texts(second_crawl) == [
        (PAGE_ADDRESS, PAGE_TEXT),
        (FIRST_PDF_ADDRESS, FIRST_PDF_TEXT),
    ]
    assert second_crawl.chunks[1].id == first_crawl.chunks[1].id
    assert second_crawl.counts == (None, None, 2)

    # Act: the first PDF is back, with a new text.
    new_text = "Die Frist ist jetzt zwei Monate."
    _set_crawl(world, page, crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(new_text)))
    make_source_wait_again(world, source_id)
    run_indexing(source_id)

    # Assert
    third_crawl = read_indexing(world, source_id)
    assert _read_texts(third_crawl) == [
        (PAGE_ADDRESS, PAGE_TEXT),
        (FIRST_PDF_ADDRESS, new_text),
    ]
    assert third_crawl.counts == (1, 0, 0)


def test_page_without_text_is_indexed_when_its_pdf_keeps_chunks(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange
    first_pdf = crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(FIRST_PDF_TEXT))
    _set_crawl(world, crawl_html(PAGE_TEXT), first_pdf)
    source_id = add_source(world, "url")
    run_indexing(source_id)
    request_count = len(_read_requests(world))
    _set_crawl(
        world,
        crawl_html(""),
        SkippedLinkedPdf(
            address=FIRST_PDF_ADDRESS, reason=CrawlFailureReason.CONNECTION_FAILED
        ),
    )
    make_source_wait_again(world, source_id)

    # Act: nothing is left to embed.
    assert run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == ("indexed", None)
    assert _read_texts(saved) == [(FIRST_PDF_ADDRESS, FIRST_PDF_TEXT)]
    assert len(_read_requests(world)) == request_count


@pytest.mark.parametrize("page_text", [PAGE_TEXT, "Der Antrag kostet 10 Euro."])
def test_next_crawl_comes_from_the_setting_also_for_an_unchanged_page(
    world: IngestionWorld, page_text: str
) -> None:
    allure.dynamic.story("API_DESIGN §5.4")

    # Arrange: an indexed page, and then an admin saves 7 days.
    _set_crawl(world, crawl_html(PAGE_TEXT))
    source_id = add_source(world, "url")
    run_indexing(source_id)

    async def save_setting(session: AsyncSession) -> None:
        await session.execute(
            insert(ApplicationSetting).values(
                setting_key=RECRAWL_INTERVAL_SETTING_KEY, setting_value=7
            )
        )

    asyncio.run(use_own_session(world.database_url, save_setting))
    world.clock.move_forward(timedelta(days=30))
    _set_crawl(world, crawl_html(page_text))
    make_source_wait_again(world, source_id)

    # Act
    run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.source.last_indexed_at == INDEXING_TIME + timedelta(days=30)
    assert saved.source.next_crawl_at == INDEXING_TIME + timedelta(days=37)
    assert _read_texts(saved) == [(PAGE_ADDRESS, page_text)]


# The change check.


def test_unchanged_source_keeps_its_chunks_without_an_embedding_call(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: the second crawl gives the PDFs in another order, and also no
    # provider is needed.
    page = crawl_html(PAGE_TEXT)
    first_pdf = crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(FIRST_PDF_TEXT))
    second_pdf = crawl_pdf(SECOND_PDF_ADDRESS, build_pdf(SECOND_PDF_TEXT))
    _set_crawl(world, page, first_pdf, second_pdf)
    source_id = add_source(world, "url")
    run_indexing(source_id)
    before = read_indexing(world, source_id)
    _set_crawl(world, page, second_pdf, first_pdf)
    world.has_provider = False
    make_source_wait_again(world, source_id)

    # Act
    assert run_indexing(source_id)

    # Assert
    after = read_indexing(world, source_id)
    assert after.status == ("indexed", None)
    assert [chunk.id for chunk in after.chunks] == [chunk.id for chunk in before.chunks]
    assert after.input_tokens == before.input_tokens
    assert after.counts == (2, 0, 0)


def test_source_with_the_same_hash_is_embedded_when_it_has_no_chunks(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: the hash is saved, but somebody has deleted the chunks.
    source_id = add_source(world, "text", text_content=PAGE_TEXT)
    run_indexing(source_id)

    async def delete_chunks(session: AsyncSession) -> None:
        await session.execute(delete(KnowledgeChunk))

    asyncio.run(use_own_session(world.database_url, delete_chunks))
    make_source_wait_again(world, source_id)

    # Act
    run_indexing(source_id)

    # Assert
    assert _read_texts(read_indexing(world, source_id)) == [(None, PAGE_TEXT)]


@pytest.mark.parametrize("source_type", ["text", "url"])
def test_source_without_any_chunk_fails_with_empty_content(
    world: IngestionWorld, source_type: str
) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange
    _set_crawl(world, crawl_html(""))
    text_content = "\u200b" if source_type == "text" else None
    source_id = add_source(world, source_type, text_content=text_content)

    # Act
    run_indexing(source_id)

    # Assert
    assert read_indexing(world, source_id).status == ("failed", "empty_content")


def test_empty_page_fails_when_its_pdf_was_never_read(world: IngestionWorld) -> None:
    allure.dynamic.story(INGESTION_STORY)

    # Arrange: the PDF fails for a short time, but it has no old chunks to keep.
    _set_crawl(
        world,
        crawl_html(""),
        SkippedLinkedPdf(
            address=FIRST_PDF_ADDRESS, reason=CrawlFailureReason.CONNECTION_FAILED
        ),
    )
    source_id = add_source(world, "url")

    # Act
    run_indexing(source_id)

    # Assert
    assert read_indexing(world, source_id).status == ("failed", "empty_content")


def test_source_with_too_much_text_makes_no_embedding_call(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: two chunks, but only one is allowed.
    monkeypatch.setattr(ingestion_service, "MAX_CHUNKS_PER_SOURCE", 1)
    text = "\n\n".join(f"{word} " * 30 for word in ("Antrag", "Bescheid"))
    source_id = add_source(world, "text", text_content=text)

    # Act
    run_indexing(source_id)

    # Assert
    assert read_indexing(world, source_id).status == ("failed", "embedding_failed")
    assert _read_requests(world) == []


# Changes and deletes while the task works.


@pytest.mark.parametrize("step", [Step.DOWNLOAD, Step.SCAN, Step.EMBED])
@pytest.mark.parametrize(
    ("new_values", "expected_status"),
    [
        (None, None),
        ({"indexing_status": "pending", "content_hash": None}, ("pending", None)),
        ({"title": "Neuer Titel"}, ("processing", None)),
        ({"storage_path": "other/file.pdf"}, ("processing", None)),
    ],
    ids=["deleted", "waits_again", "new_title", "new_file"],
)
def test_task_saves_nothing_when_the_source_changes_meanwhile(
    world: IngestionWorld,
    step: Step,
    new_values: dict[str, object] | None,
    expected_status: tuple[str, str | None] | None,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange
    source_id = add_source(world, "pdf", file_content=build_pdf(FIRST_PDF_TEXT))
    world.actions[step] = (
        partial(_delete_source, world, source_id)
        if new_values is None
        else partial(change_source_columns, world, source_id, **new_values)
    )

    # Act: this is no failure.
    assert run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == expected_status
    assert (saved.chunks, saved.input_tokens) == ([], [])


@pytest.mark.parametrize("problem", ["infected", "refused_embedding"])
def test_failure_of_old_content_never_reaches_the_new_content(
    world: IngestionWorld, problem: str
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the source gets a new file while the old file causes an error.
    file_content = build_pdf(FIRST_PDF_TEXT)
    source_id = add_source(world, "pdf", file_content=file_content)
    if problem == "infected":
        world.scanner.results[file_content] = MalwareScanResult.INFECTED
    else:
        world.provider = FakeEmbeddingProvider(
            [EmbeddingRequestRefusedError("invented problem")]
        )
    world.actions[Step.SCAN if problem == "infected" else Step.EMBED] = partial(
        change_source_columns,
        world,
        source_id,
        indexing_status="pending",
        storage_path=f"{uuid4()}/{uuid4()}",
    )

    # Act: the run ends quietly.
    assert run_indexing(source_id)

    # Assert
    assert read_indexing(world, source_id).status == ("pending", None)


@pytest.mark.parametrize("step", [Step.CRAWL, Step.SCAN, Step.EMBED])
def test_task_holds_no_row_lock_and_stops_a_second_run(
    world: IngestionWorld, step: Step
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange
    _set_crawl(world, crawl_html(PAGE_TEXT))
    source_id = add_source(world, "url")
    stop_reasons: list[WorkStopReason] = []

    async def lock_row(session: AsyncSession) -> None:
        # `nowait`: a lock of the task would raise an error here.
        await session.execute(
            select(KnowledgeSource.id)
            .where(KnowledgeSource.id == source_id)
            .with_for_update(nowait=True)
        )

    async def never_called(_session: AsyncSession, _work_id: UUID) -> None:
        raise AssertionError("The second run did the work.")

    async def start_second_run(session: AsyncSession) -> None:
        with pytest.raises(BackgroundWorkStoppedError) as raised:
            await do_background_work(
                session, tasks.KNOWLEDGE_SOURCE_INDEXING, source_id, never_called
            )
        stop_reasons.append(raised.value.reason)

    async def look_from_outside() -> None:
        await use_own_session(world.database_url, lock_row)
        await use_own_session(world.database_url, start_second_run)

    world.actions[step] = look_from_outside

    # Act
    assert run_indexing(source_id)

    # Assert
    assert stop_reasons == [WorkStopReason.OTHER_RUN]
    assert _read_texts(read_indexing(world, source_id)) == [(PAGE_ADDRESS, PAGE_TEXT)]


def test_second_message_after_the_end_does_nothing(world: IngestionWorld) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange
    source_id = add_source(world, "text", text_content=PAGE_TEXT)
    run_indexing(source_id)
    before = read_indexing(world, source_id)

    # Act
    assert run_indexing(source_id)

    # Assert
    after = read_indexing(world, source_id)
    assert after.status == ("indexed", None)
    assert [chunk.id for chunk in after.chunks] == [chunk.id for chunk in before.chunks]
    assert len(_read_requests(world)) == 1


def test_index_source_stops_when_the_row_is_unknown(world: IngestionWorld) -> None:
    allure.dynamic.story(TASK_STORY)

    # Act: the row can go away between the claim and the first read.
    with pytest.raises(BackgroundWorkStoppedError) as raised:
        asyncio.run(
            use_own_session(
                world.database_url,
                lambda session: ingestion_service.index_source(
                    session, uuid4(), tools=world.build_tools()
                ),
            )
        )

    # Assert
    assert raised.value.reason == WorkStopReason.ROW_DELETED


# Tokens.


def _add_source_with_two_batches(world: IngestionWorld) -> UUID:
    # 251 chunks: the provider takes at most 250 in one call.
    text = "\n\n".join(f"{'Antrag ' * 30}{number}." for number in range(251))
    return add_source(world, "text", text_content=text)


def test_failed_source_records_the_tokens_of_its_paid_batches(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the first call is paid, and the second one is refused.
    world.provider = FakeEmbeddingProvider(
        [None, EmbeddingRequestRefusedError("invented problem")]
    )
    source_id = _add_source_with_two_batches(world)

    # Act
    run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == ("failed", "embedding_failed")
    assert saved.chunks == []
    first_request = _read_requests(world)[0]
    assert saved.input_tokens == [
        sum(count_fake_tokens(text) for text in first_request.texts)
    ]
    # The refused call gave no count.
    assert saved.are_counts_complete == [False]


def test_failed_source_records_a_call_that_gave_no_count(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange
    world.provider = FakeEmbeddingProvider(
        [EmbeddingRequestRefusedError("invented problem")]
    )
    source_id = add_source(world, "text", text_content=PAGE_TEXT)

    # Act
    run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == ("failed", "embedding_failed")
    # Nobody knows whether this call was free, so the row says it.
    assert (saved.input_tokens, saved.are_counts_complete) == ([0], [False])


def test_failed_source_records_no_tokens_when_no_call_was_made(
    world: IngestionWorld,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: our own code breaks before the first call to the provider.
    async def fail(*_arguments: object, **_options: object) -> None:
        raise ValueError("invented problem")

    monkeypatch.setattr(ingestion_service, "embed_chunks", fail)
    source_id = add_source(world, "text", text_content=PAGE_TEXT)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        run_indexing(source_id)

    # Assert: no row and no log line, because nothing can have cost money.
    saved = read_indexing(world, source_id)
    assert saved.status == ("failed", "internal_error")
    assert saved.input_tokens == []
    assert not any("input_tokens" in vars(record) for record in caplog.records)


def test_retry_after_a_temporary_error_records_only_its_own_tokens(
    world: IngestionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the second call fails twice, so the task starts again.
    world.provider = FakeEmbeddingProvider(
        [None, *[EmbeddingProviderUnavailableError("invented problem")] * 2]
    )
    source_id = _add_source_with_two_batches(world)

    # Act
    with caplog.at_level(logging.WARNING, logger="app"):
        assert run_indexing(source_id)

    # Assert: the tokens of the first run are only in the log.
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("indexed", None)
    assert saved.source.work_start_count == 2
    assert len(saved.chunks) == 251
    requests = _read_requests(world)
    lost_tokens = sum(count_fake_tokens(text) for text in requests[0].texts)
    assert saved.input_tokens == [
        sum(
            count_fake_tokens(text)
            for request in requests[-2:]
            for text in request.texts
        )
    ]
    assert [
        vars(record).get("input_tokens")
        for record in caplog.records
        if "input_tokens" in vars(record)
    ] == [lost_tokens]


def test_source_records_the_tokens_when_the_save_fails(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the vectors are paid, and then the save breaks.
    async def fail(*_arguments: object, **_options: object) -> None:
        raise ValueError("invented problem")

    monkeypatch.setattr(repository, "add_chunks", fail)
    source_id = add_source(world, "text", text_content=PAGE_TEXT)

    # Act
    run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.status == ("failed", "internal_error")
    assert saved.input_tokens == [_count_sent_tokens(world)]


def test_embeddings_over_the_time_limit_are_not_tried_again(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the first call is paid, and the second one never ends.
    class SlowProvider(FakeEmbeddingProvider):
        async def embed_texts(
            self, request: EmbeddingRequest, model_name: str
        ) -> EmbeddingResult:
            result = await super().embed_texts(request, model_name)
            if len(self.received_requests) > 1:
                await asyncio.Event().wait()
            return result

    world.provider = SlowProvider()
    monkeypatch.setattr(ingestion_service, "MAX_EMBEDDING_SECONDS", 2.0)
    source_id = _add_source_with_two_batches(world)

    # Act
    run_indexing(source_id)

    # Assert
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("failed", "embedding_failed")
    assert saved.source.work_start_count == 1
    assert len(saved.input_tokens) == 1


# The provider from the settings.


def test_source_fails_and_the_log_names_the_setting_without_a_provider(
    world: IngestionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("RAG §11")

    # Arrange
    world.has_provider = False
    source_id = add_source(world, "text", text_content=PAGE_TEXT)

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        run_indexing(source_id)

    # Assert
    assert read_indexing(world, source_id).status == ("failed", "embedding_failed")
    setting_problems = [
        vars(record).get("setting_problem")
        for record in caplog.records
        if "setting_problem" in vars(record)
    ]
    assert setting_problems == ["Missing settings: LLM_PROVIDER."]


def test_source_without_a_provider_gives_exactly_one_error_report(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    world.has_provider = False
    source_id = add_source(world, "text", text_content=PAGE_TEXT)

    # Act: the service writes an `ERROR` line, and the end of the task another.
    with run_error_reports("worker") as transport:
        run_indexing(source_id)

    # Assert
    messages = [event["logentry"]["message"] for event in transport.read_events()]
    assert messages == ["No embedding model for a knowledge source"]


def test_two_errors_of_one_indexing_give_two_error_reports(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange: the source has no provider, and then its failure is not saved.
    async def fail_to_save(*_arguments: object, **_options: object) -> None:
        raise LookupError("Invented problem")

    world.has_provider = False
    source_id = add_source(world, "text", text_content=PAGE_TEXT)
    monkeypatch.setattr(tasks, "finish_failed_source", fail_to_save)

    # Act
    with run_error_reports("worker") as transport:
        run_indexing(source_id)

    # Assert
    messages = [event["logentry"]["message"] for event in transport.read_events()]
    assert messages == [
        "No embedding model for a knowledge source",
        "The failure of a background task could not be saved",
    ]


def _run_and_read_final_line(
    source_id: UUID, caplog: pytest.LogCaptureFixture
) -> tuple[logging.LogRecord, list[str]]:
    """Run the indexing and give its final log line and the sent reports."""
    with (
        caplog.at_level(logging.INFO, logger="app"),
        run_error_reports("worker") as transport,
    ):
        run_indexing(source_id)
    [record] = [
        record
        for record in caplog.records
        if record.getMessage() == "A background task failed finally"
    ]
    messages = [event["logentry"]["message"] for event in transport.read_events()]
    return record, messages


@pytest.mark.parametrize(
    ("status_code", "expected_level", "expected_reports"),
    [
        (404, "WARNING", []),
        (410, "WARNING", []),
        # The site refuses our crawler: a person must look at it.
        (403, "ERROR", ["A background task failed finally"]),
    ],
)
def test_only_a_page_that_is_gone_is_an_expected_failure(
    world: IngestionWorld,
    caplog: pytest.LogCaptureFixture,
    status_code: int,
    expected_level: str,
    expected_reports: list[str],
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    world.crawl_results[PAGE_ADDRESS] = create_crawl_error(
        CrawlFailureReason.UNEXPECTED_STATUS, status_code
    )
    source_id = add_source(world, "url")

    # Act
    record, messages = _run_and_read_final_line(source_id, caplog)

    # Assert: the saved state and the fields are the same for each level.
    assert read_indexing(world, source_id).status == ("failed", "fetch_failed")
    assert vars(record).get("error_code") == "fetch_failed"
    assert vars(record).get("work_id") == source_id
    assert "amt.example.test" not in str(vars(record))
    assert record.levelname == expected_level
    assert messages == expected_reports


@pytest.mark.parametrize(
    ("file_content", "error_code", "expected_level", "expected_reports"),
    [
        (NOT_A_READABLE_PDF, "pdf_not_readable", "WARNING", []),
        (
            build_pdf(None),
            "no_text_layer",
            "ERROR",
            ["A background task failed finally"],
        ),
    ],
    ids=["broken", "empty_page"],
)
def test_only_a_broken_pdf_is_an_expected_failure(
    world: IngestionWorld,
    caplog: pytest.LogCaptureFixture,
    file_content: bytes,
    error_code: str,
    expected_level: str,
    expected_reports: list[str],
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    source_id = add_source(world, "pdf", file_content=file_content)

    # Act
    record, messages = _run_and_read_final_line(source_id, caplog)

    # Assert
    assert read_indexing(world, source_id).status == ("failed", error_code)
    assert vars(record).get("error_code") == error_code
    assert record.levelname == expected_level
    assert messages == expected_reports


def test_missing_file_of_a_pdf_source_still_gives_one_error_report(
    world: IngestionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange: the row names a file that our storage does not have.
    source_id = add_source(world, "pdf", file_content=build_pdf(FIRST_PDF_TEXT))
    world.storage.files.clear()

    # Act
    record, messages = _run_and_read_final_line(source_id, caplog)

    # Assert: the source gets the code of a broken PDF, but this is our mistake.
    assert read_indexing(world, source_id).status == ("failed", "pdf_not_readable")
    assert record.levelname == "WARNING"
    assert messages == ["The file of a knowledge source is missing in the storage"]


# Logs.


def test_log_lines_hold_no_text_and_no_address(
    world: IngestionWorld, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("RULES §8")

    # Arrange: a short page and a broken PDF give a warning each.
    _set_crawl(
        world,
        crawl_html(PAGE_TEXT),
        crawl_pdf(FIRST_PDF_ADDRESS, NOT_A_READABLE_PDF),
    )
    source_id = add_source(world, "url")

    # Act
    with caplog.at_level(logging.INFO, logger="app"):
        run_indexing(source_id)

    # Assert
    records = [vars(record) for record in caplog.records]
    assert [
        (record["msg"], record.get("has_main_part"), record.get("error_code"))
        for record in records
        if record["name"].startswith("app.")
    ] == [
        ("A web page of a knowledge source gave little text", True, None),
        ("A linked PDF of a knowledge source was skipped", None, "pdf_not_readable"),
    ]
    all_values = " ".join(str(value) for record in records for value in record.values())
    assert PAGE_TEXT not in all_values
    assert "amt.example.test" not in all_values
