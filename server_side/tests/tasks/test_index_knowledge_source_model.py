"""Random task test: indexing compared with a simple model (T-184 to T-186).

Sources of all types get random contents. Errors, changes, deletes and second
runs happen at random steps. After every run, the saved rows must be exactly
what the simple model in this file says.
"""

import asyncio
import logging
import random
import string
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from functools import partial
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkStoppedError, do_background_work
from app.features.knowledge import embedding, repository, tasks
from app.features.knowledge.constants import RECRAWL_INTERVAL_DEFAULT_DAYS
from app.features.knowledge.ingestion_service import index_source
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource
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
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.malware_scanner.base import (
    MalwareScannerUnavailableError,
    MalwareScanResult,
)
from app.integrations.storage.base import StorageBucket, StorageUnavailableError
from tests.support.knowledge_ingestion import (
    IngestionWorld,
    Step,
    add_source,
    build_pdf,
    crawl_html,
    crawl_pdf,
    install_ingestion_world,
    run_indexing,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("knowledge")]

RUNS_FOR_EACH_SEED = 30
SOURCE_TYPES = ["text", "pdf", "url", "url"]
EMPTY_TEXT = "\u200b"

# Problems of a document. "short" ends soon, all others stay.
INFECTED = "infected"
BROKEN = "broken"
SHORT = "short"
GONE = "gone"


@dataclass(frozen=True)
class _Document:
    # `None` is a page without text. A web page and a text have one page.
    pages: tuple[str | None, ...]
    problem: str | None = None

    @property
    def words(self) -> list[str]:
        return " ".join(page or "" for page in self.pages).split()


@dataclass
class _Source:
    # The model of one source: what it is made of, and what must be saved.
    source_id: UUID
    source_type: str
    address: str | None
    documents: list[_Document] = field(default_factory=list)

    def build_link(self, position: int) -> str:
        return f"{self.address}-{position}.pdf"


@dataclass(frozen=True)
class _SavedSource:
    # The committed values of one source. `chunks` are id, address and text.
    status: str
    error_code: str | None
    content_hash: str | None
    counts: tuple[int | None, int | None, int | None]
    last_indexed_at: object
    next_crawl_at: object
    chunks: tuple[tuple[UUID, str | None, str], ...]

    def read_words(self) -> dict[str | None, list[str]]:
        words: dict[str | None, list[str]] = {}
        for _, address, content in self.chunks:
            words.setdefault(address, []).extend(content.split())
        return words


class _UnreliableProvider(FakeEmbeddingProvider):
    """Fails at random and counts what it was paid for."""

    def __init__(self, random_generator: random.Random) -> None:
        super().__init__()
        self._random_generator = random_generator
        self.unavailable_share = 0.0
        self.refused_share = 0.0
        self.paid_tokens = 0

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        result = await super().embed_texts(request, model_name)
        if self._random_generator.random() < self.unavailable_share:
            raise EmbeddingProviderUnavailableError("invented problem")
        if self._random_generator.random() < self.refused_share:
            raise EmbeddingRequestRefusedError("invented problem")
        self.paid_tokens += result.input_tokens
        return result


def _make_text(random_generator: random.Random) -> str:
    # Random words, so no two texts are equal and no line looks like a number.
    words = [
        "".join(random_generator.choices(string.ascii_lowercase, k=7))
        for _ in range(random_generator.choice([1, 5, 30, 60]))
    ]
    return " ".join(words) + "."


def _make_documents(
    random_generator: random.Random, source_type: str
) -> list[_Document]:
    def make_pages() -> tuple[str | None, ...]:
        return tuple(
            _make_text(random_generator) if random_generator.random() < 0.7 else None
            for _ in range(random_generator.randint(1, 3))
        )

    def choose_problem(problems: list[str]) -> str | None:
        return (
            random_generator.choice(problems)
            if random_generator.random() < 0.35
            else None
        )

    if source_type == "text":
        return [_Document((_make_text(random_generator),))]
    if source_type == "pdf":
        return [_Document(make_pages(), choose_problem([INFECTED, BROKEN, GONE]))]
    page_text = (
        _make_text(random_generator) if random_generator.random() < 0.8 else None
    )
    page_problem = choose_problem([INFECTED, SHORT, GONE])
    linked_pdfs = [
        _Document(make_pages(), choose_problem([INFECTED, BROKEN, SHORT, GONE]))
        for _ in range(random_generator.randint(0, 3))
    ]
    return [_Document((page_text,), page_problem), *linked_pdfs]


