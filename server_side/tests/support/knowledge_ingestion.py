"""Run the indexing of knowledge sources with the TestDB and with fakes.

The task, the service and the database are real. The storage, the scanner, the
crawler and the embedding provider are fakes. A test can stop at each of them
(`actions`), for example to delete the source at this moment.

All texts are invented (SECURITY §16a).
"""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum, auto
from uuid import UUID, uuid4

import pytest
from celery import states
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import InvalidSettingsError
from app.core.database import create_database_engine
from app.features.knowledge import embedding, ingestion_service, tasks
from app.features.knowledge.document_reading import (
    ReadDocument,
    read_html_document,
    read_pdf_document,
)
from app.features.knowledge.ingestion_service import IngestionTools
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource
from app.features.knowledge.text_chunking import ChunkSizes
from app.features.transactions.models import TokenUsage
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawledDocumentKind,
    CrawlFailedError,
    SkippedLinkedPdf,
)
from app.integrations.crawler.fake import FakeWebCrawler
from app.integrations.embeddings.base import EmbeddingRequest, EmbeddingResult
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.malware_scanner.base import (
    MalwareScannerUnavailableError,
    MalwareScanResult,
)
from app.integrations.storage.base import StorageBucket
from app.integrations.storage.fake import FakeStorageAdapter
from tests.support.knowledge_requests import save_source
from tests.support.manual_clock import ManualClock
from tests.support.pdf_text_samples import build_text_pdf, show_lines
from tests.support.worker_runtime import use_own_session

PAGE_ADDRESS = "https://amt.example.test/hilfe"
FIRST_PDF_ADDRESS = "https://amt.example.test/eins.pdf"
SECOND_PDF_ADDRESS = "https://amt.example.test/zwei.pdf"

INDEXING_TIME = datetime(2026, 12, 26, 9, 30, tzinfo=UTC)
FAKE_PROVIDER_NAME = "fake"
FAKE_MODEL_NAME = "invented-embedding-model"

CrawlResults = Sequence[CrawledDocument | SkippedLinkedPdf] | CrawlFailedError


class Step(Enum):
    """The moments at which a test can do something."""

    DOWNLOAD = auto()
    CRAWL = auto()
    SCAN = auto()
    EMBED = auto()


class ObservedMalwareScanner:
    """A fake scanner with a result for each file.

    Attributes:
        results: The result by content. Every other file is clean.
        is_unavailable: When `True`, every scan fails for a short time.
        clean_files: The content of every file that was found clean.
    """

    def __init__(self) -> None:
        self.results: dict[bytes, MalwareScanResult] = {}
        self.is_unavailable = False
        self.clean_files: list[bytes] = []

    async def scan_file(self, file_content: bytes) -> MalwareScanResult:
        """Give the result of the file.

        Args:
            file_content: The bytes of the file.

        Returns:
            The result that the test has set, or `CLEAN`.

        Raises:
            MalwareScannerUnavailableError: `is_unavailable` is `True`.
        """
        if self.is_unavailable:
            raise MalwareScannerUnavailableError("The fake scanner is unavailable.")
        scan_result = self.results.get(file_content, MalwareScanResult.CLEAN)
        if scan_result == MalwareScanResult.CLEAN:
            self.clean_files.append(file_content)
        return scan_result


