"""Database queries of the `knowledge` feature (ARCHITECTURE §5)."""

from collections.abc import Collection, Mapping
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.features.knowledge.models import (
    ApplicationSetting,
    KnowledgeChunk,
    KnowledgeSource,
)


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


async def update_source_and_restart_indexing(
    database_session: AsyncSession,
    *,
    knowledge_source: KnowledgeSource,
    changed_values: Mapping[str, object],
) -> KnowledgeSource | None:
    """Save new values and put the source back to `pending` (API_DESIGN §5.3).

    The old hash goes too: with it, the worker could think that the text is
    the same and keep no chunks at all. `last_indexed_at` stays, because it
    only tells the admin when the source was indexed last.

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
        "indexing_status": IndexingStatus.PENDING,
        "error_code": None,
        "work_start_count": 0,
        "next_crawl_at": None,
        "content_hash": None,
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


async def delete_chunks_of_source(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> None:
    """Delete all chunks of one source, so no search finds the old text.

    Args:
        database_session: The session that locked the source.
        knowledge_source_id: The id of the source.
    """
    await database_session.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.knowledge_source_id == knowledge_source_id
        )
    )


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
    await database_session.execute(
        insert(ApplicationSetting)
        .values(setting_key=setting_key, setting_value=default_value)
        .on_conflict_do_nothing(index_elements=[ApplicationSetting.setting_key])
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