def _build_file(world: IngestionWorld, document: _Document) -> bytes:
    if document.problem == BROKEN:
        return b"%PDF-1.7\nbroken"
    file_content = build_pdf(*document.pages)
    if document.problem == INFECTED:
        # Its own bytes, so the same pages can be clean in another file.
        file_content += b"\n% infected"
        world.scanner.results[file_content] = MalwareScanResult.INFECTED
    return file_content


def _publish_web_page(world: IngestionWorld, source: _Source) -> None:
    # Give the crawler the page and the linked PDFs of the source.
    assert source.address is not None
    page, *linked_pdfs = source.documents
    if page.problem in {SHORT, GONE}:
        world.crawl_results[source.address] = create_crawl_error(
            CrawlFailureReason.CONNECTION_FAILED
            if page.problem == SHORT
            else CrawlFailureReason.UNEXPECTED_STATUS
        )
        return
    crawled_page = crawl_html(page.pages[0] or "", source.address)
    if page.problem == INFECTED:
        world.scanner.results[crawled_page.content] = MalwareScanResult.INFECTED
    else:
        world.scanner.results.pop(crawled_page.content, None)
    results: list[CrawledDocument | SkippedLinkedPdf] = [crawled_page]
    for position, linked_pdf in enumerate(linked_pdfs):
        link = source.build_link(position)
        if linked_pdf.problem in {SHORT, GONE}:
            reason = (
                CrawlFailureReason.CONNECTION_FAILED
                if linked_pdf.problem == SHORT
                else CrawlFailureReason.UNEXPECTED_STATUS
            )
            results.append(SkippedLinkedPdf(address=link, reason=reason))
        else:
            results.append(crawl_pdf(link, _build_file(world, linked_pdf)))
    world.crawl_results[source.address] = results


def _add_model_source(
    world: IngestionWorld, source_type: str, documents: list[_Document]
) -> _Source:
    address = (
        f"https://amt.example.test/{uuid4().hex}" if source_type == "url" else None
    )
    file_content = None
    column_values: dict[str, str] = {}
    if source_type == "text":
        column_values["text_content"] = documents[0].pages[0] or EMPTY_TEXT
    if source_type == "pdf" and documents[0].problem != GONE:
        file_content = _build_file(world, documents[0])
    if address is not None:
        column_values["source_url"] = address
    source_id = add_source(
        world, source_type, file_content=file_content, **column_values
    )
    source = _Source(source_id, source_type, address, documents)
    if source_type == "url":
        _publish_web_page(world, source)
    return source


async def _change_as_admin(
    world: IngestionWorld, source: _Source, new_documents: list[_Document]
) -> None:
    # The same two writes as the admin routes. The status goes away from
    # `processing` first, as after a restart by the job for stuck work.
    source.documents = new_documents
    changed_values: dict[str, str] = {"title": f"Titel {uuid4().hex}"}
    if source.source_type == "text":
        changed_values["text_content"] = new_documents[0].pages[0] or EMPTY_TEXT
    if source.source_type == "pdf":
        storage_path = f"{uuid4()}/{uuid4()}"
        changed_values["storage_path"] = storage_path
        if new_documents[0].problem != GONE:
            world.storage.files[StorageBucket.SOURCES, storage_path] = _build_file(
                world, new_documents[0]
            )
    if source.source_type == "url":
        _publish_web_page(world, source)

    async def change(session: AsyncSession) -> None:
        row = await repository.get_source_by_id_for_update(session, source.source_id)
        assert row is not None
        await repository.update_source_and_restart_indexing(
            session, knowledge_source=row, changed_values=changed_values
        )
        await repository.delete_chunks_of_source(session, source.source_id)

    await use_own_session(world.database_url, change)


