"""MCP tests: the real tools, the catalog and the prompt on the TestDB (RAG §7.10).

The embedding model is always the fake one.
"""

import json
import logging
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import allure
import pytest
from mcp.client import Client
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from mcp_types import INTERNAL_ERROR, TextContent, TextResourceContents
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.features.knowledge.constants import KnowledgeSourceType
from app.features.replies.constants import ChatSenderRole
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.models import TokenUsage
from app.features.users.models import User
from app.integrations.embeddings.base import (
    EmbeddingProviderError,
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.llm.tools import ToolOutput, ToolResources, ToolScope
from app.mcp_server.authority_catalog import AUTHORITY_CATALOG_URI
from app.mcp_server.topic_prompt import TOPIC_PROMPT_NAME
from tests.factories.authorities import build_authority
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_letter,
    add_new_mcp_access_token,
    count_rows,
)
from tests.support.dummy_tools import DummyToolOutput, LookUpTopicToolInput
from tests.support.encrypted_reply_rows import (
    save_explanation,
    save_ready_chat_message,
    save_ready_preview,
)
from tests.support.error_reports import run_error_reports
from tests.support.knowledge_search import (
    ANSWER_TOKENS,
    SEARCH_TIME,
    build_arrow_provider,
    save_searchable_source,
)
from tests.support.mcp_server import (
    NEW_PROTOCOL,
    OLD_PROTOCOL,
    call_tool_once,
    create_public_tool,
    create_server_parts,
    create_test_server,
    read_error_code,
    read_result,
    use_only_these_tools,
)
from tests.support.sql_statements import record_sql_statements

pytestmark = [allure.feature("mcp_server")]

TOOLS_STORY = "RAG §7.10"
EXPOSURE_STORY = "SECURITY §10a.2"
PRIVACY_STORY = "SECURITY §15"

GOOD_CONTENT = "Die Frist endet nach einem Monat. বাংলা"

both_protocols = pytest.mark.parametrize("mode", [OLD_PROTOCOL, NEW_PROTOCOL])


class ProviderThatChecksThePool(FakeEmbeddingProvider):
    """Writes down how many connections are in use while it works."""

    def __init__(self, engine: AsyncEngine) -> None:
        super().__init__()
        self._engine = engine
        self.used_connection_counts: list[int] = []

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        """Count the connections, then give the normal answer."""
        self.used_connection_counts.append(
            self._engine.pool.checkedout()  # type: ignore[attr-defined]  # Not every kind of pool has it.
        )
        return await super().embed_texts(request, model_name)


def _get_engine(session: AsyncSession) -> AsyncEngine:
    assert isinstance(session.bind, AsyncEngine)
    return session.bind


async def _save_authority(
    session: AsyncSession, display_name: str, *, is_active: bool = True
) -> UUID:
    authority = build_authority(display_name=display_name, is_active=is_active)
    await add_and_flush(session, authority)
    return authority.id


async def _read_catalog(server: Server[Any], mode: str = NEW_PROTOCOL) -> Any:
    async with Client(server, mode=mode) as client:
        result = await client.read_resource(AUTHORITY_CATALOG_URI)
    [content] = result.contents
    assert isinstance(content, TextResourceContents)
    return json.loads(content.text)


