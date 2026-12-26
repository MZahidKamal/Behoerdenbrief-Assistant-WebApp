"""Count knowledge sources, for the `authorities` feature (ARCHITECTURE §5).

This part of the service is a module of its own, because the two features need
each other: `authorities` asks for these counts, and the other knowledge
services ask for authorities. This module never imports another feature, so the
imports can never run in a circle (MEMORY D-218). A test checks it.
"""

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository


@dataclass(frozen=True, kw_only=True)
class KnowledgeSourceCounts:
    """How many sources one authority has (API_DESIGN §5.2).

    Attributes:
        source_count: All sources, whatever their status.
        indexed_source_count: Only the sources with the status `indexed`. The
            search has rules of its own: it can also use a source with another
            status, and it leaves out an indexed one that is too old (RAG §6.1).
    """

    source_count: int
    indexed_source_count: int


async def count_knowledge_sources_by_authority(
    database_session: AsyncSession, authority_ids: Collection[UUID]
) -> dict[UUID, KnowledgeSourceCounts]:
    """Count the sources of many authorities, with one query for all of them.

    Args:
        database_session: The session of the current request.
        authority_ids: The authorities to count for.

    Returns:
        The counts of every given authority. Both are 0 when it has no source.
    """
    counted_sources = await repository.count_sources_by_authority(
        database_session, authority_ids
    )
    source_counts: dict[UUID, KnowledgeSourceCounts] = {}
    for authority_id in authority_ids:
        source_count, indexed_source_count = counted_sources.get(authority_id, (0, 0))
        source_counts[authority_id] = KnowledgeSourceCounts(
            source_count=source_count, indexed_source_count=indexed_source_count
        )
    return source_counts