async def _delete_row(world: IngestionWorld, source: _Source) -> None:
    async def delete_source(session: AsyncSession) -> None:
        await session.execute(
            delete(KnowledgeSource).where(KnowledgeSource.id == source.source_id)
        )

    await use_own_session(world.database_url, delete_source)


async def _start_second_run(world: IngestionWorld, source: _Source) -> None:
    async def run(session: AsyncSession) -> None:
        with pytest.raises(BackgroundWorkStoppedError):
            await do_background_work(
                session,
                tasks.KNOWLEDGE_SOURCE_INDEXING,
                source.source_id,
                partial(index_source, tools=world.build_tools()),
            )

    await use_own_session(world.database_url, run)


async def _fail_once(error: Exception) -> None:
    raise error


def _send_again(world: IngestionWorld, source: _Source) -> None:
    async def reset(session: AsyncSession) -> None:
        await session.execute(
            update(KnowledgeSource)
            .where(KnowledgeSource.id == source.source_id)
            .values(indexing_status="pending", error_code=None, work_start_count=0)
        )

    asyncio.run(use_own_session(world.database_url, reset))


def _read_all(world: IngestionWorld) -> tuple[dict[UUID, _SavedSource], int]:
    # All sources with their chunks, and the sum of all recorded tokens.
    async def read(session: AsyncSession) -> tuple[dict[UUID, _SavedSource], int]:
        chunks: dict[UUID, list[tuple[UUID, str | None, str]]] = {}
        for chunk in await session.scalars(
            select(KnowledgeChunk).order_by(KnowledgeChunk.chunk_position)
        ):
            chunks.setdefault(chunk.knowledge_source_id, []).append(
                (chunk.id, chunk.document_url, chunk.content)
            )
        saved_sources = {
            row.id: _SavedSource(
                status=row.indexing_status,
                error_code=row.error_code,
                content_hash=row.content_hash,
                counts=(
                    row.page_count,
                    row.empty_page_count,
                    row.skipped_document_count,
                ),
                last_indexed_at=row.last_indexed_at,
                next_crawl_at=row.next_crawl_at,
                chunks=tuple(chunks.get(row.id, [])),
            )
            for row in await session.scalars(select(KnowledgeSource))
        }
        tokens = await session.scalars(select(TokenUsage.input_tokens))
        return saved_sources, sum(tokens)

    return asyncio.run(use_own_session(world.database_url, read))


@dataclass(frozen=True)
class _Expectation:
    # What a run without any other problem must save. Either `error_code` is
    # set or the rest is.
    error_code: str | None = None
    words: dict[str | None, list[str]] = field(default_factory=dict)
    counts: tuple[int | None, int | None, int | None] = (None, None, None)
    kept_links: frozenset[str] = frozenset()


def _expect_single_document(source: _Source) -> _Expectation:
    [document] = source.documents
    if source.source_type == "text":
        words = [word for word in document.words if word != EMPTY_TEXT]
        if not words:
            return _Expectation(error_code="empty_content")
        return _Expectation(words={None: words})
    if document.problem == INFECTED:
        return _Expectation(error_code="malware_detected")
    if document.problem in {BROKEN, GONE}:
        return _Expectation(error_code="pdf_not_readable")
    if not document.words:
        return _Expectation(error_code="no_text_layer")
    return _Expectation(
        words={None: document.words},
        counts=(len(document.pages), document.pages.count(None), None),
    )


def _expect_web_page(
    source: _Source, old_words: dict[str | None, list[str]]
) -> _Expectation:
    page, *linked_pdfs = source.documents
    if page.problem == INFECTED:
        return _Expectation(error_code="malware_detected")
    if page.problem is not None:
        return _Expectation(error_code="fetch_failed")

    words: dict[str | None, list[str]] = {}
    if page.words:
        words[source.address] = page.words
    kept_links = set()
    skipped_count = 0
    page_count = 0
    empty_page_count = 0
    for position, linked_pdf in enumerate(linked_pdfs):
        link = source.build_link(position)
        if linked_pdf.problem is None and linked_pdf.words:
            words[link] = linked_pdf.words
            page_count += len(linked_pdf.pages)
            empty_page_count += linked_pdf.pages.count(None)
            continue
        skipped_count += 1
        if linked_pdf.problem == SHORT and link in old_words:
            words[link] = old_words[link]
            kept_links.add(link)
    if not words:
        return _Expectation(error_code="empty_content")
    return _Expectation(
        words=words,
        counts=(
            page_count or None,
            empty_page_count if page_count else None,
            skipped_count,
        ),
        kept_links=frozenset(kept_links),
    )


