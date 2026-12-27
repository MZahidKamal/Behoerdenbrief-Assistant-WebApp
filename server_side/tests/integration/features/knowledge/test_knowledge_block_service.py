"""Integration tests: official sources as blocks of a prompt (RAG §6.2, §7.5)."""

from uuid import uuid4

import allure
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge.knowledge_block_service import (
    build_searched_blocks,
    build_source_references,
    load_knowledge_blocks,
)
from app.features.knowledge.tools import (
    OfficialSourceChunk,
    SearchOfficialSourcesToolOutput,
)
from app.integrations.llm.prompt_building import KnowledgeBlock
from tests.factories.knowledge import build_knowledge_chunk
from tests.support.database_rows import add_and_flush, add_new_knowledge_source

pytestmark = [allure.feature("knowledge")]

PAGE_URL = "https://example.invalid/merkblatt"


async def test_load_knowledge_blocks_keeps_the_order_and_leaves_out_missing_chunks(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §6.2")

    # Arrange
    source = await add_new_knowledge_source(
        test_database_session, title="Amtliches Merkblatt"
    )
    chunks = [
        build_knowledge_chunk(
            source,
            chunk_position=position,
            content=f"Text {position}",
            document_url=PAGE_URL,
        )
        for position in range(3)
    ]
    for chunk in chunks:
        await add_and_flush(test_database_session, chunk)
    first, second, unused = [chunk.id for chunk in chunks]

    # Act: another order than in the table, one id twice and one that is gone.
    blocks = await load_knowledge_blocks(
        test_database_session, [second, uuid4(), first, second]
    )

    # Assert
    assert [(block.chunk_id, block.text) for block in blocks] == [
        (second, "Text 1"),
        (first, "Text 0"),
    ]
    assert {(block.title, block.source_url) for block in blocks} == {
        ("Amtliches Merkblatt", PAGE_URL)
    }
    assert unused not in {block.chunk_id for block in blocks}


async def test_load_knowledge_blocks_gives_nothing_for_no_ids(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §6.2")

    assert await load_knowledge_blocks(test_database_session, []) == ()


def test_source_references_hold_the_title_and_the_link_of_each_used_chunk() -> None:
    allure.dynamic.story("RAG §7.5")

    # Arrange: a given block and two results of the search tool.
    given_block = KnowledgeBlock(
        chunk_id=uuid4(), title="Gegeben", source_url=None, text="Text"
    )
    found_chunks = tuple(
        OfficialSourceChunk(
            id=uuid4(),
            source_title=title,
            section_title="Abschnitt",
            document_url=PAGE_URL,
            page_number=2,
            content="Text",
        )
        for title in ("Gefunden", "Nicht benutzt")
    )
    searched_blocks = build_searched_blocks(
        [
            SearchOfficialSourcesToolOutput(found=False, chunks=()),
            SearchOfficialSourcesToolOutput(found=True, chunks=found_chunks),
        ]
    )

    # Act
    references = build_source_references(
        [found_chunks[0].id, given_block.chunk_id], [given_block, *searched_blocks]
    )

    # Assert: no text of the chunk, because this column is not encrypted.
    assert references == [
        {
            "knowledge_chunk_id": str(found_chunks[0].id),
            "title": "Gefunden",
            "url": PAGE_URL,
        },
        {
            "knowledge_chunk_id": str(given_block.chunk_id),
            "title": "Gegeben",
            "url": None,
        },
    ]
