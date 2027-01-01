"""The undo of the seed removes only what the seed and the indexing made (T-193).

It runs the real file `scripts/undo_initial_sources.sql` on the TestDB.
"""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.core.database import create_database_engine
from app.features.authorities.models import Authority
from app.features.billing.models import Plan
from app.features.initial_data.models import SeedRecord
from app.features.knowledge.models import (
    ApplicationSetting,
    KnowledgeChunk,
    KnowledgeSource,
)
from app.features.transactions.models import TokenUsage
from app.initial_data_seed import (
    InitialData,
    load_initial_data,
    seed_initial_data_into_database,
)
from tests.support.knowledge_ingestion import (
    IngestionWorld,
    add_source,
    crawl_html,
    install_ingestion_world,
    run_indexing,
)
from tests.support.knowledge_requests import save_source
from tests.support.worker_runtime import use_own_connection, use_own_session

pytestmark = [allure.feature("knowledge"), allure.story("RAG §3.2")]

UNDO_FILE = Path(__file__).parents[2] / "scripts" / "undo_initial_sources.sql"


@dataclass(frozen=True, kw_only=True)
class SavedRows:
    """The committed rows that the seed, the indexing or the undo can touch."""

    source_ids: set[UUID]
    chunk_counts: Counter[UUID]
    record_keys: set[str]
    setting_keys: set[str]
    authority_ids: set[UUID]
    plan_ids: set[UUID]
    # The source and the tokens of each usage row.
    token_usages: dict[UUID, tuple[UUID | None, int]]


def _run_in_session[Result](
    world: IngestionWorld, work: Callable[[AsyncSession], Awaitable[Result]]
) -> Result:
    return asyncio.run(use_own_session(world.database_url, work))


def _read_rows(world: IngestionWorld) -> SavedRows:
    async def read(session: AsyncSession) -> SavedRows:
        usage_rows = await session.scalars(select(TokenUsage))
        return SavedRows(
            source_ids=set(await session.scalars(select(KnowledgeSource.id))),
            chunk_counts=Counter(
                await session.scalars(select(KnowledgeChunk.knowledge_source_id))
            ),
            record_keys=set(await session.scalars(select(SeedRecord.seed_key))),
            setting_keys=set(
                await session.scalars(select(ApplicationSetting.setting_key))
            ),
            authority_ids=set(await session.scalars(select(Authority.id))),
            plan_ids=set(await session.scalars(select(Plan.id))),
            token_usages={
                row.id: (row.knowledge_source_id, row.input_tokens)
                for row in usage_rows
            },
        )

    return _run_in_session(world, read)


def _seed(world: IngestionWorld, data: InitialData) -> None:
    async def run_seed(session: AsyncSession) -> int:
        return await seed_initial_data_into_database(session, data)

    assert _run_in_session(world, run_seed) == 0


def _run_undo(world: IngestionWorld) -> None:
    async def undo(connection: AsyncConnection) -> None:
        raw_connection = await connection.get_raw_connection()
        driver_connection: Any = raw_connection.driver_connection
        # Like `psql --single-transaction`: all statements or none.
        await driver_connection.execute(UNDO_FILE.read_text("utf-8"))

    asyncio.run(use_own_connection(world.database_url, undo))


def _save_rows_from_before_the_seed(world: IngestionWorld, data: InitialData) -> None:
    """Save an older run of the seed, and two sources of an admin."""
    _seed(world, data.model_copy(update={"text_blocks": [], "web_pages": []}))

    async def prepare(session: AsyncSession) -> UUID:
        await session.execute(text("DELETE FROM application_settings"))
        await session.execute(
            text(
                "INSERT INTO application_settings (setting_key, setting_value) "
                "VALUES ('other_setting', '1')"
            )
        )
        authority_id = await session.scalar(
            select(SeedRecord.row_id).where(
                SeedRecord.seed_key == data.web_pages[0].authority
            )
        )
        assert authority_id is not None
        return authority_id

    authority_id = _run_in_session(world, prepare)

    # The seed finds this source and only writes its record.
    async def save_found_source() -> None:
        engine = create_database_engine(world.database_url)
        try:
            await save_source(
                engine,
                "url",
                "indexed",
                authority_id=authority_id,
                chunk_count=1,
                source_url=data.web_pages[0].source_url,
            )
        finally:
            await engine.dispose()

    asyncio.run(save_found_source())
    # The seed does not know this one.
    assert run_indexing(add_source(world, "text")) is True


def test_undo_removes_only_the_rows_of_the_last_seed_and_its_indexing(
    worker_runtime_on_test_database: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    world = install_ingestion_world(monkeypatch, worker_runtime_on_test_database)
    data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    for page in data.web_pages:
        world.crawl_results[page.source_url] = [
            crawl_html("Erfundener Absatz.", page.source_url)
        ]
    _save_rows_from_before_the_seed(world, data)
    rows_before = _read_rows(world)
    assert len(rows_before.source_ids) == 2
    assert len(rows_before.token_usages) == 1

    _seed(world, data)
    new_source_ids = _read_rows(world).source_ids - rows_before.source_ids
    # 84 sources, and one of them was there already.
    assert len(new_source_ids) == 83
    for source_id in new_source_ids:
        assert run_indexing(source_id) is True
    rows_after_indexing = _read_rows(world)
    assert new_source_ids <= rows_after_indexing.chunk_counts.keys()
    assert len(rows_after_indexing.token_usages) == 84
    assert "recrawl_interval_days" in rows_after_indexing.setting_keys

    # Act
    _run_undo(world)

    # Assert: everything from before is there, and nothing else.
    rows_after_undo = _read_rows(world)
    assert rows_after_undo.source_ids == rows_before.source_ids
    assert rows_after_undo.chunk_counts == rows_before.chunk_counts
    assert rows_after_undo.record_keys == rows_before.record_keys
    assert rows_after_undo.setting_keys == {"other_setting"}
    assert rows_after_undo.authority_ids == rows_before.authority_ids
    assert rows_after_undo.plan_ids == rows_before.plan_ids
    # The money is spent, so its rows stay, but without a source.
    assert rows_after_undo.token_usages == {
        row_id: (None if source_id in new_source_ids else source_id, tokens)
        for row_id, (source_id, tokens) in rows_after_indexing.token_usages.items()
    }

    # Act and assert: a second seed brings the sources back, and they can be read.
    _seed(world, data)
    rows_after_second_seed = _read_rows(world)
    second_source_ids = rows_after_second_seed.source_ids - rows_before.source_ids
    assert len(second_source_ids) == 83
    assert second_source_ids.isdisjoint(new_source_ids)
    assert rows_after_second_seed.record_keys == rows_after_indexing.record_keys
    assert rows_after_second_seed.setting_keys == rows_after_indexing.setting_keys
    assert run_indexing(next(iter(second_source_ids))) is True
