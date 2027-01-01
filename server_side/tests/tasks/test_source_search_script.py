"""The check of the search runs with the real search and the TestDB (T-193, RAG §9).

The vectors come from a fake, so the places say nothing. Only the way is checked.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.core.config import Settings
from app.core.database import create_database_engine, create_session_factory
from app.initial_data_seed import (
    InitialData,
    load_initial_data,
    seed_initial_data_into_database,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from scripts.source_search_questions import (
    HOUSING_OFFICE,
    HOUSING_OFFICE_QUESTIONS,
)
from scripts.try_source_search import (
    QUESTION_TOKEN_LIMIT,
    SeedSourceStates,
    read_seed_source_states,
    run_search,
)
from tests.support.knowledge_ingestion import (
    FAKE_MODEL_NAME,
    FAKE_PROVIDER_NAME,
    install_ingestion_world,
    run_indexing,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("knowledge"), allure.story("RAG §9")]


def _load_housing_office_texts() -> InitialData:
    seed = load_initial_data(DEFAULT_SEED_FILE_PATH)
    texts = [
        text
        for text in seed.text_blocks
        if text.authority == f"authority:{HOUSING_OFFICE}"
    ]
    return seed.model_copy(update={"text_blocks": texts, "web_pages": []})


def _use_session_factory[Result](
    database_url: SecretStr,
    work: Callable[[async_sessionmaker[AsyncSession]], Awaitable[Result]],
) -> Result:
    async def run_work() -> Result:
        engine = create_database_engine(database_url)
        try:
            return await work(create_session_factory(engine))
        finally:
            await engine.dispose()

    return asyncio.run(run_work())


def test_search_writes_its_result_once_and_stops_at_the_limit(
    worker_runtime_on_test_database: SecretStr,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Arrange
    world = install_ingestion_world(monkeypatch, worker_runtime_on_test_database)
    data = _load_housing_office_texts()
    provider = FakeEmbeddingProvider()

    async def run_seed(session: AsyncSession) -> int:
        return await seed_initial_data_into_database(session, data)

    def search(output_folder: Path, token_limit: int = QUESTION_TOKEN_LIMIT) -> str:
        return _use_session_factory(
            world.database_url,
            lambda session_factory: run_search(
                session_factory=session_factory,
                embedding_model=EmbeddingModel(
                    provider=provider,
                    provider_name=FAKE_PROVIDER_NAME,
                    model_name=FAKE_MODEL_NAME,
                ),
                settings=Settings.model_construct(),
                initial_data=data,
                output_folder=output_folder,
                questions=HOUSING_OFFICE_QUESTIONS,
                token_limit=token_limit,
            ),
        )

    def read_states() -> SeedSourceStates:
        return _use_session_factory(
            world.database_url,
            lambda session_factory: read_seed_source_states(session_factory, data),
        )

    asyncio.run(use_own_session(world.database_url, run_seed))

    # Act and assert: nothing is sent while a source waits.
    assert read_states().open_count == 2
    with pytest.raises(SystemExit, match="not ready"):
        search(tmp_path)
    assert provider.received_requests == []

    # Act and assert: after the indexing, the states have the paid tokens.
    for text in data.text_blocks:
        assert run_indexing(read_states().row_ids[text.seed_key]) is True
    source_states = read_states()
    full_name = f"{FAKE_PROVIDER_NAME}/{FAKE_MODEL_NAME}"
    assert source_states.list_not_indexed(full_name) == []
    assert source_states.input_tokens > 0

    # Act and assert: the limit stops the questions, and no result is written.
    with pytest.raises(SystemExit, match="limit of 60 tokens"):
        search(tmp_path, token_limit=60)
    assert len(provider.received_requests) == 1
    assert list(tmp_path.iterdir()) == []

    # Act and assert: every question is paid once and has its row.
    provider.received_requests.clear()
    report = search(tmp_path)
    assert len(provider.received_requests) == len(HOUSING_OFFICE_QUESTIONS)
    rows = json.loads((tmp_path / "results.json").read_text("utf-8"))
    assert [row.get("question") for row in rows] == [
        question.text for question in HOUSING_OFFICE_QUESTIONS
    ]
    assert all(len(row.get("chunks")) == 6 for row in rows)
    assert all(
        chunk["source_key"].startswith("source:wohnungsamt:text-")
        for row in rows
        for chunk in row["chunks"]
    )
    assert "| wohnungsamt | 7 |" in report

    # Act and assert: the first result stays.
    with pytest.raises(SystemExit, match="has a result already"):
        search(tmp_path)
    assert len(provider.received_requests) == len(HOUSING_OFFICE_QUESTIONS)
