"""Indexes one knowledge source of any type in the worker (RAG §4, MEMORY D-330).

The work has three parts:

1. Read: load or crawl the documents, scan each one, and cut it into chunks.
   Nothing reads a file before its scan is clean (SECURITY §8).
2. Embed: get one vector for each chunk. This part costs money.
3. Save: lock the row, check that it is still the same source, and write
   chunks, hash, counts, status and tokens together.

Only part 3 holds a row lock. So an admin can delete the source while the
worker reads it, and the worker then saves nothing.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_work import BackgroundWorkStoppedError, WorkStopReason
from app.core.config import InvalidSettingsError
from app.core.database import is_lost_database_connection
from app.core.date_and_time import Clock
from app.core.exceptions import TemporaryError
from app.core.file_storage import read_public_source_file
from app.core.public_web_address import normalize_public_web_address
from app.features.authorities.service import require_authority_by_id
from app.features.knowledge import repository
from app.features.knowledge.application_settings_service import (
    get_recrawl_interval_days,
)
from app.features.knowledge.constants import (
    MAX_CHUNKS_PER_SOURCE,
    MAX_EMBEDDING_SECONDS,
    MAX_KEPT_DOCUMENT_AGE,
    RECRAWL_WAIT_AFTER_COSTLY_FAILURE,
    RECRAWL_WAIT_AFTER_FAILURE,
    IndexingStatus,
    KnowledgeSourceErrorCode,
    KnowledgeSourceType,
)
from app.features.knowledge.document_reading import (
    DocumentNotUsableError,
    ReadDocument,
    build_content_hash,
    read_html_document,
    read_pdf_document,
    read_text_document,
)
from app.features.knowledge.embedding import UsedTokens, embed_chunks
from app.features.knowledge.models import KnowledgeSource
from app.features.knowledge.text_chunking import ChunkSizes
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.repository import NewTokenUsage
from app.features.transactions.service import record_token_usage
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawledDocumentKind,
    CrawlFailedError,
    SkippedLinkedPdf,
    WebCrawler,
)
from app.integrations.embeddings.base import EmbeddingProviderError
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.malware_scanner.base import (
    MalwareScannerAdapter,
    MalwareScanResult,
)
from app.integrations.storage.base import (
    StorageAdapter,
    StorageBucket,
    StorageFileNotFoundError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class IngestionTools:
    """Everything outside of the database that the indexing needs.

    Attributes:
        storage_adapter: Holds the files of PDF sources.
        malware_scanner: Scans every file before it is read.
        web_crawler: Fetches web pages and their linked PDFs.
        build_embedding_model: Builds the embedding model of the settings, once
            for each run. A missing setting stops only a source that needs new
            vectors.
        chunk_sizes: The sizes of the chunks.
        clock: Tells the time of the save.
    """

    storage_adapter: StorageAdapter
    malware_scanner: MalwareScannerAdapter
    web_crawler: WebCrawler
    build_embedding_model: Callable[[], EmbeddingModel]
    chunk_sizes: ChunkSizes
    clock: Clock


@dataclass(frozen=True, kw_only=True)
class PaidTokens:
    """The tokens that one run has used, and who gets the money.

    Attributes:
        input_tokens: The tokens as the provider counted them.
        are_counts_complete: `False` when one call of the run gave no count.
        provider_name: The provider that answered.
        model_name: The model that answered.
    """

    input_tokens: int
    are_counts_complete: bool
    provider_name: str
    model_name: str


class IngestionFailedError(Exception):
    """The indexing failed after the first part, when tokens can be used.

    Attributes:
        code: The error code that the source stores.
        paid_tokens: The tokens of this run.

    Args:
        code: Why the indexing failed.
        paid_tokens: The tokens of this run, also 0.
    """

    def __init__(self, code: KnowledgeSourceErrorCode, paid_tokens: PaidTokens) -> None:
        super().__init__(f"The indexing of a knowledge source failed: {code}.")
        self.code = code
        self.paid_tokens = paid_tokens


class TemporaryIngestionFailedError(IngestionFailedError, TemporaryError):
    """The indexing failed, but a second try can work."""


class EmbeddingTimeLimitReachedError(EmbeddingProviderError):
    """The embeddings of one source took too long.

    It is not temporary: a second try would cost the money again.
    """


@dataclass(frozen=True, kw_only=True)
class _SourceContent:
    # What was read at the start. The save compares it with the locked row. A
    # change by an admin also removes the hash, so even a change back is seen.
    knowledge_source_id: UUID
    authority_id: UUID
    source_type: str
    title: str = field(repr=False)
    source_url: str | None = field(repr=False)
    storage_path: str | None = field(repr=False)
    text_content: str | None = field(repr=False)
    content_hash: str | None
    embedding_model: str | None
    documents_kept_since: datetime | None

    @classmethod
    def from_source(cls, knowledge_source: KnowledgeSource) -> _SourceContent:
        return cls(
            knowledge_source_id=knowledge_source.id,
            authority_id=knowledge_source.authority_id,
            source_type=knowledge_source.source_type,
            title=knowledge_source.title,
            source_url=knowledge_source.source_url,
            storage_path=knowledge_source.storage_path,
            text_content=knowledge_source.text_content,
            content_hash=knowledge_source.content_hash,
            embedding_model=knowledge_source.embedding_model,
            documents_kept_since=knowledge_source.documents_kept_since,
        )

    def can_keep_old_chunks(self, current_model: str | None, now: datetime) -> bool:
        # Vectors of two models never stand in one source. Without a provider
        # setting there is no current model, and then nothing new is embedded.
        if current_model is not None and self.embedding_model != current_model:
            return False
        return not _are_documents_kept_too_long(self.documents_kept_since, now)


def _are_documents_kept_too_long(
    documents_kept_since: datetime | None, now: datetime
) -> bool:
    return (
        documents_kept_since is not None
        and now - documents_kept_since >= MAX_KEPT_DOCUMENT_AGE
    )


@dataclass(kw_only=True)
class _ReadSource:
    # All documents of one source. `kept_addresses` are linked PDFs that failed
    # for a short time and whose old chunks stay.
    documents: list[ReadDocument] = field(default_factory=list)
    kept_addresses: set[str] = field(default_factory=set)
    skipped_document_count: int | None = None

    @property
    def chunk_count(self) -> int:
        return sum(len(document.chunks) for document in self.documents)

    def sum_pages(self) -> tuple[int | None, int | None]:
        # `None` without any PDF, because "0 of 0 pages" says nothing.
        page_counts = [
            (document.page_count, document.empty_page_count or 0)
            for document in self.documents
            if document.page_count is not None
        ]
        if not page_counts:
            return None, None
        return (
            sum(page_count for page_count, _ in page_counts),
            sum(empty_page_count for _, empty_page_count in page_counts),
        )


async def index_source(
    database_session: AsyncSession, knowledge_source_id: UUID, *, tools: IngestionTools
) -> None:
    """Read, embed and save one source that is `processing`.

    Args:
        database_session: The session of the task.
        knowledge_source_id: The id of the source.
        tools: The outside parts.

    Raises:
        BackgroundWorkStoppedError: The source was deleted or changed, so
            there is nothing to save.
        DocumentNotUsableError: The source has no usable content.
        CrawlFailedError: The web page cannot be fetched.
        IngestionFailedError: The embedding or the save failed. The error has
            the used tokens.
        TemporaryError: The storage, the scanner, the site or the embedding
            provider cannot answer now.
    """
    knowledge_source = await repository.get_source_by_id(
        database_session, knowledge_source_id
    )
    if knowledge_source is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
    content = _SourceContent.from_source(knowledge_source)
    try:
        await _index_content(database_session, content, tools)
    except (DocumentNotUsableError, CrawlFailedError, IngestionFailedError) as error:
        # The error is about the content that was read. A source with another
        # content must not become `failed` because of it. After an error in the
        # save, the transaction can be broken, so nothing is asked then.
        if (
            not isinstance(error, IngestionFailedError)
            or error.code == KnowledgeSourceErrorCode.EMBEDDING_FAILED
        ):
            await _lock_same_source(database_session, content)
        raise


async def _index_content(
    database_session: AsyncSession, content: _SourceContent, tools: IngestionTools
) -> None:
    knowledge_source_id = content.knowledge_source_id

    # Read everything from the database that can be wrong before money is
    # spent, for example a broken setting.
    authority = await require_authority_by_id(database_session, content.authority_id)
    recrawl_interval = timedelta(days=await get_recrawl_interval_days(database_session))

    embedding_model, setting_problem = _find_embedding_model(tools)
    current_model = None if embedding_model is None else embedding_model.full_name

    read_source = await _read_source(
        database_session,
        content,
        tools,
        can_keep_old_chunks=content.can_keep_old_chunks(
            current_model, tools.clock.now()
        ),
    )
    if not read_source.chunk_count and not read_source.kept_addresses:
        raise DocumentNotUsableError(KnowledgeSourceErrorCode.EMPTY_CONTENT)
    if read_source.chunk_count > MAX_CHUNKS_PER_SOURCE:
        logger.warning(
            "A knowledge source has too much text",
            extra={
                "knowledge_source_id": knowledge_source_id,
                "chunk_count": read_source.chunk_count,
            },
        )
        raise DocumentNotUsableError(KnowledgeSourceErrorCode.EMBEDDING_FAILED)

    new_hash = build_content_hash(read_source.documents, read_source.kept_addresses)
    page_count, empty_page_count = read_source.sum_pages()
    is_web_page = content.source_type == KnowledgeSourceType.URL

    async def save(
        new_chunks: Sequence[repository.NewKnowledgeChunk] | None,
        paid_tokens: PaidTokens | None,
    ) -> None:
        locked_source = await _lock_same_source(database_session, content)
        # `None`: nothing changed, so the old chunks stay.
        if new_chunks is not None:
            await repository.delete_chunks_of_source(
                database_session,
                knowledge_source_id,
                kept_document_urls=read_source.kept_addresses,
            )
            await repository.add_chunks(
                database_session, knowledge_source=locked_source, new_chunks=new_chunks
            )
        indexed_at = tools.clock.now()
        await repository.save_indexing_result(
            database_session,
            locked_source,
            repository.IndexingResult(
                content_hash=new_hash,
                indexed_at=indexed_at,
                next_crawl_at=indexed_at + recrawl_interval if is_web_page else None,
                page_count=page_count,
                empty_page_count=empty_page_count,
                skipped_document_count=read_source.skipped_document_count,
                # Without new vectors, the ones that stay keep their model.
                embedding_model=(
                    current_model if new_chunks else content.embedding_model
                ),
                documents_kept_since=(
                    content.documents_kept_since or indexed_at
                    if read_source.kept_addresses
                    else None
                ),
            ),
        )
        if paid_tokens is not None:
            await _record_tokens(database_session, knowledge_source_id, paid_tokens)

    # The same hash without any chunk would leave an empty source for ever.
    old_chunk_counts = await repository.count_chunks_by_source(
        database_session, [knowledge_source_id]
    )
    # The same text with another model needs new vectors. Without a provider
    # setting nobody can say so, and the source stays as it is.
    has_current_model = current_model in {None, content.embedding_model}
    if new_hash == content.content_hash and old_chunk_counts and has_current_model:
        await save(None, None)
        return

    # A page without text can have a kept PDF. Then nothing needs a model.
    if not read_source.chunk_count:
        await save([], None)
        return

    if embedding_model is None:
        # The text names only the setting, never its value.
        logger.error(
            "No embedding model for a knowledge source",
            extra={
                "knowledge_source_id": knowledge_source_id,
                "setting_problem": setting_problem,
            },
        )
        raise DocumentNotUsableError(KnowledgeSourceErrorCode.EMBEDDING_FAILED)
    used_tokens = UsedTokens()

    def count_paid_tokens() -> PaidTokens:
        return PaidTokens(
            input_tokens=used_tokens.input_tokens,
            are_counts_complete=used_tokens.are_counts_complete,
            provider_name=embedding_model.provider_name,
            model_name=embedding_model.model_name,
        )

    try:
        new_chunks = await _embed_documents(
            read_source.documents,
            embedding_model,
            authority_name=authority.display_name,
            source_title=content.title,
            used_tokens=used_tokens,
        )
        await save(new_chunks, count_paid_tokens())
    except BackgroundWorkStoppedError:
        # The row is gone or belongs to another content, so the tokens have no
        # place there. The number in the log is all that is left.
        _log_lost_tokens(knowledge_source_id, used_tokens)
        raise
    except Exception as error:
        # Every kind of error, because the tokens are paid in every case. The
        # task records them after the final failure.
        _log_lost_tokens(knowledge_source_id, used_tokens)
        raise _build_ingestion_error(error, count_paid_tokens()) from error


async def finish_failed_source(
    database_session: AsyncSession,
    knowledge_source_id: UUID,
    error: Exception,
    *,
    now: datetime,
) -> None:
    """Save what belongs to a final failure (ARCHITECTURE §7.3).

    The task calls it in the transaction that sets the source to `failed`:

    1. An infected source loses all its content, so nothing of it can come
       back while it is indexed again (SECURITY §8).
    2. A web page gets the time of its next try. After a run that cost money,
       or that failed at the embeddings, it waits longer.
    3. The tokens that the run has used are recorded.

    Args:
        database_session: The session of the failure step.
        knowledge_source_id: The id of the source.
        error: The last error of the task.
        now: The current time.
    """
    paid_tokens = error.paid_tokens if isinstance(error, IngestionFailedError) else None
    # A call without a count can have cost money too (MEMORY D-343).
    has_cost_money = paid_tokens is not None and (
        paid_tokens.input_tokens > 0 or not paid_tokens.are_counts_complete
    )

    # The row can belong to another run or be good by now. So its own status
    # and code decide, not the error of this run.
    failed_source = await repository.get_source_by_id_for_update(
        database_session, knowledge_source_id
    )
    if (
        failed_source is not None
        and failed_source.indexing_status == IndexingStatus.FAILED
    ):
        is_infected = (
            failed_source.error_code == KnowledgeSourceErrorCode.MALWARE_DETECTED
        )
        # The page was read and has no text, and its PDFs are kept too long. So
        # everything that is left of it is too old.
        has_only_old_documents = (
            failed_source.error_code == KnowledgeSourceErrorCode.EMPTY_CONTENT
            and _are_documents_kept_too_long(failed_source.documents_kept_since, now)
        )
        if is_infected or has_only_old_documents:
            await repository.remove_all_content(database_session, failed_source)
        if failed_source.source_type == KnowledgeSourceType.URL:
            failed_source.next_crawl_at = now + (
                RECRAWL_WAIT_AFTER_COSTLY_FAILURE
                if has_cost_money
                or failed_source.error_code == KnowledgeSourceErrorCode.EMBEDDING_FAILED
                else RECRAWL_WAIT_AFTER_FAILURE
            )
            await database_session.flush()

    if paid_tokens is not None and has_cost_money:
        await _record_tokens(database_session, knowledge_source_id, paid_tokens)


async def _read_source(
    database_session: AsyncSession,
    content: _SourceContent,
    tools: IngestionTools,
    *,
    can_keep_old_chunks: bool,
) -> _ReadSource:
    # The database checks that each type has exactly its own content.
    if content.source_url is not None:
        # Without an old address, no linked PDF can be kept.
        old_addresses = (
            await repository.list_document_urls(
                database_session, content.knowledge_source_id
            )
            if can_keep_old_chunks
            else set[str]()
        )
        return await _read_web_page(content, content.source_url, tools, old_addresses)
    if content.storage_path is not None:
        document = await _read_stored_pdf(
            database_session, content, content.storage_path, tools
        )
    else:
        document = await asyncio.to_thread(
            read_text_document, content.text_content or "", tools.chunk_sizes
        )
    return _ReadSource(documents=[document])


async def _read_stored_pdf(
    database_session: AsyncSession,
    content: _SourceContent,
    storage_path: str,
    tools: IngestionTools,
) -> ReadDocument:
    try:
        file_content = await read_public_source_file(
            StorageBucket.SOURCES, storage_path, storage_adapter=tools.storage_adapter
        )
    except StorageFileNotFoundError:
        # An admin has deleted the source or given it a new file: end quietly.
        # Otherwise the file is lost, and a new try would not find it either.
        await _lock_same_source(database_session, content)
        logger.exception(
            "The file of a knowledge source is missing in the storage",
            extra={"knowledge_source_id": content.knowledge_source_id},
        )
        raise DocumentNotUsableError(
            KnowledgeSourceErrorCode.PDF_NOT_READABLE
        ) from None

    await _require_clean_file(
        file_content, tools, unscanned_code=KnowledgeSourceErrorCode.PDF_NOT_READABLE
    )
    return await asyncio.to_thread(
        read_pdf_document,
        file_content,
        tools.chunk_sizes,
        address=None,
        knowledge_source_id=content.knowledge_source_id,
    )


async def _read_web_page(
    content: _SourceContent,
    page_address: str,
    tools: IngestionTools,
    old_addresses: set[str],
) -> _ReadSource:
    read_source = _ReadSource()
    skipped_document_count = 0

    # The page always comes first. When it fails, the error ends the source.
    async with aclosing(tools.web_crawler.crawl_page(page_address)) as results:
        async for result in results:
            if isinstance(result, SkippedLinkedPdf):
                skipped_document_count += 1
                # Only a short failure keeps the old chunks. A PDF that is gone
                # or forbidden is no source any more.
                if result.reason.is_temporary and result.address in old_addresses:
                    read_source.kept_addresses.add(result.address)
            elif not read_source.documents:
                read_source.documents.append(
                    await _read_crawled_document(result, page_address, content, tools)
                )
            else:
                linked_pdf = await _read_linked_pdf(
                    result, content, tools, read_source.chunk_count
                )
                if linked_pdf is None:
                    skipped_document_count += 1
                else:
                    read_source.documents.append(linked_pdf)

    read_source.skipped_document_count = skipped_document_count
    return read_source


async def _read_linked_pdf(
    document: CrawledDocument,
    content: _SourceContent,
    tools: IngestionTools,
    earlier_chunk_count: int,
) -> ReadDocument | None:
    # One bad PDF must not take the page and the other PDFs away (D-330).
    try:
        # The address becomes a link in the app, so it is checked again.
        if not _is_safe_link(document.requested_address):
            raise DocumentNotUsableError(KnowledgeSourceErrorCode.FETCH_FAILED)
        read_document = await _read_crawled_document(
            document, document.requested_address, content, tools
        )
        if not read_document.chunks:
            raise DocumentNotUsableError(KnowledgeSourceErrorCode.EMPTY_CONTENT)
        if earlier_chunk_count + len(read_document.chunks) > MAX_CHUNKS_PER_SOURCE:
            raise DocumentNotUsableError(KnowledgeSourceErrorCode.EMBEDDING_FAILED)
    except DocumentNotUsableError as error:
        logger.warning(
            "A linked PDF of a knowledge source was skipped",
            extra={
                "knowledge_source_id": content.knowledge_source_id,
                "error_code": error.code,
            },
        )
        return None
    return read_document


async def _read_crawled_document(
    document: CrawledDocument,
    address: str,
    content: _SourceContent,
    tools: IngestionTools,
) -> ReadDocument:
    if document.kind == CrawledDocumentKind.PDF:
        await _require_clean_file(
            document.content,
            tools,
            unscanned_code=KnowledgeSourceErrorCode.PDF_NOT_READABLE,
        )
        return await asyncio.to_thread(
            read_pdf_document,
            document.content,
            tools.chunk_sizes,
            address=address,
            knowledge_source_id=content.knowledge_source_id,
        )

    # The text of `pdf_not_readable` would be wrong for a web page.
    await _require_clean_file(
        document.content, tools, unscanned_code=KnowledgeSourceErrorCode.FETCH_FAILED
    )
    return await asyncio.to_thread(
        read_html_document,
        document.content,
        document.charset,
        tools.chunk_sizes,
        address=address,
        knowledge_source_id=content.knowledge_source_id,
    )


async def _require_clean_file(
    file_content: bytes,
    tools: IngestionTools,
    *,
    unscanned_code: KnowledgeSourceErrorCode,
) -> None:
    # Only a clean result lets the file through. A scanner that does not answer
    # raises a temporary error, so the file waits and is never read unscanned.
    scan_result = await tools.malware_scanner.scan_file(file_content)
    if scan_result == MalwareScanResult.INFECTED:
        raise DocumentNotUsableError(KnowledgeSourceErrorCode.MALWARE_DETECTED)
    if scan_result != MalwareScanResult.CLEAN:
        raise DocumentNotUsableError(unscanned_code)


def _is_safe_link(address: str) -> bool:
    try:
        return normalize_public_web_address(address) == address
    except ValueError:
        return False


def _find_embedding_model(
    tools: IngestionTools,
) -> tuple[EmbeddingModel | None, str | None]:
    # The current model, or the problem of the setting. A missing setting must
    # not stop a source that needs no new vectors.
    try:
        return tools.build_embedding_model(), None
    except InvalidSettingsError as error:
        return None, str(error)


async def _embed_documents(
    documents: Sequence[ReadDocument],
    embedding_model: EmbeddingModel,
    *,
    authority_name: str,
    source_title: str,
    used_tokens: UsedTokens,
) -> list[repository.NewKnowledgeChunk]:
    addressed_chunks = [
        (document.address, text_chunk)
        for document in documents
        for text_chunk in document.chunks
    ]
    try:
        async with asyncio.timeout(MAX_EMBEDDING_SECONDS):
            embedded_texts = await embed_chunks(
                embedding_model.provider,
                embedding_model.model_name,
                [text_chunk for _, text_chunk in addressed_chunks],
                authority_name=authority_name,
                source_title=source_title,
                used_tokens=used_tokens,
            )
    except TimeoutError:
        raise EmbeddingTimeLimitReachedError(
            "The embeddings of a knowledge source took too long."
        ) from None
    return [
        repository.NewKnowledgeChunk(
            document_url=address, text_chunk=text_chunk, embedding=vector
        )
        for (address, text_chunk), vector in zip(
            addressed_chunks, embedded_texts.vectors, strict=True
        )
    ]


async def _lock_same_source(
    database_session: AsyncSession, content: _SourceContent
) -> KnowledgeSource:
    # The lock holds until the commit, so nobody can change or delete the row
    # between this check and the save.
    locked_source = await repository.get_source_by_id_for_update(
        database_session, content.knowledge_source_id
    )
    if locked_source is None:
        raise BackgroundWorkStoppedError(WorkStopReason.ROW_DELETED)
    if locked_source.indexing_status != IndexingStatus.PROCESSING:
        raise BackgroundWorkStoppedError(WorkStopReason.WORK_ENDED)
    if _SourceContent.from_source(locked_source) != content:
        raise BackgroundWorkStoppedError(WorkStopReason.CONTENT_CHANGED)
    return locked_source


async def _record_tokens(
    database_session: AsyncSession, knowledge_source_id: UUID, paid_tokens: PaidTokens
) -> None:
    # One row for all embedding calls of the run (MEMORY D-330).
    await record_token_usage(
        database_session,
        token_usage_repository=transactions_repository,
        new_token_usage=NewTokenUsage(
            operation_type=TokenUsageOperationType.KNOWLEDGE_INGESTION,
            transaction_id=None,
            knowledge_source_id=knowledge_source_id,
            mcp_access_token_id=None,
            provider_name=paid_tokens.provider_name,
            model_name=paid_tokens.model_name,
            used_fallback=False,
            prompt_version=None,
            tool_round_number=None,
            input_tokens=paid_tokens.input_tokens,
            output_tokens=0,
            token_counts_complete=paid_tokens.are_counts_complete,
        ),
    )


def _build_ingestion_error(
    error: Exception, paid_tokens: PaidTokens
) -> IngestionFailedError:
    code = (
        KnowledgeSourceErrorCode.EMBEDDING_FAILED
        if isinstance(error, EmbeddingProviderError)
        else KnowledgeSourceErrorCode.INTERNAL_ERROR
    )
    if isinstance(error, TemporaryError) or is_lost_database_connection(error):
        return TemporaryIngestionFailedError(code, paid_tokens)
    return IngestionFailedError(code, paid_tokens)


def _log_lost_tokens(knowledge_source_id: UUID, used_tokens: UsedTokens) -> None:
    # After a retry, only this line knows the tokens of the first run.
    if used_tokens.has_possible_cost:
        logger.warning(
            "An indexing run used tokens and saved no chunks",
            extra={
                "knowledge_source_id": knowledge_source_id,
                "input_tokens": used_tokens.input_tokens,
                "token_counts_complete": used_tokens.are_counts_complete,
            },
        )
