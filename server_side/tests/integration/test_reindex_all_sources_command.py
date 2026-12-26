"""Integration tests: the developer command `reindex_all_sources` on the TestDB."""

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.command_line import (
    _reindex_all_sources_with_new_engine,
    reindex_all_sources_in_database,
)
from app.features.knowledge.models import KnowledgeChunk, KnowledgeSource
from tests.factories.knowledge import (
    INVENTED_CONTENT_HASH,
    INVENTED_INDEXING_TIME,
    build_knowledge_chunk,
)
from tests.support.database_rows import (
    add_and_flush,
    add_new_knowledge_source,
    count_rows,
)

pytestmark = [allure.feature("knowledge")]

REINDEX_STORY = "RAG §10"

EMBEDDING_MODEL = "fake/invented-embedding-model"


async def _read_statuses(session: AsyncSession) -> dict[str, tuple[str, str | None]]:
    # The titles are the names of the old statuses.
    sources = await session.scalars(
        select(KnowledgeSource).execution_options(populate_existing=True)
    )
    return {
        source.title: (source.indexing_status, source.content_hash)
        for source in sources
    }


async def test_command_lets_every_source_wait_without_its_hash(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(REINDEX_STORY)

    # Arrange: every type and status, all with a hash and one chunk.
    session = test_database_session
    for source_type, indexing_status in (
        ("url", "indexed"),
        ("pdf", "failed"),
        ("text", "pending"),
        ("url", "processing"),
    ):
        source = await add_new_knowledge_source(
            session,
            source_type,
            indexing_status,
            title=indexing_status,
            content_hash=INVENTED_CONTENT_HASH,
            last_indexed_at=INVENTED_INDEXING_TIME,
            embedding_model=EMBEDDING_MODEL,
            work_start_count=3,
        )
        await add_and_flush(session, build_knowledge_chunk(source))
    await session.commit()

    # Act: the rollback proves that the command has committed.
    exit_code = await reindex_all_sources_in_database(session)
    await session.rollback()

    # Assert: only the source that the worker reads now is as before.
    captured_output = capsys.readouterr()
    assert exit_code == 0
    assert captured_output.out == (
        "Sources that wait now: 3. Waited already: 0. "
        "Left out, because the worker reads them now: 1.\n"
    )
    assert captured_output.err == ""
    assert await _read_statuses(session) == {
        "indexed": ("pending", None),
        "failed": ("pending", None),
        "pending": ("pending", None),
        "processing": ("processing", INVENTED_CONTENT_HASH),
    }
    start_counts = await session.execute(
        select(KnowledgeSource.title, KnowledgeSource.work_start_count)
    )
    assert {title: count for title, count in start_counts if count} == {"processing": 3}

    # Assert: chunks and the name of their model stay until the next run.
    models = await session.scalars(select(KnowledgeSource.embedding_model))
    assert set(models) == {EMBEDDING_MODEL}
    assert await count_rows(session, KnowledgeChunk) == 4


async def test_second_run_of_the_command_changes_no_row(
    test_database_session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(REINDEX_STORY)

    # Arrange
    session = test_database_session
    await add_new_knowledge_source(session, "url", "indexed")
    await add_new_knowledge_source(session, "text", "pending")
    await session.commit()
    await reindex_all_sources_in_database(session)
    times_before = set(await session.scalars(select(KnowledgeSource.updated_at)))
    await session.rollback()
    capsys.readouterr()

    # Act
    exit_code = await reindex_all_sources_in_database(session)

    # Assert: a new `updated_at` would start the 15 minutes until the job for
    # stuck work finds the sources again.
    assert exit_code == 0
    assert capsys.readouterr().out == (
        "Sources that wait now: 0. Waited already: 2. "
        "Left out, because the worker reads them now: 0.\n"
    )
    times_after = set(await session.scalars(select(KnowledgeSource.updated_at)))
    assert times_after == times_before


async def test_command_with_new_engine_works_on_the_given_database(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story(REINDEX_STORY)

    # Arrange
    session = test_database_session
    await add_new_knowledge_source(session, "url", "indexed", title="indexed")
    await session.commit()

    # Act
    exit_code = await _reindex_all_sources_with_new_engine(migrated_test_database_url)

    # Assert
    assert exit_code == 0
    assert await _read_statuses(session) == {"indexed": ("pending", None)}
