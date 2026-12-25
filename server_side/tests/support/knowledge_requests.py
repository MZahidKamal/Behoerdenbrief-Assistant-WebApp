"""Shared helpers for API tests of the admin knowledge routes (MEMORY D-178)."""

import asyncio
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource
from tests.factories.authorities import build_authority
from tests.factories.knowledge import build_knowledge_chunk, build_knowledge_source
from tests.support.database_rows import save_and_commit_rows

KNOWLEDGE_SOURCES_ROUTE_PATH = "/api/v1/admin/knowledge-sources"
PDF_UPLOADS_ROUTE_PATH = f"{KNOWLEDGE_SOURCES_ROUTE_PATH}/pdf-uploads"


def build_source_route_path(knowledge_source_id: UUID) -> str:
    """Build the path of one source in the admin routes.

    Args:
        knowledge_source_id: The id of the source.

    Returns:
        The path of the source.
    """
    return f"{KNOWLEDGE_SOURCES_ROUTE_PATH}/{knowledge_source_id}"


async def save_authority(engine: AsyncEngine, **column_values: object) -> UUID:
    """Save one authority with invented values.

    Args:
        engine: The engine for the TestDB.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the authority.
    """
    authority_id = uuid4()
    await save_and_commit_rows(
        engine, build_authority(id=authority_id, **column_values)
    )
    return authority_id


async def save_source(
    engine: AsyncEngine,
    source_type: str = "url",
    indexing_status: str = "pending",
    *,
    knowledge_source_id: UUID | None = None,
    authority_id: UUID | None = None,
    chunk_count: int = 0,
    **column_values: object,
) -> UUID:
    """Save one source with invented values, and its chunks.

    Args:
        engine: The engine for the TestDB.
        source_type: Where the text comes from.
        indexing_status: The state of the background work.
        knowledge_source_id: The id of the source; `None` makes a new one.
        authority_id: The saved authority; `None` saves a new one.
        chunk_count: How many chunks the source gets.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the source.
    """
    if authority_id is None:
        authority_id = await save_authority(engine)
    if knowledge_source_id is None:
        knowledge_source_id = uuid4()
    knowledge_source = build_knowledge_source(
        authority_id,
        source_type,
        indexing_status,
        id=knowledge_source_id,
        **column_values,
    )
    chunks = [
        build_knowledge_chunk(knowledge_source, chunk_position=chunk_position)
        for chunk_position in range(chunk_count)
    ]
    # The source comes first, because the chunks refer to it.
    await save_and_commit_rows(engine, knowledge_source)
    await save_and_commit_rows(engine, *chunks)
    return knowledge_source_id


async def read_source(
    engine: AsyncEngine, knowledge_source_id: UUID
) -> KnowledgeSource | None:
    """Read one source as the TestDB stores it.

    Args:
        engine: The engine for the TestDB.
        knowledge_source_id: The id of the source.

    Returns:
        The source, or `None` when no row has this id.
    """
    async with create_session_factory(engine)() as session:
        return await session.get(KnowledgeSource, knowledge_source_id)


async def wait_until_a_statement_waits(
    engine: AsyncEngine, statement_count: int = 1
) -> None:
    """Wait until statements in the TestDB wait for another transaction.

    So a test knows that its requests really overlap.

    Args:
        engine: The engine for the TestDB.
        statement_count: How many statements must wait at the same time.

    Raises:
        TimeoutError: Not enough statements wait after 10 seconds.
    """
    async with (
        asyncio.timeout(10),
        engine.connect() as connection,
    ):
        while True:
            result = await connection.execute(
                text(
                    "SELECT count(*) FROM pg_locks AS waiting_lock "
                    "JOIN pg_stat_activity AS activity USING (pid) "
                    "WHERE NOT waiting_lock.granted "
                    "AND activity.datname = current_database()"
                )
            )
            if result.scalar_one() >= statement_count:
                return
            # Postgres shows the same activity until the transaction ends.
            await connection.rollback()
            await asyncio.sleep(0.02)


async def count_chunks(engine: AsyncEngine, knowledge_source_id: UUID) -> int:
    """Count the chunks of one source.

    Args:
        engine: The engine for the TestDB.
        knowledge_source_id: The id of the source.

    Returns:
        The number of its chunks.
    """
    async with engine.connect() as connection:
        result = await connection.execute(
            select(func.count()).where(
                KnowledgeChunk.knowledge_source_id == knowledge_source_id
            )
        )
        return result.scalar_one()