def _plan_trouble(
    world: IngestionWorld,
    provider: _UnreliableProvider,
    source: _Source,
    random_generator: random.Random,
) -> tuple[str, list[str]]:
    # Choose what goes wrong in this run. The list gets the name of a change
    # or a delete at the moment when it really happens.
    events: list[str] = []
    provider.unavailable_share = random_generator.choice([0.0, 0.0, 0.2, 0.6])
    provider.refused_share = random_generator.choice([0.0, 0.0, 0.0, 0.2])
    world.scanner.is_unavailable = random_generator.random() < 0.05
    world.storage.is_unavailable = random_generator.random() < 0.05

    async def remember(name: str, action: Callable[[], Awaitable[None]]) -> None:
        events.append(name)
        await action()

    trouble = random_generator.choice(
        ["none", "none", "none", "delete", "change", "second_run", "error"]
    )
    step = random_generator.choice(list(Step))
    if trouble == "delete":
        action: Callable[[], Awaitable[None]] = partial(_delete_row, world, source)
    elif trouble == "change":
        new_documents = _make_documents(random_generator, source.source_type)
        action = partial(_change_as_admin, world, source, new_documents)
    elif trouble == "second_run":
        action = partial(_start_second_run, world, source)
    elif trouble == "error":
        errors: dict[Step, Exception] = {
            Step.DOWNLOAD: StorageUnavailableError("invented problem"),
            Step.CRAWL: create_crawl_error(CrawlFailureReason.SERVER_NOT_AVAILABLE),
            Step.SCAN: MalwareScannerUnavailableError("invented problem"),
            Step.EMBED: ValueError("invented problem"),
        }
        action = partial(_fail_once, errors[step])
    else:
        return trouble, events
    world.actions[step] = partial(remember, trouble, action)
    return trouble, events


def _check_source(
    source: _Source,
    before: _SavedSource,
    after: _SavedSource,
    *,
    world: IngestionWorld,
    was_changed: bool,
    can_have_other_errors: bool,
) -> None:
    # An admin change deletes chunks, hash and counts in its own transaction.
    old_chunks = () if was_changed else before.chunks
    old_words = {} if was_changed else before.read_words()
    expectation = (
        _expect_web_page(source, old_words)
        if source.source_type == "url"
        else _expect_single_document(source)
    )

    if after.status == "indexed":
        assert expectation.error_code is None
        assert after.read_words() == expectation.words
        assert after.counts == expectation.counts
        assert after.content_hash is not None
        assert after.last_indexed_at == world.clock.now()
        assert after.next_crawl_at == (
            world.clock.now() + timedelta(days=RECRAWL_INTERVAL_DEFAULT_DAYS)
            if source.source_type == "url"
            else None
        )
        # A kept PDF has the same rows as before, not only the same text.
        assert {
            chunk for chunk in after.chunks if chunk[1] in expectation.kept_links
        } == {chunk for chunk in old_chunks if chunk[1] in expectation.kept_links}
        return

    # Nothing of a run that did not end well is saved, and an infected source
    # loses everything.
    is_empty = was_changed or after.error_code == "malware_detected"
    assert after.chunks == (() if is_empty else old_chunks)
    assert after.content_hash == (None if is_empty else before.content_hash)
    assert after.counts == ((None, None, None) if is_empty else before.counts)
    if after.status == "pending":
        assert was_changed
        return
    assert after.status == "failed"
    allowed_codes = {expectation.error_code}
    if can_have_other_errors:
        allowed_codes |= {"internal_error", "embedding_failed", "fetch_failed"}
    assert after.error_code in allowed_codes


