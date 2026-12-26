"""Finds the official texts that fit to a letter or a question (RAG §6.1).

The search has two parts: the vector search finds texts with a similar meaning,
and the German full-text search finds texts with the same words. The fusion puts
both lists together (MEMORY D-332).

The work has three steps, and no transaction is open during the second one:

1. Ask the database whether the authority has a searchable source.
2. Embed the queries. This part costs money.
3. Search and load everything in one snapshot of the database. A source can be
   indexed again at any time, so a chunk that was found could else be gone
   before its text is loaded.

The queries come from a letter. So nothing here writes a log line, and no
`repr` shows a query, a text or a vector (SECURITY §15).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.database import open_read_only_snapshot
from app.features.knowledge import repository
from app.features.knowledge.application_settings_service import (
    get_recrawl_interval_days,
)
from app.features.knowledge.constants import (
    MIN_WEB_PAGE_AGE_LIMIT,
    WEB_PAGE_AGE_RESERVE,
)
from app.features.knowledge.embedding import UsedTokens, embed_queries
from app.features.knowledge.repository import FoundChunk, SearchScope
from app.features.knowledge.search_query_cleaning import clean_search_queries
from app.integrations.embeddings.model import EmbeddingModel


@dataclass(frozen=True, kw_only=True)
class SearchRules:
    """The numbers of the search (RAG §6.1).

    Attributes:
        candidates_per_method: How many chunks each query gets from each of the
            two searches.
        rrf_k: The constant of the fusion.
        min_similarity: Below this similarity of the best chunk, the retrieval
            is weak. A value exactly at the limit is not weak.
    """

    candidates_per_method: int
    rrf_k: int
    min_similarity: float

    @classmethod
    def from_settings(cls, settings: Settings) -> SearchRules:
        """Take the numbers from the settings.

        Args:
            settings: The app settings.

        Returns:
            The rules.
        """
        return cls(
            candidates_per_method=settings.retrieval_candidates_per_method,
            rrf_k=settings.rrf_k,
            min_similarity=settings.retrieval_min_similarity,
        )


@dataclass(frozen=True, kw_only=True)
class KnowledgeSearchResult:
    """What the search found (RAG §6.1).

    Attributes:
        chunks: The best chunks in reading order: the source with the best
            chunk first, and the chunks of one source in the order of its text.
        is_weak: The sources say little or nothing about the queries. The chunks
            are there all the same, and the caller decides (RAG §8.2).
        has_searchable_source: Whether the authority has a source to search in.
        embedding_tokens: The paid tokens of the queries. The caller records
            them, because only the caller knows for whom the search was.
    """

    chunks: tuple[FoundChunk, ...]
    is_weak: bool
    has_searchable_source: bool
    embedding_tokens: int


async def search_knowledge(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    authority_id: UUID,
    search_queries: Sequence[str],
    chunk_count: int,
    embedding_model: EmbeddingModel,
    search_rules: SearchRules,
    now: datetime,
    used_tokens: UsedTokens | None = None,
) -> KnowledgeSearchResult:
    """Search the official sources of one authority (RAG §6.1).

    It opens short transactions of its own. A transaction that the caller has
    open stays open while the provider works, so the caller should have none,
    and above all no lock.

    Args:
        session_factory: Gives the sessions for the two short transactions.
        authority_id: The authority of the letter or of the question.
        search_queries: The queries. They are cleaned here, also when the caller
            has done it already.
        chunk_count: How many chunks the caller wants at most.
        embedding_model: The current model. Only sources with its vectors are
            searched.
        search_rules: The numbers of the search.
        now: The current time, for the age of web pages.
        used_tokens: Gets the paid tokens at once, so the caller can record
            them also after an error.

    Returns:
        The chunks and what the caller must know about them. Without a query or
        a searchable source it is empty and weak, and no model was called.

    Raises:
        BrokenApplicationSettingError: The saved re-crawl interval is broken.
        EmbeddingProviderUnavailableError: The provider failed twice.
        EmbeddingRequestRefusedError: The provider refused the request, for
            example because a query is too long. Nothing is cut silently.
        EmbeddingAnswerInvalidError: The answer does not fit the request.
    """
    cleaned_queries = clean_search_queries(search_queries)

    async with open_read_only_snapshot(session_factory) as database_session:
        search_scope = await _build_search_scope(
            database_session, authority_id, embedding_model.full_name, now
        )
        has_searchable_source = await repository.has_searchable_chunk(
            database_session, search_scope
        )
    if not cleaned_queries or not has_searchable_source:
        return KnowledgeSearchResult(
            chunks=(),
            is_weak=True,
            has_searchable_source=has_searchable_source,
            embedding_tokens=0,
        )

    embedded_queries = await embed_queries(
        embedding_model.provider,
        embedding_model.model_name,
        cleaned_queries,
        used_tokens=used_tokens,
    )

    async with open_read_only_snapshot(session_factory) as database_session:
        rankings = await _run_searches(
            database_session,
            search_scope,
            list(zip(cleaned_queries, embedded_queries.vectors, strict=True)),
            search_rules.candidates_per_method,
        )
        scores = fuse_rankings(rankings, rrf_k=search_rules.rrf_k)
        found_chunks = await repository.load_found_chunks(
            database_session, scores.keys(), query_vectors=embedded_queries.vectors
        )

    best_chunks = select_best_chunks(found_chunks, scores, chunk_count=chunk_count)
    return KnowledgeSearchResult(
        chunks=tuple(sort_for_reading(best_chunks)),
        is_weak=is_weak_retrieval(
            best_chunks, min_similarity=search_rules.min_similarity
        ),
        # The vector search finds every searchable chunk when there are few. So
        # nothing found means that the last source is gone since the first step.
        has_searchable_source=bool(found_chunks),
        embedding_tokens=embedded_queries.input_tokens,
    )


async def _build_search_scope(
    database_session: AsyncSession,
    authority_id: UUID,
    embedding_model_name: str,
    now: datetime,
) -> SearchScope:
    # A healthy page is read again before the limit, so it never disappears
    # from the search (MEMORY K-120).
    recrawl_interval = timedelta(days=await get_recrawl_interval_days(database_session))
    age_limit = max(MIN_WEB_PAGE_AGE_LIMIT, recrawl_interval + WEB_PAGE_AGE_RESERVE)
    return SearchScope(
        authority_id=authority_id,
        embedding_model_name=embedding_model_name,
        oldest_web_page_time=now - age_limit,
    )


async def _run_searches(
    database_session: AsyncSession,
    search_scope: SearchScope,
    embedded_queries: Sequence[tuple[str, Sequence[float]]],
    limit: int,
) -> list[list[UUID]]:
    # Two lists for each query: one of each method.
    rankings: list[list[UUID]] = []
    for search_query, query_vector in embedded_queries:
        rankings.append(
            await repository.find_nearest_chunks(
                database_session, search_scope, query_vector=query_vector, limit=limit
            )
        )
        rankings.append(
            await repository.find_chunks_with_words(
                database_session, search_scope, search_query=search_query, limit=limit
            )
        )
    return rankings


def fuse_rankings(
    rankings: Iterable[Sequence[UUID]], *, rrf_k: int
) -> dict[UUID, Fraction]:
    """Put several result lists together (Reciprocal Rank Fusion, RAG §6.1).

    A chunk gets 1 / (`rrf_k` + rank) from each list that has it. So a chunk in
    the middle of many lists can win against the first one of a single list.

    Args:
        rankings: The lists, each with the best chunk first.
        rrf_k: The constant of the fusion.

    Returns:
        The score of every chunk. They are exact fractions: with decimal
        numbers, the order of the sum could make two equal scores different.
    """
    scores: dict[UUID, Fraction] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, Fraction(0)) + Fraction(
                1, rrf_k + rank
            )
    return scores


def select_best_chunks(
    found_chunks: Iterable[FoundChunk],
    scores: Mapping[UUID, Fraction],
    *,
    chunk_count: int,
) -> list[FoundChunk]:
    """Take the chunks with the best scores, each content only once.

    Two sources of an authority can link the same PDF. Its text must not take
    two of the few places.

    Args:
        found_chunks: The loaded chunks.
        scores: The score of every chunk.
        chunk_count: How many chunks to take at most.

    Returns:
        The best chunk first. Equal scores are ordered by the similarity, then
        by title, address and position, so the same data gives the same result.
    """

    def build_sort_key(chunk: FoundChunk) -> tuple[object, ...]:
        return (
            -scores[chunk.chunk_id],
            -chunk.similarity,
            chunk.source_title,
            chunk.source_url or "",
            chunk.chunk_position,
            chunk.chunk_id,
        )

    # The first chunk with a content is the best one, so it stays.
    chunk_by_content: dict[str, FoundChunk] = {}
    for chunk in sorted(found_chunks, key=build_sort_key):
        chunk_by_content.setdefault(chunk.content, chunk)
    return list(chunk_by_content.values())[:chunk_count]


def sort_for_reading(best_chunks: Sequence[FoundChunk]) -> list[FoundChunk]:
    """Put the chunks of one source together, in the order of its text.

    Args:
        best_chunks: The selected chunks, the best one first.

    Returns:
        The same chunks. The source with the best chunk comes first.
    """
    source_places: dict[UUID, int] = {}
    for chunk in best_chunks:
        source_places.setdefault(chunk.knowledge_source_id, len(source_places))
    return sorted(
        best_chunks,
        key=lambda chunk: (
            source_places[chunk.knowledge_source_id],
            chunk.chunk_position,
        ),
    )


def is_weak_retrieval(
    best_chunks: Sequence[FoundChunk], *, min_similarity: float
) -> bool:
    """Tell whether the sources say too little about the queries (RAG §6.1).

    Args:
        best_chunks: The selected chunks.
        min_similarity: The limit. Exactly at the limit is not weak.

    Returns:
        True when nothing was selected or the best similarity is below the
        limit.
    """
    return (
        max((chunk.similarity for chunk in best_chunks), default=-1.0) < min_similarity
    )