@both_protocols
async def test_client_can_find_an_authority_and_search_in_it(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story(TOOLS_STORY)
    authority_id = await _save_authority(test_database_session, "Ausländerbehörde")
    await save_searchable_source(
        test_database_session, authority_id, [(GOOD_CONTENT, 0.0)], title="Merkblatt"
    )
    await test_database_session.commit()
    server = create_test_server(
        create_server_parts(test_database_session, build_arrow_provider(0.0))
    )

    async with Client(server, mode=mode) as client:
        authorities = read_result(await client.call_tool("list_authorities", {}))
        details = read_result(
            await client.call_tool(
                "get_authority_details", {"authority_id": str(authority_id)}
            )
        )
        found = read_result(
            await client.call_tool(
                "search_official_sources",
                {"authority_id": str(authority_id), "query": "Frist"},
            )
        )

    assert str(authority_id) in json.dumps(authorities)
    assert "Ausländerbehörde" in json.dumps(authorities, ensure_ascii=False)
    assert "Merkblatt" in json.dumps(details)
    assert found["found"] is True
    assert [chunk["content"] for chunk in found["chunks"]] == [GOOD_CONTENT]


async def test_search_saves_its_tokens_for_the_access_token(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §6.3: tokens")
    authority_id = await _save_authority(test_database_session, "Jobcenter")
    await save_searchable_source(
        test_database_session, authority_id, [(GOOD_CONTENT, 0.0)]
    )
    access_token_id = (await add_new_mcp_access_token(test_database_session)).id
    await test_database_session.commit()

    await call_tool_once(
        create_test_server(
            create_server_parts(test_database_session, build_arrow_provider(0.0)),
            mcp_access_token_id=access_token_id,
        ),
        "search_official_sources",
        {"authority_id": str(authority_id), "query": "Frist"},
    )

    [usage] = await test_database_session.scalars(select(TokenUsage))
    assert usage.operation_type == TokenUsageOperationType.MCP_QUERY
    assert usage.mcp_access_token_id == access_token_id
    assert usage.input_tokens == ANSWER_TOKENS


async def test_search_holds_no_connection_while_the_provider_works(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.12")
    authority_id = await _save_authority(test_database_session, "Jobcenter")
    await save_searchable_source(
        test_database_session, authority_id, [(GOOD_CONTENT, 0.0)]
    )
    await test_database_session.commit()
    provider = ProviderThatChecksThePool(_get_engine(test_database_session))

    result = await call_tool_once(
        create_test_server(create_server_parts(test_database_session, provider)),
        "search_official_sources",
        {"authority_id": str(authority_id), "query": "Frist"},
    )

    assert result.is_error is not True
    assert provider.used_connection_counts == [0]


@pytest.mark.parametrize(
    ("tool_name", "other_input"),
    [
        ("get_authority_details", {}),
        ("search_official_sources", {"query": "Frist"}),
    ],
)
async def test_unknown_and_inactive_authority_give_the_same_answer(
    test_database_session: AsyncSession, tool_name: str, other_input: dict[str, str]
) -> None:
    allure.dynamic.story(EXPOSURE_STORY)
    inactive_id = await _save_authority(
        test_database_session, "Altes Amt", is_active=False
    )
    await save_searchable_source(
        test_database_session, inactive_id, [(GOOD_CONTENT, 0.0)]
    )
    await test_database_session.commit()
    provider = build_arrow_provider(0.0)
    server = create_test_server(create_server_parts(test_database_session, provider))

    answers = [
        await call_tool_once(
            server, tool_name, {"authority_id": str(authority_id)} | other_input
        )
        for authority_id in (inactive_id, uuid4())
    ]

    assert [read_error_code(answer) for answer in answers] == ["not_found"] * 2
    assert answers[0].content == answers[1].content
    # Nobody pays for a search that cannot find anything.
    assert provider.received_requests == []


@pytest.mark.parametrize(
    ("error_class", "expected_level", "expected_reports"),
    [
        (EmbeddingProviderUnavailableError, "WARNING", []),
        # Such as a missing permission or an unknown model: a person must act.
        (EmbeddingRequestRefusedError, "ERROR", ["A tool of the MCP server failed"]),
    ],
    ids=["busy", "refused"],
)
async def test_failed_provider_is_an_error_and_never_nothing_found(
    test_database_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
    error_class: type[EmbeddingProviderError],
    expected_level: str,
    expected_reports: list[str],
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    authority_id = await _save_authority(test_database_session, "Jobcenter")
    await save_searchable_source(
        test_database_session, authority_id, [(GOOD_CONTENT, 0.0)]
    )
    await test_database_session.commit()
    provider = FakeEmbeddingProvider([error_class(), error_class()])

    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        run_error_reports() as transport,
    ):
        result = await call_tool_once(
            create_test_server(create_server_parts(test_database_session, provider)),
            "search_official_sources",
            {"authority_id": str(authority_id), "query": "Geheimwort"},
        )

    assert read_error_code(result) == "internal_error"
    [record] = [record for record in caplog.records if record.name.endswith("calls")]
    assert vars(record).get("tool_name") == "search_official_sources"
    assert vars(record).get("error_type") == error_class.__name__
    assert record.levelname == expected_level
    messages = [event["logentry"]["message"] for event in transport.read_events()]
    assert messages == expected_reports
    for any_record in caplog.records:
        values = repr(vars(any_record))
        assert "Geheimwort" not in values
        assert str(authority_id) not in values


async def test_tool_cannot_write_with_the_session_of_the_call(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(EXPOSURE_STORY)

    async def write_something(
        _tool_input: LookUpTopicToolInput, _scope: ToolScope, resources: ToolResources
    ) -> ToolOutput:
        await add_new_authority(resources.database_session)
        await resources.database_session.commit()
        return DummyToolOutput(text="written")

    use_only_these_tools(monkeypatch, create_public_tool(write_something))

    result = await call_tool_once(
        create_test_server(create_server_parts(test_database_session)),
        "look_up_topic",
        {"topic": "Frist"},
    )

    assert read_error_code(result) == "internal_error"


@both_protocols
async def test_catalog_has_active_authorities_with_searchable_sources(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story("MC-02")
    active_id = await _save_authority(test_database_session, "Ausländerbehörde")
    empty_id = await _save_authority(test_database_session, "Bürgeramt")
    inactive_id = await _save_authority(
        test_database_session, "Altes Amt", is_active=False
    )
    chunks = [(GOOD_CONTENT, 0.0), ("Noch ein Absatz", 0.1)]
    await save_searchable_source(
        test_database_session, active_id, chunks, title="Merkblatt"
    )
    await save_searchable_source(
        test_database_session,
        active_id,
        chunks,
        title="Alte Seite",
        source_type=KnowledgeSourceType.URL,
        last_indexed_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    await save_searchable_source(
        test_database_session,
        active_id,
        chunks,
        title="Altes Modell",
        embedding_model="fake/old-model",
    )
    await save_searchable_source(test_database_session, inactive_id, chunks)
    await test_database_session.commit()

    catalog = await _read_catalog(
        create_test_server(create_server_parts(test_database_session)), mode
    )

    authorities = catalog["authorities"]
    assert [(entry["id"], entry["display_name"]) for entry in authorities] == [
        (str(active_id), "Ausländerbehörde"),
        (str(empty_id), "Bürgeramt"),
    ]
    assert authorities[0]["sources"] == [
        {
            "title": "Merkblatt",
            "source_url": None,
            "last_indexed_at": SEARCH_TIME.isoformat().replace("+00:00", "Z"),
        }
    ]
    assert authorities[1]["sources"] == []


async def test_catalog_without_any_authority_is_empty(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("MC-02")

    catalog = await _read_catalog(
        create_test_server(create_server_parts(test_database_session))
    )

    assert catalog == {"authorities": []}


async def test_catalog_needs_one_query_for_all_sources(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("MC-02")
    for number in range(3):
        authority_id = await _save_authority(test_database_session, f"Amt {number}")
        await save_searchable_source(
            test_database_session, authority_id, [(GOOD_CONTENT, 0.0)]
        )
    await test_database_session.commit()
    server = create_test_server(create_server_parts(test_database_session))

    with record_sql_statements(
        _get_engine(test_database_session), "SELECT"
    ) as statements:
        catalog = await _read_catalog(server)

    assert [len(entry["sources"]) for entry in catalog["authorities"]] == [1, 1, 1]
    assert len([text for text in statements if "knowledge_sources" in text]) == 1


async def test_failed_catalog_gives_a_general_error(
    test_database_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    def fail() -> Any:
        raise RuntimeError("Geheimwort")

    parts = replace(
        create_server_parts(test_database_session), build_embedding_model=fail
    )

    with caplog.at_level(logging.DEBUG, logger="app"):
        async with Client(create_test_server(parts)) as client:
            with pytest.raises(MCPError) as caught_error:
                await client.read_resource(AUTHORITY_CATALOG_URI)

    error = caught_error.value.error
    assert (error.code, error.message, error.data) == (
        INTERNAL_ERROR,
        "The resource could not be read.",
        None,
    )
    [record] = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert vars(record).get("error_type") == "RuntimeError"
    assert record.exc_info is None
    assert "Geheimwort" not in repr(vars(record))


async def test_no_answer_has_personal_data(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("MC-04")

    # Arrange: a user with a letter, a chat and a reply, each with a marker.
    engine = _get_engine(test_database_session)
    letter = await add_new_letter(test_database_session)
    letter_id, user_id = letter.id, letter.user_id
    authority_id = await _save_authority(test_database_session, "Jobcenter")
    await save_searchable_source(
        test_database_session, authority_id, [(GOOD_CONTENT, 0.0)]
    )
    await test_database_session.commit()
    user = await test_database_session.get_one(User, user_id)
    user_email = user.email
    assert user_email is not None
    await test_database_session.commit()
    await save_explanation(engine, letter_id, summary="Marke-Erklaerung")
    await save_ready_chat_message(
        engine, letter_id, ChatSenderRole.USER, "Marke-Frage zur Frist"
    )
    await save_ready_preview(engine, letter_id, "Marke-Antwort", ["Marke-Offen"])
    server = create_test_server(create_server_parts(test_database_session))

    # Act: every tool with a good input and with the ids of the user.
    answers: list[str] = []
    async with Client(server) as client:
        for tool in (await client.list_tools()).tools:
            needs_authority = "authority_id" in tool.input_schema["properties"]
            needs_query = "query" in tool.input_schema["properties"]
            for used_id in (authority_id, letter_id, user_id):
                arguments: dict[str, Any] = {}
                if needs_authority:
                    arguments["authority_id"] = str(used_id)
                if needs_query:
                    arguments["query"] = "Marke-Frage zur Frist"
                result = await client.call_tool(tool.name, arguments)
                answers.append(result.model_dump_json())
        catalog = await client.read_resource(AUTHORITY_CATALOG_URI)
        answers.append(catalog.model_dump_json())

    # Assert
    assert len(answers) == 10
    assert any(str(authority_id) in answer for answer in answers)
    for answer in answers:
        assert "Marke-" not in answer
        assert user_email not in answer
        assert str(user_id) not in answer
        assert str(letter_id) not in answer


@both_protocols
async def test_client_gets_the_filled_prompt(
    test_database_session: AsyncSession, mode: str
) -> None:
    allure.dynamic.story("MC-03")
    server = create_test_server(create_server_parts(test_database_session))

    async with Client(server, mode=mode) as client:
        result = await client.get_prompt(
            TOPIC_PROMPT_NAME, {"authority_name": "Jobcenter", "topic": "{topic} ক"}
        )

    [message] = result.messages
    assert isinstance(message.content, TextContent)
    assert message.role == "user"
    assert message.content.text == "Authority: Jobcenter. Topic: {topic} ক."
    # A prompt reads nothing and saves nothing.
    assert await count_rows(test_database_session, TokenUsage) == 0
