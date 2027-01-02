"""Task tests: keep the knowledge sources fresh (T-188, RAG §4, §6.1, §10).

The change of the embedding model, linked PDFs that are kept for weeks,
infected sources, and the hourly job for web pages. The tasks and the TestDB
are real, and the parts outside of them are fakes with a manual clock.
"""

import asyncio
from datetime import datetime, timedelta
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository, tasks
from app.features.knowledge.ingestion_service import finish_failed_source
from app.features.knowledge.models import KnowledgeSource
from app.features.knowledge.upkeep_service import restart_due_web_pages
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawlFailureReason,
    SkippedLinkedPdf,
    create_crawl_error,
)
from app.integrations.embeddings.base import EmbeddingRequestRefusedError
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.malware_scanner.base import MalwareScanResult
from tests.support.knowledge_ingestion import (
    FAKE_MODEL_NAME,
    FIRST_PDF_ADDRESS,
    INDEXING_TIME,
    PAGE_ADDRESS,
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
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("knowledge")]

MODEL_STORY = "RAG §6.1"
KEPT_DOCUMENT_STORY = "RAG §4"
SCAN_STORY = "SECURITY §8"
RECRAWL_STORY = "RAG §10"
TASK_STORY = "ARCHITECTURE §7.3"

PAGE_TEXT = "Der Antrag ist kostenlos."
PDF_TEXT = "Die Frist ist ein Monat."

FIRST_MODEL = f"fake/{FAKE_MODEL_NAME}"
SECOND_MODEL = "fake/second-model"

ONE_SECOND = timedelta(seconds=1)
ONE_HOUR = timedelta(hours=1)
ONE_DAY = timedelta(days=1)

SHORT_FAILURE = SkippedLinkedPdf(
    address=FIRST_PDF_ADDRESS, reason=CrawlFailureReason.CONNECTION_FAILED
)


@pytest.fixture
def world(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> IngestionWorld:
    """Give the fakes around the real tasks, on the empty TestDB."""
    return install_ingestion_world(monkeypatch, worker_runtime_on_test_database)


def _read_source(world: IngestionWorld, source_id: UUID) -> KnowledgeSource:
    source = read_indexing(world, source_id).source
    assert source is not None
    return source


def _read_addresses(saved: SavedIndexing) -> list[str | None]:
    return [chunk.document_url for chunk in saved.chunks]


def _index_again(world: IngestionWorld, source_id: UUID) -> SavedIndexing:
    make_source_wait_again(world, source_id)
    run_indexing(source_id)
    return read_indexing(world, source_id)


def _set_crawl(
    world: IngestionWorld, page_text: str, *linked: CrawledDocument | SkippedLinkedPdf
) -> None:
    world.crawl_results[PAGE_ADDRESS] = [crawl_html(page_text), *linked]


def _add_indexed_page_with_pdf(world: IngestionWorld) -> UUID:
    _set_crawl(
        world, PAGE_TEXT, crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(PDF_TEXT, None))
    )
    source_id = add_source(world, "url")
    assert run_indexing(source_id)
    return source_id


def _run_hourly_job(world: IngestionWorld) -> list[UUID]:
    # The sources whose tasks this run has sent, in their order.
    world.sent_source_ids.clear()
    tasks.recrawl_due_sources.apply(throw=True)
    return list(world.sent_source_ids)


# The embedding model.


