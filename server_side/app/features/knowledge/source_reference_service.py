"""The sources of an answer, as the user sees them later (RAG §10).

An explanation and a chat answer store which chunks they were based on. The
knowledge can change after that, but the answer stays as it is. This module is
the only place that decides whether a stored source is still the current one.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository


@dataclass(frozen=True, kw_only=True)
class UsedSource:
    """One official source of an answer.

    Attributes:
        title: The title when the answer was written.
        url: The link, or `None` for a source without one.
        is_still_available: Whether the used chunk still exists. When it is
            gone, the source was changed or deleted, and the app shows "source
            updated".
    """

    title: str
    url: str | None
    is_still_available: bool


async def build_used_sources(
    database_session: AsyncSession,
    source_references_of_answers: Sequence[Sequence[Mapping[str, Any]]],
) -> list[tuple[UsedSource, ...]]:
    """Build the sources of many answers with at most one query.

    Args:
        database_session: The session of the caller.
        source_references_of_answers: The column `source_references` of each
            answer: objects with `knowledge_chunk_id`, `title` and `url`.

    Returns:
        The sources of each answer, both in the given order.
    """
    chunk_ids = {
        UUID(reference["knowledge_chunk_id"])
        for source_references in source_references_of_answers
        for reference in source_references
    }
    existing_chunk_ids = (
        await repository.list_existing_chunk_ids(database_session, chunk_ids)
        if chunk_ids
        else set()
    )
    return [
        tuple(
            UsedSource(
                title=reference["title"],
                url=reference["url"],
                is_still_available=(
                    UUID(reference["knowledge_chunk_id"]) in existing_chunk_ids
                ),
            )
            for reference in source_references
        )
        for source_references in source_references_of_answers
    ]
