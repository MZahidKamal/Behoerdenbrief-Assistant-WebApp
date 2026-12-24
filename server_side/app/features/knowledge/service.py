"""Business rules of the knowledge sources, for admins (API_DESIGN §5.3).

The counts for the `authorities` feature are in `source_count_service.py`. That
module may not import another feature, and this one does (MEMORY D-218).
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PaginationParameters
from app.features.knowledge import repository
from app.features.knowledge.constants import IndexingStatus
from app.features.knowledge.exceptions import KnowledgeSourceNotFoundError
from app.features.knowledge.models import KnowledgeSource


@dataclass(frozen=True, kw_only=True)
class AdminKnowledgeSource:
    """One knowledge source in the admin view (API_DESIGN §5.3).

    It has no storage path: the place of a file is internal.

    Attributes:
        text_content: The text of a text source. Only `get_source` fills it,
            because it can have 200,000 characters.
        chunk_count: How many pieces of this source the search has.
    """

    id: UUID
    authority_id: UUID
    source_type: str
    title: str
    source_url: str | None
    text_content: str | None
    indexing_status: str
    error_code: str | None
    chunk_count: int
    last_indexed_at: datetime | None
    next_crawl_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class AdminKnowledgeSourcePage:
    """One page of the sources and the number of all matching sources."""

    knowledge_sources: list[AdminKnowledgeSource]
    total_items: int


async def _build_admin_sources(
    database_session: AsyncSession, knowledge_sources: Sequence[KnowledgeSource]
) -> list[AdminKnowledgeSource]:
    # One query counts the chunks of all sources together. The number of
    # queries must not grow with the number of sources (API_DESIGN §5.3).
    chunk_counts = await repository.count_chunks_by_source(
        database_session,
        [knowledge_source.id for knowledge_source in knowledge_sources],
    )
    return [
        AdminKnowledgeSource(
            id=knowledge_source.id,
            authority_id=knowledge_source.authority_id,
            source_type=knowledge_source.source_type,
            title=knowledge_source.title,
            source_url=knowledge_source.source_url,
            text_content=None,
            indexing_status=knowledge_source.indexing_status,
            error_code=knowledge_source.error_code,
            chunk_count=chunk_counts.get(knowledge_source.id, 0),
            last_indexed_at=knowledge_source.last_indexed_at,
            next_crawl_at=knowledge_source.next_crawl_at,
            created_at=knowledge_source.created_at,
            updated_at=knowledge_source.updated_at,
        )
        for knowledge_source in knowledge_sources
    ]


async def list_sources(
    database_session: AsyncSession,
    *,
    authority_id: UUID | None,
    indexing_status: IndexingStatus | None,
    pagination: PaginationParameters,
) -> AdminKnowledgeSourcePage:
    """Return one page of the sources, the newest first (PRD AD-04).

    Args:
        database_session: The session of the current request.
        authority_id: Only sources of this authority; `None` for all. An
            unknown authority has no sources, so the page is empty.
        indexing_status: Only sources with this status; `None` for all.
        pagination: The page that the admin wants.

    Returns:
        The page, without the texts.
    """
    total_items = await repository.count_sources(
        database_session, authority_id=authority_id, indexing_status=indexing_status
    )
    if pagination.is_beyond_last_page(total_items):
        return AdminKnowledgeSourcePage(knowledge_sources=[], total_items=total_items)
    knowledge_sources = await repository.list_sources(
        database_session,
        authority_id=authority_id,
        indexing_status=indexing_status,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return AdminKnowledgeSourcePage(
        knowledge_sources=await _build_admin_sources(
            database_session, knowledge_sources
        ),
        total_items=total_items,
    )


async def get_source(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> AdminKnowledgeSource:
    """Return one source with its text (PRD AD-04).

    Args:
        database_session: The session of the current request.
        knowledge_source_id: The id of the source.

    Returns:
        The source in the admin view.

    Raises:
        KnowledgeSourceNotFoundError: No source has this id.
    """
    knowledge_source = await repository.get_source_by_id(
        database_session, knowledge_source_id
    )
    if knowledge_source is None:
        raise KnowledgeSourceNotFoundError
    [admin_source] = await _build_admin_sources(database_session, [knowledge_source])
    return replace(admin_source, text_content=knowledge_source.text_content)
