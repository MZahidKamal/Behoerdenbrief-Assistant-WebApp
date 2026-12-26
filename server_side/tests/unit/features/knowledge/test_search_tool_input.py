"""Unit tests: the tool `search_official_sources` without a database (RAG §6.3).

The database is a fake that has a searchable source but no chunk. So these tests
show which query reaches the provider, and never what the search finds.
"""

from collections.abc import AsyncIterator, Collection, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.features.knowledge import repository, retrieval, tool_search_service
from app.features.knowledge.repository import FoundChunk, SearchScope
from app.features.knowledge.tools import (
    SEARCH_OFFICIAL_SOURCES_TOOL,
    SearchOfficialSourcesToolOutput,
)
from app.features.transactions.repository import NewTokenUsage
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.tools import StepTools, ToolErrorCode, ToolRunResult, run_tool
from tests.support.dummy_tools import (
    INVENTED_AUTHORITY_ID,
    INVENTED_LETTER_ID,
    INVENTED_USER_ID,
    create_resources,
    create_scope,
)

pytestmark = [allure.feature("knowledge")]

TOOL_STORY = "RAG §6.3"
SCOPE_STORY = "SECURITY §10a.1"

NOTHING_FOUND = ToolRunResult(
    output=SearchOfficialSourcesToolOutput(found=False, chunks=()), error_code=None
)


@pytest.fixture
def saved_token_usages(monkeypatch: pytest.MonkeyPatch) -> list[NewTokenUsage]:
    """Replace the database by fakes and give the list of saved token usages."""
    token_usages: list[NewTokenUsage] = []

    @asynccontextmanager
    async def open_fake_session(
        session_factory: async_sessionmaker[AsyncSession], **options: object
    ) -> AsyncIterator[AsyncSession]:
        yield AsyncSession()

    async def build_fake_scope(
        database_session: AsyncSession, **values: object
    ) -> SearchScope:
        return SearchScope(
            authority_id=INVENTED_AUTHORITY_ID,
            embedding_model_name="fake/search-model",
            oldest_web_page_time=datetime(2000, 1, 1, tzinfo=UTC),
        )

    async def has_chunk(
        database_session: AsyncSession, search_scope: SearchScope
    ) -> bool:
        return True

    async def find_nothing(
        database_session: AsyncSession, search_scope: SearchScope, **values: object
    ) -> list[UUID]:
        return []

    async def load_nothing(
        database_session: AsyncSession,
        chunk_ids: Collection[UUID],
        *,
        query_vectors: Sequence[Sequence[float]],
    ) -> list[FoundChunk]:
        return []

    async def save_token_usage(
        database_session: AsyncSession,
        *,
        token_usage_repository: object,
        new_token_usage: NewTokenUsage,
    ) -> None:
        token_usages.append(new_token_usage)

    monkeypatch.setattr(retrieval, "open_read_only_snapshot", open_fake_session)
    monkeypatch.setattr(retrieval, "build_search_scope", build_fake_scope)
    monkeypatch.setattr(repository, "has_searchable_chunk", has_chunk)
    monkeypatch.setattr(repository, "find_nearest_chunks", find_nothing)
    monkeypatch.setattr(repository, "find_chunks_with_words", find_nothing)
    monkeypatch.setattr(repository, "load_found_chunks", load_nothing)
    monkeypatch.setattr(tool_search_service, "open_own_transaction", open_fake_session)
    monkeypatch.setattr(tool_search_service, "record_token_usage", save_token_usage)
    return token_usages


async def _run_search_tool(
    provider: FakeEmbeddingProvider, tool_input: dict[str, object]
) -> ToolRunResult:
    return await run_tool(
        SEARCH_OFFICIAL_SOURCES_TOOL,
        tool_input,
        create_scope(),
        create_resources(
            build_embedding_model=lambda: EmbeddingModel(
                provider=provider, provider_name="fake", model_name="search-model"
            )
        ),
    )


def _read_sent_queries(provider: FakeEmbeddingProvider) -> list[str]:
    return [
        text.text for request in provider.received_requests for text in request.texts
    ]


@pytest.mark.parametrize(
    "query",
    [
        pytest.param("Frist Widerspruch", id="normal"),
        pytest.param("a" * 500, id="500 characters"),
    ],
)
async def test_search_tool_sends_a_valid_query_to_the_provider(
    saved_token_usages: list[NewTokenUsage], query: str
) -> None:
    allure.dynamic.story(TOOL_STORY)
    provider = FakeEmbeddingProvider()

    result = await _run_search_tool(provider, {"query": query})

    assert result == NOTHING_FOUND
    assert _read_sent_queries(provider) == [query]
    assert len(saved_token_usages) == 1


@pytest.mark.parametrize(
    "tool_input",
    [
        pytest.param({}, id="no query"),
        pytest.param({"query": None}, id="empty value"),
        pytest.param({"query": 28}, id="wrong type"),
        pytest.param({"query": "a" * 501}, id="501 characters"),
        pytest.param({"query": ""}, id="empty text"),
        pytest.param({"query": " \n\t\u00a0"}, id="only spaces"),
        pytest.param({"query": "Frist", "limit": 50}, id="unknown field"),
        pytest.param(
            {"query": "Frist", "authority_id": str(INVENTED_AUTHORITY_ID)},
            id="authority_id",
        ),
        pytest.param(
            {"query": "Frist", "user_id": str(INVENTED_USER_ID)}, id="user_id"
        ),
        pytest.param(
            {"query": "Frist", "letter_id": str(INVENTED_LETTER_ID)}, id="letter_id"
        ),
    ],
)
async def test_search_tool_refuses_a_wrong_input(
    saved_token_usages: list[NewTokenUsage], tool_input: dict[str, object]
) -> None:
    allure.dynamic.story(SCOPE_STORY)
    provider = FakeEmbeddingProvider()

    result = await _run_search_tool(provider, tool_input)

    assert result == ToolRunResult(
        output=None, error_code=ToolErrorCode.INVALID_TOOL_INPUT
    )
    # Nobody searched, so nothing was paid.
    assert provider.received_requests == []
    assert saved_token_usages == []


@pytest.mark.parametrize("query", ["123456789", "12 34 56 78", "???"])
async def test_search_tool_finds_nothing_when_the_cleaning_leaves_no_query(
    saved_token_usages: list[NewTokenUsage], query: str
) -> None:
    allure.dynamic.story(TOOL_STORY)
    provider = FakeEmbeddingProvider()

    result = await _run_search_tool(provider, {"query": query})

    assert result == NOTHING_FOUND
    assert provider.received_requests == []
    assert saved_token_usages == []


def test_model_sees_only_the_query_and_its_limit() -> None:
    allure.dynamic.story("SECURITY §10a.2")

    [definition] = StepTools(
        tools=(SEARCH_OFFICIAL_SOURCES_TOOL,)
    ).build_llm_tool_definitions()

    properties = definition.input_json_schema.get("properties")
    assert isinstance(properties, dict)
    assert list(properties) == ["query"]
    assert properties["query"].get("maxLength") == 500
    assert definition.input_json_schema.get("additionalProperties") is False
    # What the model must know before it writes a query (RAG §7.8).
    assert "German" in definition.description
    assert "personal data" in definition.description
