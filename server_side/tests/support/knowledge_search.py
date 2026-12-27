"""Helpers for the tests of the search in the knowledge sources (RAG §6.1).

Every vector is an arrow on paper (`build_embedding`). So the similarity of a
chunk and a query is the cosine of the angle between them, and a test can
calculate it by itself.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.database import create_session_factory
from app.core.search_rules import SearchRules
from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.features.knowledge.embedding import UsedTokens
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource
from app.features.knowledge.repository import SearchScope
from app.features.knowledge.retrieval import KnowledgeSearchResult, search_knowledge
from app.integrations.embeddings.base import EmbeddingProvider, EmbeddingResult
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.tools import ToolResources
from tests.factories.knowledge import (
    INVENTED_CONTENT_HASH,
    build_embedding,
    build_knowledge_chunk,
    build_knowledge_source,
)
from tests.support.database_rows import add_and_flush
from tests.support.dummy_tools import create_resources

# The invented time of every search.
SEARCH_TIME = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

# The name of the current model, as a source stores it.
CURRENT_MODEL_NAME = "fake/search-model"

# The tokens of every scripted answer.
ANSWER_TOKENS = 7

DEFAULT_SEARCH_RULES = SearchRules(
    candidates_per_method=20, rrf_k=60, min_similarity=0.5
)


def build_search_scope(authority_id: UUID) -> SearchScope:
    """Build the scope of a search that refuses no web page because of its age.

    Args:
        authority_id: The authority to search in.

    Returns:
        The scope with the current model.
    """
    return SearchScope(
        authority_id=authority_id,
        embedding_model_name=CURRENT_MODEL_NAME,
        oldest_web_page_time=datetime(2000, 1, 1, tzinfo=UTC),
    )


async def save_searchable_source(
    session: AsyncSession,
    authority_id: UUID,
    chunks: Sequence[tuple[str, float]],
    *,
    source_type: str = KnowledgeSourceType.TEXT,
    indexing_status: str = IndexingStatus.INDEXED,
    **column_values: object,
) -> tuple[KnowledgeSource, list[KnowledgeChunk]]:
    """Save a source that the search can use, with its chunks.

    Args:
        session: The session of the test. The caller commits.
        authority_id: The id of a saved authority.
        chunks: The content of each chunk and the angle of its arrow.
        source_type: Where the text comes from.
        indexing_status: The state of the background work.
        **column_values: Columns of the source to set instead of the defaults.

    Returns:
        The source and its chunks, in the order of their positions.
    """
    source_values: dict[str, object] = {
        "embedding_model": CURRENT_MODEL_NAME,
        "last_indexed_at": SEARCH_TIME,
        "content_hash": INVENTED_CONTENT_HASH,
    }
    knowledge_source = build_knowledge_source(
        authority_id, source_type, indexing_status, **(source_values | column_values)
    )
    await add_and_flush(session, knowledge_source)
    knowledge_chunks = [
        build_knowledge_chunk(
            knowledge_source,
            chunk_position=chunk_position,
            content=content,
            embedding=build_embedding(angle),
        )
        for chunk_position, (content, angle) in enumerate(chunks)
    ]
    session.add_all(knowledge_chunks)
    await session.flush()
    return knowledge_source, knowledge_chunks


def build_arrow_provider(*query_angles: float) -> FakeEmbeddingProvider:
    """Build a provider whose first answer has one arrow for each query.

    Args:
        *query_angles: The angles, in the order of the cleaned queries.

    Returns:
        The provider. It keeps every request that it gets.
    """
    vectors = tuple(tuple(build_embedding(angle)) for angle in query_angles)
    return FakeEmbeddingProvider(
        [EmbeddingResult(vectors=vectors, input_tokens=ANSWER_TOKENS)]
    )


def get_session_factory(session: AsyncSession) -> async_sessionmaker[AsyncSession]:
    """Give a session factory for the database of a test session.

    Args:
        session: The session of the test.

    Returns:
        A factory that opens other sessions on the same engine.
    """
    assert isinstance(session.bind, AsyncEngine)
    return create_session_factory(session.bind)


def create_search_resources(
    session: AsyncSession, provider: EmbeddingProvider, *, search_results_limit: int = 4
) -> ToolResources:
    """Create the resources with which the search tool works on the TestDB.

    Args:
        session: The session of the caller. Other sessions use its engine.
        provider: Gives the vector of the query.
        search_results_limit: How many chunks a search gives at most.

    Returns:
        The resources with the current model.
    """
    return create_resources(
        database_session=session,
        session_factory=get_session_factory(session),
        build_embedding_model=lambda: EmbeddingModel(
            provider=provider, provider_name="fake", model_name="search-model"
        ),
        search_results_limit=search_results_limit,
    )


async def search_as_a_caller(
    session: AsyncSession,
    authority_id: UUID,
    search_queries: Sequence[str],
    provider: EmbeddingProvider,
    *,
    chunk_count: int = 6,
    search_rules: SearchRules = DEFAULT_SEARCH_RULES,
    used_tokens: UsedTokens | None = None,
    now: datetime = SEARCH_TIME,
) -> KnowledgeSearchResult:
    """Commit the rows of the test and search, as a caller of the app does.

    Args:
        session: The session of the test.
        authority_id: The authority to search in.
        search_queries: The queries.
        provider: Gives the vectors of the queries.
        chunk_count: How many chunks to take at most.
        search_rules: The numbers of the search.
        used_tokens: Gets the paid tokens.
        now: The time of the search.

    Returns:
        The result of the search.
    """
    # The search has sessions of its own, so it sees only committed rows.
    await session.commit()
    return await search_knowledge(
        get_session_factory(session),
        authority_id=authority_id,
        search_queries=search_queries,
        chunk_count=chunk_count,
        embedding_model=EmbeddingModel(
            provider=provider, provider_name="fake", model_name="search-model"
        ),
        search_rules=search_rules,
        now=now,
        used_tokens=used_tokens,
    )
