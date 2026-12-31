"""Database queries of the `knowledge` feature (ARCHITECTURE §5)."""

import itertools
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Final
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Float,
    Select,
    Text,
    and_,
    cast,
    collate,
    delete,
    func,
    literal_column,
    not_,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import TSQUERY, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.features.knowledge.constants import (
    RECRAWL_WAIT_AFTER_FAILURE,
    IndexingStatus,
    KnowledgeSourceType,
)
from app.features.knowledge.models import (
    ApplicationSetting,
    KnowledgeChunk,
    KnowledgeSource,
)
from app.features.knowledge.text_chunking import TextChunk


async def count_sources_by_authority(
    database_session: AsyncSession, authority_ids: Collection[UUID]
) -> dict[UUID, tuple[int, int]]:
    """Count the sources of many authorities with one query (API_DESIGN §5.2).

    Args:
        database_session: The session of the current request.
        authority_ids: The authorities to count for.

    Returns:
        For each authority with sources: the number of all its sources and the
        number of its indexed sources. An authority without a source is missing.
    """
    is_indexed = KnowledgeSource.indexing_status == IndexingStatus.INDEXED
    result = await database_session.execute(
        select(
            KnowledgeSource.authority_id,
            func.count(),
            func.count().filter(is_indexed),
        )
        .where(KnowledgeSource.authority_id.in_(authority_ids))
        .group_by(KnowledgeSource.authority_id)
    )
    return {
        authority_id: (source_count, indexed_source_count)
        for authority_id, source_count, indexed_source_count in result
    }


def _build_source_filters(
    authority_id: UUID | None, indexing_status: IndexingStatus | None
) -> list[ColumnElement[bool]]:
    # The count and the page use the same filters, so their numbers fit.
    source_filters: list[ColumnElement[bool]] = []
    if authority_id is not None:
        source_filters.append(KnowledgeSource.authority_id == authority_id)
    if indexing_status is not None:
        source_filters.append(KnowledgeSource.indexing_status == indexing_status)
    return source_filters


async def count_sources(
    database_session: AsyncSession,
    *,
    authority_id: UUID | None,
    indexing_status: IndexingStatus | None,
) -> int:
    """Count the sources that match the filters (API_DESIGN §5.3).

    Args:
        database_session: The session of the current request.
        authority_id: Only sources of this authority; `None` for all.
        indexing_status: Only sources with this status; `None` for all.

    Returns:
        The number of sources.
    """
    result = await database_session.execute(
        select(func.count())
        .select_from(KnowledgeSource)
        .where(*_build_source_filters(authority_id, indexing_status))
    )
    return result.scalar_one()


async def list_sources(
    database_session: AsyncSession,
    *,
    authority_id: UUID | None,
    indexing_status: IndexingStatus | None,
    offset: int,
    limit: int,
) -> list[KnowledgeSource]:
    """Load one page of the sources, the newest first (API_DESIGN §1.6, §5.3).

    The text and the storage path are not loaded: a text can have 200,000
    characters, and the list shows neither. Reading one of them raises an error.

    Args:
        database_session: The session of the current request.
        authority_id: Only sources of this authority; `None` for all.
        indexing_status: Only sources with this status; `None` for all.
        offset: How many sources to skip.
        limit: How many sources to load at most.

    Returns:
        The sources of the page. Sources of the same time are sorted by id.
    """
    knowledge_sources = await database_session.scalars(
        select(KnowledgeSource)
        .options(
            defer(KnowledgeSource.text_content, raiseload=True),
            defer(KnowledgeSource.storage_path, raiseload=True),
        )
        .where(*_build_source_filters(authority_id, indexing_status))
        .order_by(KnowledgeSource.created_at.desc(), KnowledgeSource.id)
        .offset(offset)
        .limit(limit)
    )
    return list(knowledge_sources)