class IngestionWorld:
    """All fakes around the task, and what happened to them.

    Attributes:
        database_url: The checked TestDB URL.
        storage: The files of PDF sources.
        scanner: The scanner.
        crawl_results: What a crawl of each address gives.
        provider: The embedding provider. A test can put in another one.
        has_provider: When `False`, the setting for the provider is missing.
        model_name: The embedding model of the settings.
        clock: Tells the time of the save, of a failure and of the jobs.
        sent_source_ids: The source of every task that the hourly job sent.
        actions: Runs once, just before the step, for example a delete.
        read_files: The content of every file that was read for its text.
        unscanned_reads: Those of them that no clean scan came before.
    """

    def __init__(self, database_url: SecretStr) -> None:
        self.database_url = database_url
        self.storage = FakeStorageAdapter()
        self.scanner = ObservedMalwareScanner()
        self.crawl_results: dict[str, CrawlResults] = {}
        self.provider = FakeEmbeddingProvider()
        self.has_provider = True
        self.model_name = FAKE_MODEL_NAME
        self.clock = ManualClock(INDEXING_TIME)
        self.sent_source_ids: list[UUID] = []
        self.actions: dict[Step, Callable[[], Awaitable[None]]] = {}
        self.read_files: list[bytes] = []
        self.unscanned_reads: list[bytes] = []

    async def run_action(self, step: Step) -> None:
        """Do what the test wants at this moment, only the first time.

        Args:
            step: The moment.
        """
        action = self.actions.pop(step, None)
        if action is not None:
            await action()

    def remember_read(self, file_content: bytes) -> None:
        """Note that a file was read, and whether it was scanned before.

        Args:
            file_content: The bytes of the file.
        """
        self.read_files.append(file_content)
        if file_content not in self.scanner.clean_files:
            self.unscanned_reads.append(file_content)

    def build_tools(self) -> IngestionTools:
        """Give the fakes in the form that the service needs.

        Returns:
            The tools of one run.
        """
        return IngestionTools(
            storage_adapter=_StorageWithActions(self),
            malware_scanner=_ScannerWithActions(self),
            web_crawler=_CrawlerWithActions(self),
            build_embedding_model=self._build_embedding_model,
            chunk_sizes=ChunkSizes(target_tokens=50, max_tokens=80, overlap_tokens=0),
            clock=self.clock,
        )

    def _build_embedding_model(self) -> EmbeddingModel:
        if not self.has_provider:
            raise InvalidSettingsError("Missing settings: LLM_PROVIDER.")
        return EmbeddingModel(
            provider=_ProviderWithActions(self),
            provider_name=FAKE_PROVIDER_NAME,
            model_name=self.model_name,
        )


class _StorageWithActions(FakeStorageAdapter):
    def __init__(self, world: IngestionWorld) -> None:
        super().__init__()
        self._world = world

    async def download_file(self, bucket: StorageBucket, storage_path: str) -> bytes:
        await self._world.run_action(Step.DOWNLOAD)
        return await self._world.storage.download_file(bucket, storage_path)


class _ScannerWithActions:
    def __init__(self, world: IngestionWorld) -> None:
        self._world = world

    async def scan_file(self, file_content: bytes) -> MalwareScanResult:
        await self._world.run_action(Step.SCAN)
        return await self._world.scanner.scan_file(file_content)


class _CrawlerWithActions:
    def __init__(self, world: IngestionWorld) -> None:
        self._world = world

    async def crawl_page(
        self, page_address: str
    ) -> AsyncGenerator[CrawledDocument | SkippedLinkedPdf]:
        await self._world.run_action(Step.CRAWL)
        crawler = FakeWebCrawler(self._world.crawl_results)
        async with aclosing(crawler.crawl_page(page_address)) as results:
            async for result in results:
                yield result


class _ProviderWithActions:
    def __init__(self, world: IngestionWorld) -> None:
        self._world = world

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        await self._world.run_action(Step.EMBED)
        return await self._world.provider.embed_texts(request, model_name)