def test_same_text_is_embedded_again_after_a_change_of_the_model(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(MODEL_STORY)

    # Arrange
    source_id = _add_indexed_page_with_pdf(world)
    before = read_indexing(world, source_id)
    assert _read_source(world, source_id).embedding_model == FIRST_MODEL
    world.model_name = "second-model"

    # Act
    after = _index_again(world, source_id)

    # Assert: the same text and hash, but every chunk is new.
    assert after.source is not None
    assert before.source is not None
    assert after.status == ("indexed", None)
    assert after.source.embedding_model == SECOND_MODEL
    assert after.source.content_hash == before.source.content_hash
    assert _read_addresses(after) == _read_addresses(before)
    assert {chunk.id for chunk in after.chunks}.isdisjoint(
        chunk.id for chunk in before.chunks
    )
    assert len(after.input_tokens) == 2


def test_source_without_a_model_name_is_embedded_again_only_once(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(MODEL_STORY)

    # Arrange: a source from the time before the column existed.
    source_id = add_source(world, "text", text_content=PAGE_TEXT)
    run_indexing(source_id)
    asyncio.run(change_source_columns(world, source_id, embedding_model=None))

    # Act
    second_run = _index_again(world, source_id)
    third_run = _index_again(world, source_id)

    # Assert
    assert _read_source(world, source_id).embedding_model == FIRST_MODEL
    assert len(second_run.input_tokens) == 2
    assert len(third_run.input_tokens) == 2


@pytest.mark.parametrize("page_text", [PAGE_TEXT, ""], ids=["unchanged", "only_kept"])
def test_unchanged_source_keeps_its_model_name_without_a_provider(
    world: IngestionWorld, page_text: str
) -> None:
    allure.dynamic.story(MODEL_STORY)

    # Arrange: nothing needs new vectors, also not a page whose text is gone.
    source_id = _add_indexed_page_with_pdf(world)
    if not page_text:
        _set_crawl(world, page_text, SHORT_FAILURE)
    world.has_provider = False

    # Act
    saved = _index_again(world, source_id)

    # Assert
    assert saved.source is not None
    assert saved.status == ("indexed", None)
    assert saved.source.embedding_model == FIRST_MODEL
    assert FIRST_PDF_ADDRESS in _read_addresses(saved)


def test_failed_pdf_is_not_kept_when_its_chunks_have_an_old_model(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(MODEL_STORY)

    # Arrange
    source_id = _add_indexed_page_with_pdf(world)
    _set_crawl(world, PAGE_TEXT, SHORT_FAILURE)
    world.model_name = "second-model"

    # Act
    saved = _index_again(world, source_id)

    # Assert: only the page is left, and all its vectors are new.
    assert saved.source is not None
    assert _read_addresses(saved) == [PAGE_ADDRESS]
    assert saved.source.embedding_model == SECOND_MODEL
    assert saved.source.documents_kept_since is None
    assert saved.counts == (None, None, 1)


# Linked PDFs that are kept.


@pytest.mark.parametrize(
    ("kept_time", "is_kept"),
    [(timedelta(days=30) - ONE_SECOND, True), (timedelta(days=30), False)],
    ids=["just_before", "exactly_30_days"],
)
def test_failed_pdf_is_kept_for_less_than_30_days(
    world: IngestionWorld, kept_time: timedelta, is_kept: bool
) -> None:
    allure.dynamic.story(KEPT_DOCUMENT_STORY)

    # Arrange: the first failure starts the time.
    source_id = _add_indexed_page_with_pdf(world)
    _set_crawl(world, PAGE_TEXT, SHORT_FAILURE)
    first_failure = _index_again(world, source_id)
    assert FIRST_PDF_ADDRESS in _read_addresses(first_failure)
    world.clock.move_forward(kept_time)

    # Act
    saved = _index_again(world, source_id)

    # Assert: it counts as skipped in both cases.
    assert saved.source is not None
    assert saved.status == ("indexed", None)
    assert (FIRST_PDF_ADDRESS in _read_addresses(saved)) is is_kept
    assert saved.source.documents_kept_since == (INDEXING_TIME if is_kept else None)
    assert saved.counts == (None, None, 1)


def test_kept_time_starts_once_and_ends_when_the_pdf_is_back(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(KEPT_DOCUMENT_STORY)

    # Arrange
    source_id = _add_indexed_page_with_pdf(world)
    assert _read_source(world, source_id).documents_kept_since is None
    _set_crawl(world, PAGE_TEXT, SHORT_FAILURE)

    # Act and assert: later failures and a new page text do not move the time.
    for page_text in (PAGE_TEXT, PAGE_TEXT, "Der Antrag kostet 10 Euro."):
        _set_crawl(world, page_text, SHORT_FAILURE)
        _index_again(world, source_id)
        assert _read_source(world, source_id).documents_kept_since == INDEXING_TIME
        world.clock.move_forward(timedelta(days=9))

    # Act and assert
    _set_crawl(world, PAGE_TEXT, crawl_pdf(FIRST_PDF_ADDRESS, build_pdf(PDF_TEXT)))
    _index_again(world, source_id)
    assert _read_source(world, source_id).documents_kept_since is None


@pytest.mark.parametrize("kept_days", [29, 30])
def test_page_without_text_loses_its_pdf_after_30_days(
    world: IngestionWorld, kept_days: int
) -> None:
    allure.dynamic.story(KEPT_DOCUMENT_STORY)

    # Arrange: the old chunks of the PDF are all that is left.
    source_id = _add_indexed_page_with_pdf(world)
    _set_crawl(world, "", SHORT_FAILURE)
    _index_again(world, source_id)
    world.clock.move_forward(timedelta(days=kept_days))

    # Act
    saved = _index_again(world, source_id)

    # Assert
    assert saved.source is not None
    if kept_days == 29:
        assert saved.status == ("indexed", None)
        assert _read_addresses(saved) == [FIRST_PDF_ADDRESS]
    else:
        assert saved.status == ("failed", "empty_content")
        assert saved.chunks == []
        assert saved.source.documents_kept_since is None


# Infected sources.


@pytest.mark.parametrize("source_type", ["pdf", "url"])
def test_infected_source_loses_everything_that_was_read_before(
    world: IngestionWorld, source_type: str
) -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange: the source was clean, and now the scanner knows better.
    file_content = build_pdf(PDF_TEXT)
    if source_type == "pdf":
        source_id = add_source(world, "pdf", file_content=file_content)
        run_indexing(source_id)
    else:
        source_id = _add_indexed_page_with_pdf(world)
        file_content = crawl_html(PAGE_TEXT).content
    assert read_indexing(world, source_id).chunks != []
    world.scanner.results[file_content] = MalwareScanResult.INFECTED

    # Act
    saved = _index_again(world, source_id)

    # Assert
    assert saved.source is not None
    assert saved.status == ("failed", "malware_detected")
    assert saved.chunks == []
    assert saved.source.content_hash is None
    assert saved.source.embedding_model is None
    assert saved.counts == (None, None, None)


def test_infected_source_stays_open_when_its_chunks_cannot_go(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange: the delete breaks in the transaction of the status.
    pdf_content = build_pdf(PDF_TEXT)
    source_id = add_source(world, "pdf", file_content=pdf_content)
    run_indexing(source_id)
    world.scanner.results[pdf_content] = MalwareScanResult.INFECTED

    async def fail(session: AsyncSession, knowledge_source: KnowledgeSource) -> None:
        raise ValueError("invented problem")

    monkeypatch.setattr(repository, "remove_all_content", fail)

    # Act
    saved = _index_again(world, source_id)

    # Assert: never `failed` with its chunks. The job for stuck work goes on.
    assert saved.status == ("processing", None)
    assert len(saved.chunks) == 1


@pytest.mark.parametrize("problem", ["scanner_is_down", "not_fully_scanned"])
def test_scan_without_an_answer_deletes_nothing(
    world: IngestionWorld, problem: str
) -> None:
    allure.dynamic.story(SCAN_STORY)

    # Arrange
    pdf_content = build_pdf(PDF_TEXT)
    source_id = add_source(world, "pdf", file_content=pdf_content)
    run_indexing(source_id)
    before = read_indexing(world, source_id)
    if problem == "scanner_is_down":
        world.scanner.is_unavailable = True
    else:
        world.scanner.results[pdf_content] = MalwareScanResult.NOT_FULLY_SCANNED

    # Act
    after = _index_again(world, source_id)

    # Assert
    assert before.source is not None
    assert after.source is not None
    assert after.source.indexing_status == "failed"
    assert after.source.error_code != "malware_detected"
    assert [chunk.id for chunk in after.chunks] == [chunk.id for chunk in before.chunks]
    assert after.source.content_hash == before.source.content_hash


# The next try after a failure.


@pytest.mark.parametrize(
    ("problem", "expected_code", "has_cost_money", "expected_days"),
    [
        ("page", "fetch_failed", False, 1),
        ("empty", "empty_content", False, 1),
        ("infected", "malware_detected", False, 1),
        ("scan", "internal_error", False, 1),
        ("save", "internal_error", True, 7),
        ("embedding", "embedding_failed", False, 7),
        ("setting", "embedding_failed", False, 7),
    ],
)
def test_failed_source_is_planned_again_by_its_error_code_and_cost(
    world: IngestionWorld,
    monkeypatch: pytest.MonkeyPatch,
    problem: str,
    expected_code: str,
    has_cost_money: bool,
    expected_days: int,
) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange: a broken save comes after the paid embeddings, a broken scan
    # before them.
    async def fail(*_arguments: object, **_options: object) -> None:
        raise ValueError("invented problem")

    if problem == "scan":
        world.actions[Step.SCAN] = fail
    if problem == "save":
        monkeypatch.setattr(repository, "add_chunks", fail)
    _set_crawl(world, "" if problem == "empty" else PAGE_TEXT)
    if problem == "page":
        world.crawl_results[PAGE_ADDRESS] = create_crawl_error(
            CrawlFailureReason.UNEXPECTED_STATUS
        )
    if problem == "infected":
        world.scanner.results[crawl_html(PAGE_TEXT).content] = (
            MalwareScanResult.INFECTED
        )
    if problem == "embedding":
        world.provider = FakeEmbeddingProvider(
            [EmbeddingRequestRefusedError("invented problem")]
        )
    world.has_provider = problem != "setting"
    source_id = add_source(world, "url")

    # Act
    run_indexing(source_id)

    # Assert
    source = _read_source(world, source_id)
    assert (source.indexing_status, source.error_code) == ("failed", expected_code)
    recorded_tokens = read_indexing(world, source_id).input_tokens
    assert (sum(recorded_tokens) > 0) == has_cost_money
    assert source.next_crawl_at == INDEXING_TIME + timedelta(days=expected_days)


@pytest.mark.parametrize("indexing_status", ["pending", "processing", "indexed"])
def test_failure_step_leaves_a_source_alone_that_has_not_failed(
    world: IngestionWorld, indexing_status: str
) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange: in the meantime, somebody has started the source again.
    source_id = _add_indexed_page_with_pdf(world)
    asyncio.run(
        change_source_columns(world, source_id, indexing_status=indexing_status)
    )
    before = read_indexing(world, source_id)

    async def finish(session: AsyncSession) -> None:
        await finish_failed_source(
            session, source_id, ValueError("invented problem"), now=INDEXING_TIME
        )

    # Act
    asyncio.run(use_own_session(world.database_url, finish))

    # Assert
    after = read_indexing(world, source_id)
    assert before.source is not None
    assert after.source is not None
    assert after.status == (indexing_status, None)
    assert after.source.next_crawl_at == before.source.next_crawl_at
    assert after.source.content_hash == before.source.content_hash
    assert [chunk.id for chunk in after.chunks] == [chunk.id for chunk in before.chunks]


def test_lost_connection_during_the_save_leads_to_a_new_try(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(TASK_STORY)

    # Arrange: the first save loses its connection, after the paid embeddings.
    real_add_chunks = repository.add_chunks
    save_count = 0

    async def lose_the_connection_once(
        database_session: AsyncSession,
        *,
        knowledge_source: KnowledgeSource,
        new_chunks: list[repository.NewKnowledgeChunk],
    ) -> None:
        nonlocal save_count
        save_count += 1
        if save_count == 1:
            await database_session.execute(
                text("SELECT pg_terminate_backend(pg_backend_pid())")
            )
        await real_add_chunks(
            database_session, knowledge_source=knowledge_source, new_chunks=new_chunks
        )

    monkeypatch.setattr(repository, "add_chunks", lose_the_connection_once)
    source_id = add_source(world, "text", text_content=PAGE_TEXT)

    # Act
    run_indexing(source_id)

    # Assert: the second start is good. It records only its own tokens.
    saved = read_indexing(world, source_id)
    assert saved.source is not None
    assert saved.status == ("indexed", None)
    assert saved.source.work_start_count == 2
    assert len(saved.chunks) == 1
    assert len(saved.input_tokens) == 1


# The hourly job.


@pytest.mark.parametrize(
    ("source_type", "indexing_status", "next_crawl_at", "changed_before", "is_due"),
    [
        ("url", "indexed", INDEXING_TIME, ONE_HOUR, True),
        ("url", "indexed", INDEXING_TIME + ONE_SECOND, ONE_DAY, False),
        ("url", "indexed", None, ONE_DAY, False),
        ("url", "failed", INDEXING_TIME, ONE_HOUR, True),
        ("url", "failed", INDEXING_TIME + ONE_SECOND, ONE_DAY, False),
        ("url", "failed", None, ONE_DAY, True),
        ("url", "failed", None, ONE_DAY - ONE_SECOND, False),
        ("url", "pending", INDEXING_TIME, ONE_DAY, False),
        ("url", "processing", INDEXING_TIME, ONE_DAY, False),
        ("text", "failed", None, ONE_DAY, False),
        ("pdf", "failed", None, ONE_DAY, False),
    ],
)
def test_hourly_job_takes_exactly_the_due_web_pages(
    world: IngestionWorld,
    source_type: str,
    indexing_status: str,
    next_crawl_at: datetime | None,
    changed_before: timedelta,
    is_due: bool,
) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange
    source_id = add_source(
        world,
        source_type,
        indexing_status=indexing_status,
        next_crawl_at=next_crawl_at,
        updated_at=INDEXING_TIME - changed_before,
    )

    # Act
    sent_source_ids = _run_hourly_job(world)

    # Assert
    assert sent_source_ids == ([source_id] if is_due else [])
    source = _read_source(world, source_id)
    assert source.indexing_status == ("pending" if is_due else indexing_status)
    assert source.next_crawl_at == (
        INDEXING_TIME + ONE_DAY if is_due else next_crawl_at
    )


def test_hourly_job_changes_only_the_status_values_of_a_page(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange: an indexed page that then failed.
    source_id = _add_indexed_page_with_pdf(world)
    world.crawl_results[PAGE_ADDRESS] = create_crawl_error(
        CrawlFailureReason.SERVER_NOT_AVAILABLE
    )
    before = _index_again(world, source_id)
    assert before.status == ("failed", "fetch_failed")
    world.clock.move_forward(ONE_DAY)

    # Act
    assert _run_hourly_job(world) == [source_id]

    # Assert
    after = read_indexing(world, source_id)
    assert before.source is not None
    assert after.source is not None
    assert after.status == ("pending", None)
    assert after.source.work_start_count == 0
    assert after.source.content_hash == before.source.content_hash
    assert after.source.embedding_model == FIRST_MODEL
    assert after.source.last_indexed_at == INDEXING_TIME
    assert after.counts == before.counts == (2, 1, 0)
    assert [chunk.id for chunk in after.chunks] == [chunk.id for chunk in before.chunks]


def test_hourly_job_takes_five_pages_and_the_oldest_first(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange: seven due pages in a mixed order. One failed page has no time:
    # it is due since one day after its last change.
    hours_due = [3, 7, 1, 5, 2, 6]
    ids_by_hours = {
        hours: add_source(
            world,
            "url",
            indexing_status="indexed",
            next_crawl_at=INDEXING_TIME - hours * ONE_HOUR,
        )
        for hours in hours_due
    }
    ids_by_hours[4] = add_source(
        world,
        "url",
        indexing_status="failed",
        updated_at=INDEXING_TIME - ONE_DAY - 4 * ONE_HOUR,
    )

    # Act
    first_run = _run_hourly_job(world)
    second_run = _run_hourly_job(world)

    # Assert
    assert first_run == [ids_by_hours[hours] for hours in (7, 6, 5, 4, 3)]
    assert second_run == [ids_by_hours[hours] for hours in (2, 1)]


@pytest.mark.parametrize(
    ("pause", "page_count"), [(ONE_HOUR, 1), (3 * ONE_DAY, 3)], ids=["hour", "days"]
)
def test_first_hourly_job_after_a_pause_takes_every_due_page(
    world: IngestionWorld, pause: timedelta, page_count: int
) -> None:
    allure.dynamic.story("MEMORY D-284")

    # Arrange: each page is due at another time after the last run.
    source_ids = [
        add_source(
            world,
            "url",
            indexing_status="indexed",
            next_crawl_at=INDEXING_TIME + due_after,
        )
        for due_after in (ONE_HOUR, ONE_DAY, 3 * ONE_DAY, 3 * ONE_DAY + ONE_SECOND)
    ]
    assert _run_hourly_job(world) == []

    # Act
    world.clock.move_forward(pause)
    first_run = _run_hourly_job(world)
    second_run = _run_hourly_job(world)

    # Assert
    assert first_run == source_ids[:page_count]
    assert second_run == []


def test_hourly_job_starts_no_loop_when_the_worker_always_dies(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange
    source_id = add_source(
        world, "url", indexing_status="indexed", next_crawl_at=INDEXING_TIME
    )
    send_count = 0

    # Act: three days. After too many starts, only the status changes: no
    # failure step plans the next try.
    for _ in range(72):
        send_count += len(_run_hourly_job(world))
        asyncio.run(
            change_source_columns(
                world,
                source_id,
                indexing_status="failed",
                error_code="internal_error",
            )
        )
        world.clock.move_forward(ONE_HOUR)

    # Assert
    assert send_count == 3


def test_hourly_job_sends_a_task_only_after_its_commit(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RULES §4.2")

    # Arrange: a very fast worker, which starts at the moment of the message.
    _set_crawl(world, PAGE_TEXT)
    source_id = add_source(
        world, "url", indexing_status="indexed", next_crawl_at=INDEXING_TIME
    )
    monkeypatch.setattr(
        tasks.index_knowledge_source,
        "delay",
        lambda work_id: run_indexing(UUID(work_id)),
    )

    # Act
    tasks.recrawl_due_sources.apply(throw=True)

    # Assert: a good run also plans the normal next crawl.
    source = _read_source(world, source_id)
    assert source.indexing_status == "indexed"
    assert source.next_crawl_at == INDEXING_TIME + timedelta(days=30)


def test_hourly_job_keeps_pages_waiting_when_the_queue_is_down(
    world: IngestionWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.9")

    # Arrange
    source_id = add_source(
        world, "url", indexing_status="indexed", next_crawl_at=INDEXING_TIME
    )

    def fail(work_id: str) -> None:
        raise ConnectionError("invented problem")

    monkeypatch.setattr(tasks.index_knowledge_source, "delay", fail)

    # Act
    with pytest.raises(ConnectionError):
        tasks.recrawl_due_sources.apply(throw=True)

    # Assert: the job for stuck work finds it.
    assert _read_source(world, source_id).indexing_status == "pending"


async def _run_second_job(world: IngestionWorld) -> list[UUID] | None:
    # The pages that a job takes while another transaction is open. `None`: it
    # has waited for the other one.
    async def run_job(session: AsyncSession) -> list[UUID]:
        return await restart_due_web_pages(session, now=INDEXING_TIME)

    try:
        async with asyncio.timeout(5):
            return await use_own_session(world.database_url, run_job)
    except TimeoutError:
        return None


def test_two_hourly_jobs_never_take_the_same_page(world: IngestionWorld) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange
    source_ids = {
        add_source(world, "url", indexing_status="indexed", next_crawl_at=INDEXING_TIME)
        for _ in range(7)
    }

    async def run_both_jobs(
        session: AsyncSession,
    ) -> tuple[list[UUID], list[UUID] | None]:
        first_ids = await restart_due_web_pages(session, now=INDEXING_TIME)
        return first_ids, await _run_second_job(world)

    # Act
    first_ids, second_ids = asyncio.run(
        use_own_session(world.database_url, run_both_jobs)
    )

    # Assert
    assert second_ids is not None
    assert (len(first_ids), len(second_ids)) == (5, 2)
    assert {*first_ids, *second_ids} == source_ids


def test_hourly_job_leaves_out_a_page_that_an_admin_holds(
    world: IngestionWorld,
) -> None:
    allure.dynamic.story(RECRAWL_STORY)

    # Arrange
    held_id, free_id = (
        add_source(world, "url", indexing_status="indexed", next_crawl_at=INDEXING_TIME)
        for _ in range(2)
    )

    async def run_job_during_the_change(session: AsyncSession) -> list[UUID] | None:
        source = await repository.get_source_by_id_for_update(session, held_id)
        assert source is not None
        await repository.restart_indexing(session, source)
        return await _run_second_job(world)

    # Act
    taken_ids = asyncio.run(
        use_own_session(world.database_url, run_job_during_the_change)
    )

    # Assert: the values of the admin stay, and a later job finds nothing.
    assert taken_ids == [free_id]
    assert _read_source(world, held_id).next_crawl_at == INDEXING_TIME
    assert _run_hourly_job(world) == []