async def get_source_by_id(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> KnowledgeSource | None:
    """Load one source with its text (API_DESIGN §5.3).

    Args:
        database_session: The session of the current request.
        knowledge_source_id: The id of the source.

    Returns:
        The source, or `None` when no row has this id.
    """
    return await database_session.scalar(
        select(KnowledgeSource).where(KnowledgeSource.id == knowledge_source_id)
    )


_SOURCE_URL_UNIQUE_INDEX_NAME = "uq_knowledge_sources_authority_id_source_url"


async def create_source(
    database_session: AsyncSession,
    *,
    authority_id: UUID,
    source_type: KnowledgeSourceType,
    title: str,
    source_url: str | None,
    text_content: str | None,
    storage_path: str | None = None,
) -> KnowledgeSource | None:
    """Save a new source that waits for its indexing (API_DESIGN §5.3).

    The unique index decides whether the authority has the address already. A
    SELECT before could miss a request that runs at the same time. A savepoint
    holds the INSERT, so the session stays usable (MEMORY D-201).

    Args:
        database_session: The session of the current request.
        authority_id: The id of a saved authority.
        source_type: Where the text comes from.
        title: The title, already trimmed.
        source_url: The address in its fixed form, only for a web page.
        text_content: The text, only for a text source.
        storage_path: The path of the stored file, only for a PDF.

    Returns:
        The new source, or `None` when the authority has this address already.

    Raises:
        IntegrityError: Another constraint fails.
    """
    knowledge_source = KnowledgeSource(
        authority_id=authority_id,
        source_type=source_type,
        title=title,
        source_url=source_url,
        text_content=text_content,
        storage_path=storage_path,
        indexing_status=IndexingStatus.PENDING,
    )
    try:
        async with database_session.begin_nested():
            database_session.add(knowledge_source)
            await database_session.flush()
    except IntegrityError as error:
        # `error.orig` holds only the database message. Neither text is logged.
        if _SOURCE_URL_UNIQUE_INDEX_NAME not in str(error.orig):
            raise
        return None
    return knowledge_source


async def get_source_id_by_url(
    database_session: AsyncSession, *, authority_id: UUID, source_url: str
) -> UUID:
    """Find the source of an authority that already has this address.

    The seed calls it only after `create_source` returned `None`.

    Args:
        database_session: The session of the seed.
        authority_id: The authority that owns the source.
        source_url: The address in its fixed form.

    Returns:
        The id of the source.

    Raises:
        NoResultFound: The authority has no source with this address.
    """
    knowledge_source_ids = await database_session.scalars(
        select(KnowledgeSource.id).where(
            KnowledgeSource.authority_id == authority_id,
            KnowledgeSource.source_url == source_url,
        )
    )
    return knowledge_source_ids.one()


async def find_text_source_id_by_title(
    database_session: AsyncSession, *, authority_id: UUID, title: str
) -> UUID | None:
    """Find the text source of an authority with exactly this title.

    No unique rule holds the titles, so there can be several. The oldest wins.

    Args:
        database_session: The session of the seed.
        authority_id: The authority that owns the source.
        title: The title, already trimmed.

    Returns:
        The id of the source, or `None` when there is none.
    """
    return await database_session.scalar(
        select(KnowledgeSource.id)
        .where(
            KnowledgeSource.authority_id == authority_id,
            KnowledgeSource.source_type == KnowledgeSourceType.TEXT,
            KnowledgeSource.title == title,
        )
        .order_by(KnowledgeSource.created_at, KnowledgeSource.id)
        .limit(1)
    )


async def get_source_by_id_for_update(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> KnowledgeSource | None:
    """Load one source and lock its row (API_DESIGN §5.3).

    `FOR UPDATE` holds the row until the transaction of the request ends. So
    the worker cannot start the source between our check and our change, and
    the old values of the audit entry are right.

    Args:
        database_session: The session of the current request.
        knowledge_source_id: The id of the source.

    Returns:
        The source with its newest saved values, or `None` when no row has
        this id.
    """
    # `populate_existing`: the session may have read this row before the lock.
    # Without it, SQLAlchemy would keep the older values of that object.
    return await database_session.scalar(
        select(KnowledgeSource)
        .where(KnowledgeSource.id == knowledge_source_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


# These values describe the chunks of a source, so they go with its chunks.
_VALUES_WITHOUT_CHUNKS: Final[Mapping[str, None]] = MappingProxyType(
    dict.fromkeys(
        (
            "content_hash",
            "embedding_model",
            "documents_kept_since",
            "page_count",
            "empty_page_count",
            "skipped_document_count",
        )
    )
)


async def update_source_and_restart_indexing(
    database_session: AsyncSession,
    *,
    knowledge_source: KnowledgeSource,
    changed_values: Mapping[str, object],
) -> KnowledgeSource | None:
    """Save new values and put the source back to `pending` (API_DESIGN §5.3).

    The old hash goes too: with it, the worker could think that the text is
    the same and keep no chunks at all. The three counts describe the deleted
    chunks, so they go as well. `last_indexed_at` stays, because it only tells
    the admin when the source was indexed last.

    Args:
        database_session: The session that loaded and locked the source.
        knowledge_source: The locked source.
        changed_values: The new values by column name, already checked.

    Returns:
        The changed source, or `None` when the authority has the new address
        already.

    Raises:
        IntegrityError: Another constraint fails.
    """
    new_values = {
        **changed_values,
        **_VALUES_WITHOUT_CHUNKS,
        "indexing_status": IndexingStatus.PENDING,
        "error_code": None,
        "work_start_count": 0,
        "next_crawl_at": None,
    }
    try:
        async with database_session.begin_nested():
            for column_name, new_value in new_values.items():
                setattr(knowledge_source, column_name, new_value)
            await database_session.flush()
    except IntegrityError as error:
        # `error.orig` holds only the database message. Neither text is logged.
        if _SOURCE_URL_UNIQUE_INDEX_NAME not in str(error.orig):
            raise
        return None
    return knowledge_source


async def restart_indexing(
    database_session: AsyncSession, knowledge_source: KnowledgeSource
) -> None:
    """Put a source back to `pending` with the same content (API_DESIGN §5.3).

    The chunks and the hash stay, so unchanged content costs nothing.

    Args:
        database_session: The session that loaded and locked the source.
        knowledge_source: The locked source.
    """
    knowledge_source.indexing_status = IndexingStatus.PENDING
    knowledge_source.error_code = None
    knowledge_source.work_start_count = 0
    await database_session.flush()


async def restart_due_web_pages(
    database_session: AsyncSession, *, now: datetime, limit: int
) -> list[UUID]:
    """Put the web pages that must be read again back to `pending` (RAG §10).

    Chunks, hash and counts stay until a run saves something new.
    `next_crawl_at` moves on at once: without this, a worker that dies in
    every try would bring the page back in every hour.

    Args:
        database_session: The session of the job.
        now: The current time.
        limit: How many pages to take at most.

    Returns:
        The ids of the pages, the one that waits longest first.
    """
    # A failed page without a planned time is due one day after its last
    # change. `pending` and `processing` belong to the job for stuck work.
    due_since = func.coalesce(
        KnowledgeSource.next_crawl_at,
        KnowledgeSource.updated_at + RECRAWL_WAIT_AFTER_FAILURE,
    )
    # `skip_locked`: a row that an admin or a second job holds is in use. When
    # the other transaction ends first, Postgres checks the status again.
    result = await database_session.scalars(
        select(KnowledgeSource.id)
        .where(
            KnowledgeSource.source_type == KnowledgeSourceType.URL,
            or_(
                KnowledgeSource.indexing_status == IndexingStatus.FAILED,
                and_(
                    KnowledgeSource.indexing_status == IndexingStatus.INDEXED,
                    KnowledgeSource.next_crawl_at.is_not(None),
                ),
            ),
            due_since <= now,
        )
        .order_by(due_since, KnowledgeSource.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    knowledge_source_ids = list(result)
    await database_session.execute(
        update(KnowledgeSource)
        .where(KnowledgeSource.id.in_(knowledge_source_ids))
        .values(
            indexing_status=IndexingStatus.PENDING,
            error_code=None,
            work_start_count=0,
            next_crawl_at=now + RECRAWL_WAIT_AFTER_FAILURE,
        )
        .execution_options(synchronize_session=False)
    )
    return knowledge_source_ids


@dataclass(frozen=True, kw_only=True)
class RestartCounts:
    """What the command `reindex_all_sources` found (RAG §10).

    Attributes:
        restarted: The sources that wait now and did not wait before.
        already_waiting: The sources that waited already without a hash.
        processing: The sources that the worker reads now. They stay as
            they are.
    """

    restarted: int
    already_waiting: int
    processing: int


async def restart_all_sources(database_session: AsyncSession) -> RestartCounts:
    """Put all sources back to `pending` and clear their hash (RAG §10).

    Without a hash, every source is embedded again. The chunks stay until then.
    A source that waits already without a hash is not written again, or a
    second run would start its waiting time for the job for stuck work anew.

    Args:
        database_session: The session of the command.

    Returns:
        The number of sources in each group.
    """
    is_waiting_without_hash = and_(
        KnowledgeSource.indexing_status == IndexingStatus.PENDING,
        KnowledgeSource.content_hash.is_(None),
    )
    result = await database_session.execute(
        update(KnowledgeSource)
        .where(
            KnowledgeSource.indexing_status != IndexingStatus.PROCESSING,
            not_(is_waiting_without_hash),
        )
        .values(
            indexing_status=IndexingStatus.PENDING,
            error_code=None,
            work_start_count=0,
            content_hash=None,
        )
        .returning(KnowledgeSource.id)
        .execution_options(synchronize_session=False)
    )
    restarted = len(result.scalars().all())
    counts = await database_session.execute(
        select(
            func.count().filter(is_waiting_without_hash),
            func.count().filter(
                KnowledgeSource.indexing_status == IndexingStatus.PROCESSING
            ),
        )
    )
    waiting, processing = counts.one()
    return RestartCounts(
        restarted=restarted,
        already_waiting=waiting - restarted,
        processing=processing,
    )


async def remove_all_content(
    database_session: AsyncSession, knowledge_source: KnowledgeSource
) -> None:
    """Delete the chunks of a source and every value that describes them.

    Args:
        database_session: The session that locked the source.
        knowledge_source: The locked source.
    """
    await delete_chunks_of_source(database_session, knowledge_source.id)
    for column_name, empty_value in _VALUES_WITHOUT_CHUNKS.items():
        setattr(knowledge_source, column_name, empty_value)
    await database_session.flush()


async def list_storage_paths(
    database_session: AsyncSession, *, among: Collection[str] | None = None
) -> set[str]:
    """List the files that a source names (SECURITY §7).

    Args:
        database_session: The session of the job.
        among: Ask only for these paths; `None` asks for all.

    Returns:
        The paths.
    """
    statement = select(KnowledgeSource.storage_path).where(
        KnowledgeSource.storage_path.is_not(None)
    )
    if among is not None:
        statement = statement.where(KnowledgeSource.storage_path.in_(among))
    storage_paths = await database_session.scalars(statement)
    return {storage_path for storage_path in storage_paths if storage_path is not None}


async def delete_chunks_of_source(
    database_session: AsyncSession,
    knowledge_source_id: UUID,
    *,
    kept_document_urls: Collection[str] = (),
) -> None:
    """Delete the chunks of one source, so no search finds the old text.

    Args:
        database_session: The session that locked the source.
        knowledge_source_id: The id of the source.
        kept_document_urls: The linked PDFs whose chunks stay. By default no
            chunk stays.
    """
    await database_session.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.knowledge_source_id == knowledge_source_id,
            # In SQL, a comparison with NULL is never true. Without the first
            # part, a chunk without an address would stay for ever.
            or_(
                KnowledgeChunk.document_url.is_(None),
                KnowledgeChunk.document_url.not_in(kept_document_urls),
            ),
        )
    )


async def list_document_urls(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> set[str]:
    """List the addresses that the chunks of one source come from.

    Args:
        database_session: The session of the task.
        knowledge_source_id: The id of the source.

    Returns:
        Each address once. A chunk without an address is left out.
    """
    document_urls = await database_session.scalars(
        select(KnowledgeChunk.document_url)
        .where(KnowledgeChunk.knowledge_source_id == knowledge_source_id)
        .distinct()
    )
    return {document_url for document_url in document_urls if document_url is not None}


@dataclass(frozen=True, kw_only=True)
class NewKnowledgeChunk:
    """One new chunk with its vector.

    Attributes:
        document_url: The page or the linked PDF of the chunk, or `None` for
            an uploaded file and a text.
        text_chunk: The text with its section, page number and size.
        embedding: The vector of the text.
    """

    document_url: str | None
    text_chunk: TextChunk
    embedding: Sequence[float] = field(repr=False)


# One statement with thousands of vectors would need them all twice in memory.
_CHUNKS_PER_INSERT: Final = 200


async def add_chunks(
    database_session: AsyncSession,
    *,
    knowledge_source: KnowledgeSource,
    new_chunks: Sequence[NewKnowledgeChunk],
) -> None:
    """Save the new chunks of one source, after its old ones were deleted.

    A chunk can never be updated, so kept chunks also keep their positions.
    The new chunks get the free positions, in their order.

    Args:
        database_session: The session that locked the source.
        knowledge_source: The locked source.
        new_chunks: The chunks in reading order.
    """
    kept_positions = set(
        await database_session.scalars(
            select(KnowledgeChunk.chunk_position).where(
                KnowledgeChunk.knowledge_source_id == knowledge_source.id
            )
        )
    )
    free_positions = (
        position for position in itertools.count() if position not in kept_positions
    )
    for chunk_batch in itertools.batched(new_chunks, _CHUNKS_PER_INSERT, strict=False):
        await database_session.execute(
            insert(KnowledgeChunk),
            [
                {
                    "knowledge_source_id": knowledge_source.id,
                    "authority_id": knowledge_source.authority_id,
                    "chunk_position": next(free_positions),
                    "content": new_chunk.text_chunk.content,
                    # The vector type of pgvector takes only a list.
                    "embedding": list(new_chunk.embedding),
                    "document_url": new_chunk.document_url,
                    "page_number": new_chunk.text_chunk.page_number,
                    "section_title": new_chunk.text_chunk.section_title,
                    "token_count": new_chunk.text_chunk.token_count,
                }
                for new_chunk in chunk_batch
            ],
            # Write empty values too, so one statement fits for all rows.
            execution_options={"render_nulls": True},
        )


@dataclass(frozen=True, kw_only=True)
class IndexingResult:
    """What a good indexing saves in the row of its source (DATA_MODEL §3.3).

    Attributes:
        content_hash: The hash over all documents.
        indexed_at: The time of the save.
        next_crawl_at: When the page is read again; only for a web page.
        page_count: The pages of all PDFs, or `None` without a PDF.
        empty_page_count: Those of them without any text.
        skipped_document_count: The linked PDFs that were skipped; only for a
            web page.
        embedding_model: The full name of the model of all its vectors.
        documents_kept_since: Since when a linked PDF lives only from old
            chunks, or `None` when no PDF is kept.
    """

    content_hash: str
    indexed_at: datetime
    next_crawl_at: datetime | None
    page_count: int | None
    empty_page_count: int | None
    skipped_document_count: int | None
    embedding_model: str | None
    documents_kept_since: datetime | None


async def save_indexing_result(
    database_session: AsyncSession,
    knowledge_source: KnowledgeSource,
    indexing_result: IndexingResult,
) -> None:
    """Set a source to `indexed` with everything that belongs to it.

    Args:
        database_session: The session that locked the source and saved its
            chunks.
        knowledge_source: The locked source.
        indexing_result: The values.
    """
    knowledge_source.indexing_status = IndexingStatus.INDEXED
    knowledge_source.error_code = None
    knowledge_source.content_hash = indexing_result.content_hash
    knowledge_source.last_indexed_at = indexing_result.indexed_at
    knowledge_source.next_crawl_at = indexing_result.next_crawl_at
    knowledge_source.page_count = indexing_result.page_count
    knowledge_source.empty_page_count = indexing_result.empty_page_count
    knowledge_source.skipped_document_count = indexing_result.skipped_document_count
    knowledge_source.embedding_model = indexing_result.embedding_model
    knowledge_source.documents_kept_since = indexing_result.documents_kept_since
    await database_session.flush()


async def delete_source(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> None:
    """Delete one source (DATA_MODEL §3.3).

    The database deletes its chunks with it. Its token usages stay and lose
    only the link to the source.

    Args:
        database_session: The session that locked the source.
        knowledge_source_id: The id of the source.
    """
    await database_session.execute(
        delete(KnowledgeSource).where(KnowledgeSource.id == knowledge_source_id)
    )


async def get_application_setting(
    database_session: AsyncSession, setting_key: str
) -> ApplicationSetting | None:
    """Load one global setting (API_DESIGN §5.4).

    Args:
        database_session: The session of the current request or task.
        setting_key: The name of the setting.

    Returns:
        The setting, or `None` when nobody has saved it yet.
    """
    return await database_session.scalar(
        select(ApplicationSetting).where(ApplicationSetting.setting_key == setting_key)
    )


async def insert_missing_application_setting(
    database_session: AsyncSession, setting_key: str, *, default_value: int
) -> bool:
    """Save one global setting only when it has no row yet (DATA_MODEL §12).

    Args:
        database_session: The session of the current request or of the seed.
        setting_key: The name of the setting.
        default_value: The value of the new row.

    Returns:
        Whether the row is new. An existing value is never changed.
    """
    inserted_setting_key = await database_session.scalar(
        insert(ApplicationSetting)
        .values(setting_key=setting_key, setting_value=default_value)
        .on_conflict_do_nothing(index_elements=[ApplicationSetting.setting_key])
        .returning(ApplicationSetting.setting_key)
    )
    return inserted_setting_key is not None


async def lock_application_setting(
    database_session: AsyncSession, setting_key: str, *, default_value: int
) -> ApplicationSetting:
    """Lock one global setting before a change; make its row when it is missing.

    A missing row cannot be locked. So the default is saved first, and the
    second of two parallel requests waits here for the first one.

    Args:
        database_session: The session of the current request.
        setting_key: The name of the setting.
        default_value: The value that holds without a row.

    Returns:
        The locked setting with its newest saved value.
    """
    await insert_missing_application_setting(
        database_session, setting_key, default_value=default_value
    )
    # `populate_existing`: the session may know an older value of this row.
    locked_settings = await database_session.scalars(
        select(ApplicationSetting)
        .where(ApplicationSetting.setting_key == setting_key)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return locked_settings.one()


async def count_chunks_by_source(
    database_session: AsyncSession, knowledge_source_ids: Collection[UUID]
) -> dict[UUID, int]:
    """Count the chunks of many sources with one query (API_DESIGN §5.3).

    Args:
        database_session: The session of the current request.
        knowledge_source_ids: The sources to count for.

    Returns:
        The number of chunks by source. A source without a chunk is missing.
    """
    result = await database_session.execute(
        select(KnowledgeChunk.knowledge_source_id, func.count())
        .where(KnowledgeChunk.knowledge_source_id.in_(knowledge_source_ids))
        .group_by(KnowledgeChunk.knowledge_source_id)
    )
    return {
        knowledge_source_id: chunk_count for knowledge_source_id, chunk_count in result
    }


async def list_existing_chunk_ids(
    database_session: AsyncSession, chunk_ids: Collection[UUID]
) -> set[UUID]:
    """Tell which chunks still exist, with one query for all.

    Args:
        database_session: The session of the caller.
        chunk_ids: The chunks that an answer was based on.

    Returns:
        The ids that are still in the table.
    """
    result = await database_session.scalars(
        select(KnowledgeChunk.id).where(KnowledgeChunk.id.in_(chunk_ids))
    )
    return set(result)


async def list_chunks_with_source_titles(
    database_session: AsyncSession, chunk_ids: Collection[UUID]
) -> list[tuple[KnowledgeChunk, str]]:
    """Load chunks by their ids, with the title of their source.

    The vector is not loaded, because no prompt needs it.

    Args:
        database_session: The session of the caller.
        chunk_ids: The chunks that an earlier step has used.

    Returns:
        The chunks that still exist, in no fixed order.
    """
    result = await database_session.execute(
        select(KnowledgeChunk, KnowledgeSource.title)
        .options(defer(KnowledgeChunk.embedding, raiseload=True))
        .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.knowledge_source_id)
        .where(KnowledgeChunk.id.in_(chunk_ids))
    )
    return [(row[0], row[1]) for row in result]


# The search (RAG §6.1).


@dataclass(frozen=True, kw_only=True)
class SearchScope:
    """Which chunks a search may use (RAG §6.1, "Searchable source").

    Attributes:
        authority_id: Only the chunks of this authority. An MCP client can send
            it, so `repr` does not show it (SECURITY §15).
        embedding_model_name: The full name of the current embedding model.
            Vectors of two models cannot be compared.
        oldest_web_page_time: A web page that was indexed before this time is
            too old to trust.
    """

    authority_id: UUID = field(repr=False)
    embedding_model_name: str
    oldest_web_page_time: datetime


@dataclass(frozen=True, kw_only=True)
class FoundChunk:
    """One chunk with everything that a prompt and a source list need.

    Attributes:
        chunk_id: The id of the chunk.
        knowledge_source_id: The id of its source.
        source_title: The title of the source.
        source_url: The address of a web page; `None` for a PDF and a text.
        section_title: The headings above the text, when it has some.
        document_url: The page or the linked PDF where the text comes from.
        page_number: The page in a PDF.
        content: The text of the chunk.
        chunk_position: The place of the chunk in its source.
        similarity: 1 minus the cosine distance to the nearest query.
    """

    chunk_id: UUID
    knowledge_source_id: UUID
    source_title: str
    source_url: str | None
    section_title: str | None
    document_url: str | None
    page_number: int | None
    content: str = field(repr=False)
    chunk_position: int
    similarity: float


def _keep_chunks_of_searchable_sources[*Columns](
    statement: Select[*Columns],
    *,
    embedding_model_name: str,
    oldest_web_page_time: datetime,
) -> Select[*Columns]:
    # The only place that decides which chunks a search may use. The status of
    # the source is no rule. A NULL is never equal and never larger, so a source
    # without a model or without a time is left out.
    return statement.join_from(
        KnowledgeChunk,
        KnowledgeSource,
        KnowledgeSource.id == KnowledgeChunk.knowledge_source_id,
    ).where(
        KnowledgeSource.embedding_model == embedding_model_name,
        or_(
            KnowledgeSource.source_type != KnowledgeSourceType.URL,
            KnowledgeSource.last_indexed_at >= oldest_web_page_time,
        ),
    )


def _keep_searchable_chunks[*Columns](
    statement: Select[*Columns], search_scope: SearchScope
) -> Select[*Columns]:
    return _keep_chunks_of_searchable_sources(
        statement,
        embedding_model_name=search_scope.embedding_model_name,
        oldest_web_page_time=search_scope.oldest_web_page_time,
    ).where(KnowledgeChunk.authority_id == search_scope.authority_id)


# The order of chunks with equal values: by the place where a reader finds them.
# The random id decides only between two sources with the same title and address.
# "C" compares the characters by their number, as Python does.
_TIE_COLUMNS: Final = (
    collate(KnowledgeSource.title, "C").label("title"),
    collate(func.coalesce(KnowledgeSource.source_url, ""), "C").label("source_url"),
    KnowledgeChunk.chunk_position.label("chunk_position"),
    KnowledgeChunk.id.label("chunk_id"),
)


def _build_cosine_distance(query_vector: Sequence[float]) -> ColumnElement[float]:
    # The vector type of pgvector takes only a list.
    return KnowledgeChunk.embedding.op("<=>", return_type=Float())(list(query_vector))


async def has_searchable_chunk(
    database_session: AsyncSession, search_scope: SearchScope
) -> bool:
    """Tell whether an authority has at least one searchable source (RAG §6.1).

    Args:
        database_session: The session of the search.
        search_scope: The authority and the rules.

    Returns:
        True when a search has something to look at.
    """
    searchable_chunks = _keep_searchable_chunks(select(KnowledgeChunk.id), search_scope)
    result = await database_session.execute(select(searchable_chunks.exists()))
    return result.scalar_one()


@dataclass(frozen=True, kw_only=True)
class SearchableSourceRow:
    """One source that a search can use.

    Attributes:
        authority_id: The authority of its chunks.
        title: The title of the source.
        source_url: The address of a web page; `None` for a PDF and a text.
        last_indexed_at: When the source was indexed last.
    """

    authority_id: UUID
    title: str
    source_url: str | None
    last_indexed_at: datetime | None


async def list_searchable_sources(
    database_session: AsyncSession,
    *,
    authority_ids: Collection[UUID],
    embedding_model_name: str,
    oldest_web_page_time: datetime,
) -> list[SearchableSourceRow]:
    """List the sources with at least one searchable chunk (RAG §6.1).

    It is one query for all authorities together.

    Args:
        database_session: The session of the caller.
        authority_ids: The authorities.
        embedding_model_name: The full name of the current embedding model.
        oldest_web_page_time: Web pages from before this time are left out.

    Returns:
        The sources, sorted by title and address.
    """
    # The join gives one row for each chunk, and the group makes one of them.
    # The id is the group, because two sources can have the same title.
    result = await database_session.execute(
        _keep_chunks_of_searchable_sources(
            select(
                KnowledgeChunk.authority_id,
                KnowledgeSource.title,
                KnowledgeSource.source_url,
                KnowledgeSource.last_indexed_at,
            ),
            embedding_model_name=embedding_model_name,
            oldest_web_page_time=oldest_web_page_time,
        )
        .where(KnowledgeChunk.authority_id.in_(authority_ids))
        .group_by(KnowledgeSource.id, KnowledgeChunk.authority_id)
        .order_by(
            collate(KnowledgeSource.title, "C"),
            collate(func.coalesce(KnowledgeSource.source_url, ""), "C"),
        )
    )
    return [
        SearchableSourceRow(
            authority_id=authority_id,
            title=title,
            source_url=source_url,
            last_indexed_at=last_indexed_at,
        )
        for authority_id, title, source_url, last_indexed_at in result
    ]


async def find_nearest_chunks(
    database_session: AsyncSession,
    search_scope: SearchScope,
    *,
    query_vector: Sequence[float],
    limit: int,
) -> list[UUID]:
    """Find the chunks whose vectors are nearest to one query (RAG §6.1 step 2).

    The search is exact: it measures every searchable chunk of the authority.
    The HNSW index looks at the chunks of all authorities first and filters
    then, so it can miss most or all chunks of a small authority (MEMORY D-332).

    Args:
        database_session: The session of the search.
        search_scope: The authority and the rules.
        query_vector: The vector of the query.
        limit: How many chunks to find at most.

    Returns:
        The ids of the chunks, the nearest first.
    """
    # `MATERIALIZED` makes Postgres finish this part before it sorts. The index
    # can only serve a sort, so it cannot be used here.
    searchable_chunks = (
        _keep_searchable_chunks(
            select(
                _build_cosine_distance(query_vector).label("distance"), *_TIE_COLUMNS
            ),
            search_scope,
        )
        .cte("searchable_chunks")
        .prefix_with("MATERIALIZED")
    )
    chunk_ids = await database_session.scalars(
        select(searchable_chunks.c.chunk_id)
        .order_by(
            searchable_chunks.c.distance,
            searchable_chunks.c.title,
            searchable_chunks.c.source_url,
            searchable_chunks.c.chunk_position,
            searchable_chunks.c.chunk_id,
        )
        .limit(limit)
    )
    return list(chunk_ids)


def _build_any_word_query(search_query: str) -> ColumnElement[object]:
    # Postgres cuts the query into its German word stems, as it does with the
    # chunks. They are joined with OR: `websearch_to_tsquery` wants all words in
    # one chunk. The stems are quoted, so no character of the query can become a
    # part of the syntax. Without a stem the result is NULL and finds nothing.
    #
    # "SGB-5" gives the stems "sgb" and "-5". The second text without hyphens
    # adds the "5", so "SGB 5" is found too.
    stems = func.unnest(
        func.tsvector_to_array(
            func.to_tsvector(
                literal_column("'pg_catalog.german'::regconfig"),
                f"{search_query} {search_query.replace('-', ' ')}",
            )
        ),
        type_=Text,
    ).column_valued("stem")
    escaped_stem = func.replace(func.replace(stems, "\\", "\\\\"), "'", "''")
    quoted_stem = func.concat("'", escaped_stem, "'")
    return select(cast(func.string_agg(quoted_stem, " | "), TSQUERY)).scalar_subquery()


async def find_chunks_with_words(
    database_session: AsyncSession,
    search_scope: SearchScope,
    *,
    search_query: str,
    limit: int,
) -> list[UUID]:
    """Find the chunks that have words of one query (RAG §6.1 step 3).

    One word is enough. `ts_rank` puts a chunk with more different words before
    a chunk that repeats one word. It gets no option for the length of a chunk:
    each of them puts short chunks with fewer words first (MEMORY D-332).

    Args:
        database_session: The session of the search.
        search_scope: The authority and the rules.
        search_query: The cleaned query. Quotes, minus and "or" are normal text.
        limit: How many chunks to find at most.

    Returns:
        The ids of the chunks, the best first. Empty when the query has only
        words such as "der" and "und".
    """
    any_word_query = _build_any_word_query(search_query)
    search_vector = KnowledgeChunk.content_search_vector
    result = await database_session.execute(
        _keep_searchable_chunks(select(KnowledgeChunk.id), search_scope)
        .where(search_vector.bool_op("@@")(any_word_query))
        .order_by(func.ts_rank(search_vector, any_word_query).desc(), *_TIE_COLUMNS)
        .limit(limit)
    )
    return list(result.scalars())


async def load_found_chunks(
    database_session: AsyncSession,
    chunk_ids: Collection[UUID],
    *,
    query_vectors: Sequence[Sequence[float]],
) -> list[FoundChunk]:
    """Load chunks with their source and their best similarity (RAG §6.1).

    Every chunk gets its real similarity, also one that only the full-text
    search has found.

    Args:
        database_session: The session that found the chunks. In one snapshot,
            none of them can be gone.
        chunk_ids: The ids of the chunks.
        query_vectors: The vectors of all queries, at least one.

    Returns:
        The chunks in no fixed order.
    """
    nearest_distance = func.least(*map(_build_cosine_distance, query_vectors))
    result = await database_session.execute(
        select(
            KnowledgeChunk.id,
            KnowledgeChunk.knowledge_source_id,
            KnowledgeSource.title,
            KnowledgeSource.source_url,
            KnowledgeChunk.section_title,
            KnowledgeChunk.document_url,
            KnowledgeChunk.page_number,
            KnowledgeChunk.content,
            KnowledgeChunk.chunk_position,
            nearest_distance.label("nearest_distance"),
        )
        .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.knowledge_source_id)
        .where(KnowledgeChunk.id.in_(chunk_ids))
    )
    return [
        FoundChunk(
            chunk_id=row.id,
            knowledge_source_id=row.knowledge_source_id,
            source_title=row.title,
            source_url=row.source_url,
            section_title=row.section_title,
            document_url=row.document_url,
            page_number=row.page_number,
            content=row.content,
            chunk_position=row.chunk_position,
            similarity=1 - row.nearest_distance,
        )
        for row in result
    ]