def install_ingestion_world(
    monkeypatch: pytest.MonkeyPatch, database_url: SecretStr
) -> IngestionWorld:
    """Put the fakes around the real task.

    Args:
        monkeypatch: Replaces the parts for this test only.
        database_url: The TestDB URL. The runtime of the worker uses it too.

    Returns:
        The fakes.
    """
    world = IngestionWorld(database_url)

    def read_observed_pdf(
        file_content: bytes,
        sizes: ChunkSizes,
        *,
        address: str | None,
        knowledge_source_id: UUID,
    ) -> ReadDocument:
        world.remember_read(file_content)
        return read_pdf_document(
            file_content,
            sizes,
            address=address,
            knowledge_source_id=knowledge_source_id,
        )

    def read_observed_html(
        content: bytes,
        header_charset: str | None,
        sizes: ChunkSizes,
        *,
        address: str,
        knowledge_source_id: UUID,
    ) -> ReadDocument:
        world.remember_read(content)
        return read_html_document(
            content,
            header_charset,
            sizes,
            address=address,
            knowledge_source_id=knowledge_source_id,
        )

    monkeypatch.setattr(
        tasks, "build_ingestion_tools", lambda _settings: world.build_tools()
    )
    monkeypatch.setattr(tasks, "build_storage_adapter", lambda _settings: world.storage)
    monkeypatch.setattr(tasks, "SystemClock", lambda: world.clock)
    # Without this, the hourly job would send real messages to Redis.
    monkeypatch.setattr(
        tasks.index_knowledge_source,
        "delay",
        lambda source_id: world.sent_source_ids.append(UUID(source_id)),
    )
    monkeypatch.setattr(ingestion_service, "read_pdf_document", read_observed_pdf)
    monkeypatch.setattr(ingestion_service, "read_html_document", read_observed_html)
    # The pause before the second try of an embedding call.
    monkeypatch.setattr(embedding, "RETRY_PAUSE_SECONDS", 0)
    return world


def run_indexing(knowledge_source_id: UUID) -> bool:
    """Run the real task in this thread, with its retries.

    Args:
        knowledge_source_id: The id of the source.

    Returns:
        True when the last run ended without a failure.
    """
    result = tasks.index_knowledge_source.apply(
        args=(str(knowledge_source_id),), throw=False
    )
    return result.state == states.SUCCESS


def add_source(
    world: IngestionWorld,
    source_type: str,
    *,
    indexing_status: str = "pending",
    file_content: bytes | None = None,
    **column_values: object,
) -> UUID:
    """Save a source without chunks, and the file of a PDF source.

    Args:
        world: The fakes.
        source_type: The type of the source.
        indexing_status: The status. Without another value, it is waiting.
        file_content: The file of a PDF source. `None` stores no file.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the source.
    """
    if source_type == "url":
        column_values = {"source_url": PAGE_ADDRESS, **column_values}
    if source_type == "pdf":
        storage_path = f"{uuid4()}/{uuid4()}"
        column_values = {"storage_path": storage_path, **column_values}
        if file_content is not None:
            world.storage.files[StorageBucket.SOURCES, storage_path] = file_content

    async def save() -> UUID:
        engine = create_database_engine(world.database_url)
        try:
            return await save_source(
                engine,
                source_type,
                indexing_status,
                knowledge_source_id=None,
                authority_id=None,
                chunk_count=0,
                **column_values,
            )
        finally:
            await engine.dispose()

    return asyncio.run(save())


def add_stored_file(
    world: IngestionWorld, *, age: timedelta, storage_path: str | None = None
) -> str:
    """Put a file into the bucket `sources`, without a row that names it.

    Args:
        world: The fakes.
        age: How long the storage has the file already.
        storage_path: Its path. `None` makes a new one, as the app does.

    Returns:
        The path of the file.
    """
    storage_path = storage_path or f"{uuid4()}/{uuid4()}"
    world.storage.files[StorageBucket.SOURCES, storage_path] = b"invented"
    world.storage.creation_times[storage_path] = world.clock.now() - age
    return storage_path


async def change_source_columns(
    world: IngestionWorld, knowledge_source_id: UUID, **new_values: object
) -> None:
    """Write values into the row of a source, from another connection.

    Args:
        world: The fakes with the database URL.
        knowledge_source_id: The id of the source.
        **new_values: The columns and their new values.
    """

    async def change(session: AsyncSession) -> None:
        await session.execute(
            update(KnowledgeSource)
            .where(KnowledgeSource.id == knowledge_source_id)
            .values(**new_values)
        )

    await use_own_session(world.database_url, change)