@pytest.mark.parametrize("seed", range(6))
def test_random_runs_always_leave_rows_that_fit_together(
    worker_runtime_on_test_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    seed: int,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.3")

    # Arrange: two texts in one call, so a run often fails after a paid call.
    random_generator = random.Random(seed)  # noqa: S311  (test data, no secret)
    world = install_ingestion_world(monkeypatch, worker_runtime_on_test_database)
    monkeypatch.setattr(embedding, "MAX_TEXTS_PER_REQUEST", 2)
    provider = _UnreliableProvider(random_generator)
    world.provider = provider

    # Some saves break after the new chunks are written.
    broken_save_share = 0.0
    real_add_chunks = repository.add_chunks

    async def add_chunks_and_sometimes_fail(
        database_session: AsyncSession,
        *,
        knowledge_source: KnowledgeSource,
        new_chunks: list[repository.NewKnowledgeChunk],
    ) -> None:
        await real_add_chunks(
            database_session, knowledge_source=knowledge_source, new_chunks=new_chunks
        )
        if random_generator.random() < broken_save_share:
            raise ValueError("invented problem")

    monkeypatch.setattr(repository, "add_chunks", add_chunks_and_sometimes_fail)

    # The first contents are all empty.
    empty_documents = [_Document((None,))]
    sources = [
        _add_model_source(world, source_type, list(empty_documents))
        for source_type in SOURCE_TYPES
    ]
    waiting_sources = list(sources)

    for _ in range(RUNS_FOR_EACH_SEED):
        # Arrange: first the empty ones, then any source with a new, an
        # outside or no change.
        if waiting_sources:
            source = waiting_sources.pop()
        else:
            source = random_generator.choice(sources)
            kind_of_change = random_generator.choice(["admin", "outside", "none"])
            new_documents = _make_documents(random_generator, source.source_type)
            if kind_of_change == "admin":
                asyncio.run(_change_as_admin(world, source, new_documents))
            elif kind_of_change == "outside" and source.source_type == "url":
                source.documents = new_documents
                _publish_web_page(world, source)
            _send_again(world, source)
        world.clock.move_forward(timedelta(hours=1))
        trouble, events = _plan_trouble(world, provider, source, random_generator)
        broken_save_share = random_generator.choice([0.0, 0.0, 0.3])
        saved_before, tokens_before = _read_all(world)
        paid_before = provider.paid_tokens
        requests_before = len(provider.received_requests)
        caplog.clear()

        # Act
        with caplog.at_level(logging.WARNING, logger="app"):
            run_indexing(source.source_id)
        world.actions.clear()

        # Assert: no other source changes, and every file was scanned first.
        saved_after, tokens_after = _read_all(world)
        other_ids = saved_before.keys() - {source.source_id}
        assert {key: saved_after[key] for key in other_ids} == {
            key: saved_before[key] for key in other_ids
        }
        assert world.unscanned_reads == []

        # Assert: every paid token is recorded or in the log. A source that
        # failed finally has the tokens of its last run in both places.
        after = saved_after.get(source.source_id)
        recorded_tokens = tokens_after - tokens_before
        logged_tokens = sum(
            vars(record).get("input_tokens", 0) for record in caplog.records
        )
        tokens_in_both = (
            recorded_tokens if after is not None and after.status == "failed" else 0
        )
        assert (
            recorded_tokens + logged_tokens - tokens_in_both
            == provider.paid_tokens - paid_before
        )

        # Assert: the rows of this source.
        if "delete" in events:
            assert after is None
            sources.remove(source)
            new_documents = _make_documents(random_generator, source.source_type)
            new_source = _add_model_source(world, source.source_type, new_documents)
            sources.append(new_source)
            waiting_sources.append(new_source)
            continue
        assert after is not None
        before = saved_before[source.source_id]
        _check_source(
            source,
            before,
            after,
            world=world,
            was_changed="change" in events,
            can_have_other_errors=(
                trouble == "error"
                or world.scanner.is_unavailable
                or world.storage.is_unavailable
                or provider.unavailable_share > 0
                or provider.refused_share > 0
                or broken_save_share > 0
            ),
        )
        if after.status == "indexed" and after.content_hash == before.content_hash:
            assert after.chunks == before.chunks
            assert len(provider.received_requests) == requests_before
