"""Official sources as blocks of a prompt (RAG §6.2, §7.5).

A step gets its sources in three ways: from the chunks that an earlier step has
used, from a search of our own code, and from the search tool. All become the same
type here, so the caller can check and save the sources of an answer in one way.
"""

from collections.abc import Collection, Iterable, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge import repository
from app.features.knowledge.repository import FoundChunk
from app.features.knowledge.tools import SearchOfficialSourcesToolOutput
from app.integrations.llm.prompt_building import KnowledgeBlock


async def load_knowledge_blocks(
    database_session: AsyncSession, chunk_ids: Sequence[UUID]
) -> tuple[KnowledgeBlock, ...]:
    """Load the chunks that an earlier step has used (RAG §6.2).

    Args:
        database_session: The session of the caller. It is only read.
        chunk_ids: The chunks in the order of the earlier step.

    Returns:
        One block for each chunk that still exists, in the given order. A chunk
        that is gone is left out.
    """
    if not chunk_ids:
        return ()
    found_chunks = await repository.list_chunks_with_source_titles(
        database_session, chunk_ids
    )
    blocks_by_id = {
        chunk.id: KnowledgeBlock(
            chunk_id=chunk.id,
            title=source_title,
            source_url=chunk.document_url,
            text=chunk.content,
        )
        for chunk, source_title in found_chunks
    }
    # `dict.fromkeys` keeps the order and removes an id that stands there twice.
    return tuple(
        blocks_by_id[chunk_id]
        for chunk_id in dict.fromkeys(chunk_ids)
        if chunk_id in blocks_by_id
    )


def build_found_blocks(
    found_chunks: Iterable[FoundChunk],
) -> tuple[KnowledgeBlock, ...]:
    """Turn the chunks of a search of our own code into blocks.

    Args:
        found_chunks: The chunks in reading order, from `search_knowledge`.

    Returns:
        One block for each chunk, in the same order.
    """
    return tuple(
        KnowledgeBlock(
            chunk_id=chunk.chunk_id,
            title=chunk.source_title,
            source_url=chunk.document_url,
            text=chunk.content,
        )
        for chunk in found_chunks
    )


def build_searched_blocks(
    search_outputs: Iterable[SearchOfficialSourcesToolOutput],
) -> tuple[KnowledgeBlock, ...]:
    """Turn the results of the search tool into blocks.

    Args:
        search_outputs: The results of all searches of one answer, in order.

    Returns:
        One block for each found chunk. A chunk of two searches comes twice.
    """
    return tuple(
        KnowledgeBlock(
            chunk_id=chunk.id,
            title=chunk.source_title,
            source_url=chunk.document_url,
            text=chunk.content,
        )
        for search_output in search_outputs
        for chunk in search_output.chunks
    )


def build_source_references(
    used_chunk_ids: Iterable[UUID], known_blocks: Collection[KnowledgeBlock]
) -> list[dict[str, str | None]]:
    """Build the value of a column `source_references` (RAG §7.5).

    Title and address are saved with the id. So the user still sees the source
    when its chunk is gone.

    Args:
        used_chunk_ids: The checked ids of the answer, all of a known block.
        known_blocks: All blocks that the model got.

    Returns:
        One entry for each used chunk, in the order of `used_chunk_ids`.
    """
    blocks_by_id = {block.chunk_id: block for block in known_blocks}
    return [
        {
            "knowledge_chunk_id": str(chunk_id),
            "title": blocks_by_id[chunk_id].title,
            "url": blocks_by_id[chunk_id].source_url,
        }
        for chunk_id in used_chunk_ids
    ]