def make_source_wait_again(world: IngestionWorld, knowledge_source_id: UUID) -> None:
    """Set a source to `pending` with the same content.

    Args:
        world: The fakes with the database URL.
        knowledge_source_id: The id of the source.
    """
    asyncio.run(
        change_source_columns(
            world,
            knowledge_source_id,
            indexing_status="pending",
            error_code=None,
            work_start_count=0,
        )
    )


@dataclass(frozen=True, kw_only=True)
class SavedIndexing:
    """The committed rows of one source.

    Attributes:
        source: The source, or `None` when it is gone.
        chunks: Its chunks, sorted by their position.
        input_tokens: The tokens of each of its usage rows, the oldest first.
        are_counts_complete: The mark of each of these rows, in the same order.
    """

    source: KnowledgeSource | None
    chunks: list[KnowledgeChunk]
    input_tokens: list[int]
    are_counts_complete: list[bool]

    @property
    def status(self) -> tuple[str, str | None] | None:
        """The status with its error code, or `None` when the row is gone."""
        if self.source is None:
            return None
        return self.source.indexing_status, self.source.error_code

    @property
    def counts(self) -> tuple[int | None, int | None, int | None]:
        """The pages, the pages without text and the skipped PDFs."""
        assert self.source is not None
        return (
            self.source.page_count,
            self.source.empty_page_count,
            self.source.skipped_document_count,
        )


def read_indexing(world: IngestionWorld, knowledge_source_id: UUID) -> SavedIndexing:
    """Read what is saved, from another connection.

    Args:
        world: The fakes with the database URL.
        knowledge_source_id: The id of the source.

    Returns:
        The rows.
    """

    async def read_rows(session: AsyncSession) -> SavedIndexing:
        chunks = await session.scalars(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.knowledge_source_id == knowledge_source_id)
            .order_by(KnowledgeChunk.chunk_position)
        )
        token_usages = (
            await session.scalars(
                select(TokenUsage)
                .where(TokenUsage.knowledge_source_id == knowledge_source_id)
                .order_by(TokenUsage.created_at)
            )
        ).all()
        return SavedIndexing(
            source=await session.get(KnowledgeSource, knowledge_source_id),
            chunks=list(chunks),
            input_tokens=[row.input_tokens for row in token_usages],
            are_counts_complete=[row.token_counts_complete for row in token_usages],
        )

    return asyncio.run(use_own_session(world.database_url, read_rows))


def build_pdf(*page_texts: str | None) -> bytes:
    """Build a PDF with one line of text on each page.

    Args:
        *page_texts: The text of each page. `None` is a page without text.

    Returns:
        The bytes of the PDF.
    """
    return build_text_pdf(
        [None if text is None else show_lines([text]) for text in page_texts]
    )


def build_html(text: str) -> bytes:
    """Build a page with a main part.

    Args:
        text: The text of its only paragraph. An empty text gives an empty
            main part.

    Returns:
        The bytes of the page.
    """
    paragraph = f"<p>{text}</p>" if text else ""
    return f"<html><body><main>{paragraph}</main></body></html>".encode()


def crawl_html(text: str, address: str = PAGE_ADDRESS) -> CrawledDocument:
    """Build the crawled page.

    Args:
        text: The text of the page.
        address: The address of the page.

    Returns:
        The document, as the crawler gives it.
    """
    return CrawledDocument(
        kind=CrawledDocumentKind.HTML,
        requested_address=address,
        final_address=address,
        content=build_html(text),
        charset="utf-8",
    )


def crawl_pdf(address: str, content: bytes) -> CrawledDocument:
    """Build a crawled PDF.

    Args:
        address: The address in the link.
        content: The bytes of the PDF.

    Returns:
        The document, as the crawler gives it.
    """
    return CrawledDocument(
        kind=CrawledDocumentKind.PDF,
        requested_address=address,
        final_address=address,
        content=content,
    )
