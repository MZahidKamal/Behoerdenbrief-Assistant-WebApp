"""Database queries of the `knowledge` feature (ARCHITECTURE §5)."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge.constants import IndexingStatus
from app.features.knowledge.models import KnowledgeSource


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
