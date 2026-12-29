"""Integration tests: the tool `search_official_sources` on the TestDB (RAG §6.3).

Every test runs the tool through `run_tool`, as the chat and the MCP server do.
"""

import asyncio
import logging
import traceback
from dataclasses import replace
from datetime import timedelta
from typing import NoReturn
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import InvalidSettingsError
from app.features.authorities.models import Authority
from app.features.knowledge import paid_search_service, repository
from app.features.knowledge.constants import KnowledgeSourceType
from app.features.knowledge.tools import (
    SEARCH_OFFICIAL_SOURCES_TOOL,
    OfficialSourceChunk,
    SearchOfficialSourcesToolOutput,
)
from app.features.transactions.constants import TOKEN_USAGE_LOCK_TIMEOUT
from app.features.transactions.models import TokenUsage, Transaction
from app.integrations.embeddings.base import (
    EmbeddingProviderUnavailableError,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.llm.tools import (
    McpTokenPayer,
    ToolErrorCode,
    ToolResources,
    ToolRunResult,
    ToolScope,
    TransactionTokenPayer,
    run_tool,
)
from tests.factories.authorities import build_authority
from tests.factories.knowledge import build_embedding, build_knowledge_chunk
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_mcp_access_token,
    add_new_transaction,
    count_rows,
)
from tests.support.dummy_tools import create_scope
from tests.support.knowledge_search import (
    ANSWER_TOKENS,
    SEARCH_TIME,
    build_arrow_provider,
    create_search_resources,
    save_searchable_source,
)

pytestmark = [allure.feature("knowledge")]

TOOL_STORY = "RAG §6.3"
PAYER_STORY = "RAG §6.3: tokens"
SCOPE_STORY = "SECURITY §10a"
PRIVACY_STORY = "SECURITY §15"

GOOD_CONTENT = "Die Frist endet nach einem Monat."
PRIVATE_WORD = "Geheimwort"

NOTHING_FOUND = ToolRunResult(
    output=SearchOfficialSourcesToolOutput(found=False, chunks=()), error_code=None
)
NOT_FOUND = ToolRunResult(output=None, error_code=ToolErrorCode.NOT_FOUND)


def _create_mcp_scope(
    authority_id: UUID, mcp_access_token_id: UUID | None = None
) -> ToolScope:
    return create_scope(
        user_id=None,
        letter_id=None,
        authority_id=authority_id,
        token_payer=McpTokenPayer(mcp_access_token_id=mcp_access_token_id),
    )


def _create_chat_scope(authority_id: UUID, transaction_id: UUID) -> ToolScope:
    return create_scope(
        authority_id=authority_id,
        token_payer=TransactionTokenPayer(transaction_id=transaction_id),
    )


async def _run_search(
    scope: ToolScope, resources: ToolResources, query: str = "Frist"
) -> ToolRunResult:
    return await run_tool(
        SEARCH_OFFICIAL_SOURCES_TOOL, {"query": query}, scope, resources
    )


def _read_contents(result: ToolRunResult) -> list[str]:
    assert isinstance(result.output, SearchOfficialSourcesToolOutput)
    assert result.output.found is bool(result.output.chunks)
    return [chunk.content for chunk in result.output.chunks]


async def _read_token_usages(session: AsyncSession) -> list[TokenUsage]:
    return list(await session.scalars(select(TokenUsage)))


async def _read_counts(session: AsyncSession) -> list[tuple[int, bool]]:
    return [
        (row.input_tokens, row.token_counts_complete)
        for row in await _read_token_usages(session)
    ]


async def _save_authority_with_source(
    session: AsyncSession, *, is_active: bool = True
) -> UUID:
    authority = build_authority(is_active=is_active)
    await add_and_flush(session, authority)
    await save_searchable_source(session, authority.id, [(GOOD_CONTENT, 0.0)])
    return authority.id


# The result.


async def test_search_tool_gives_exactly_the_public_values(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOOL_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    source, _ = await save_searchable_source(
        test_database_session, authority.id, [], title="Merkblatt"
    )
    chunk = build_knowledge_chunk(
        source,
        content=GOOD_CONTENT,
        section_title="Fristen",
        document_url="https://amt.example.test/merkblatt.pdf",
        page_number=3,
    )
    await add_and_flush(test_database_session, chunk)
    scope = _create_mcp_scope(authority.id)
    expected_chunk = OfficialSourceChunk(
        id=chunk.id,
        source_title="Merkblatt",
        section_title="Fristen",
        document_url="https://amt.example.test/merkblatt.pdf",
        page_number=3,
        content=GOOD_CONTENT,
    )
    await test_database_session.commit()

    # Act
    result = await _run_search(
        scope,
        create_search_resources(test_database_session, build_arrow_provider(0.0)),
    )

    # Assert
    assert result == ToolRunResult(
        output=SearchOfficialSourcesToolOutput(found=True, chunks=(expected_chunk,)),
        error_code=None,
    )


@pytest.mark.parametrize("search_results_limit", [1, 4])
async def test_search_tool_gives_at_most_the_limit(
    test_database_session: AsyncSession, search_results_limit: int
) -> None:
    allure.dynamic.story(TOOL_STORY)

    # Arrange: five good chunks, the best one first.
    authority = await add_new_authority(test_database_session)
    contents = [f"Erfundener Absatz {letter}" for letter in "ABCDE"]
    await save_searchable_source(
        test_database_session,
        authority.id,
        [(content, 0.1 * position) for position, content in enumerate(contents)],
    )
    scope = _create_mcp_scope(authority.id)
    await test_database_session.commit()

    # Act
    result = await _run_search(
        scope,
        create_search_resources(
            test_database_session,
            build_arrow_provider(0.0),
            search_results_limit=search_results_limit,
        ),
    )

    # Assert
    assert _read_contents(result) == contents[:search_results_limit]


async def test_search_tool_never_gives_weak_chunks(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TOOL_STORY)

    # Arrange: the cosine of 1.2 is 0.36, below the limit of 0.5.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [("Etwas anderes", 1.2)]
    )
    scope = _create_mcp_scope(authority.id)
    await test_database_session.commit()

    # Act
    result = await _run_search(
        scope,
        create_search_resources(test_database_session, build_arrow_provider(0.0)),
    )

    # Assert: the search was paid all the same.
    assert result == NOTHING_FOUND
    assert len(await _read_token_usages(test_database_session)) == 1


async def test_search_tool_finds_only_searchable_sources_of_the_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SCOPE_STORY)

    # Arrange: every chunk fits perfectly, but only one may be found.
    authority_id = await _save_authority_with_source(test_database_session)
    other_authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, other_authority.id, [("Andere Behörde", 0.0)]
    )
    await save_searchable_source(
        test_database_session,
        authority_id,
        [("Anderes Modell", 0.0)],
        embedding_model="fake/old-model",
    )
    await save_searchable_source(
        test_database_session,
        authority_id,
        [("Alte Seite", 0.0)],
        source_type=KnowledgeSourceType.URL,
        last_indexed_at=SEARCH_TIME - timedelta(days=800),
    )
    await test_database_session.commit()

    # Act
    result = await _run_search(
        _create_mcp_scope(authority_id),
        create_search_resources(test_database_session, build_arrow_provider(0.0)),
    )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT]


# Active or not.


@pytest.mark.parametrize("is_known", [True, False])
async def test_mcp_search_does_not_find_an_inactive_or_unknown_authority(
    test_database_session: AsyncSession, is_known: bool
) -> None:
    allure.dynamic.story(SCOPE_STORY)

    # Arrange
    inactive_id = await _save_authority_with_source(
        test_database_session, is_active=False
    )
    await test_database_session.commit()
    provider = build_arrow_provider(0.0)

    # Act
    result = await _run_search(
        _create_mcp_scope(inactive_id if is_known else uuid4()),
        create_search_resources(test_database_session, provider),
    )

    # Assert: both look the same, and nothing was paid.
    assert result == NOT_FOUND
    assert provider.received_requests == []
    assert await _read_token_usages(test_database_session) == []


async def test_chat_search_still_works_with_an_inactive_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SCOPE_STORY)

    # Arrange: an admin has switched the authority off after the letter.
    authority_id = await _save_authority_with_source(
        test_database_session, is_active=False
    )
    transaction = await add_new_transaction(test_database_session)
    scope = _create_chat_scope(authority_id, transaction.id)
    await test_database_session.commit()

    # Act
    result = await _run_search(
        scope,
        create_search_resources(test_database_session, build_arrow_provider(0.0)),
    )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT]


# Who pays.


@pytest.mark.parametrize("caller", ["chat", "mcp_http", "mcp_local"])
async def test_search_tool_saves_one_complete_token_row(
    test_database_session: AsyncSession, caller: str
) -> None:
    allure.dynamic.story(PAYER_STORY)

    # Arrange
    authority_id = await _save_authority_with_source(test_database_session)
    transaction = await add_new_transaction(test_database_session)
    mcp_access_token = await add_new_mcp_access_token(test_database_session)
    transaction_id = transaction.id if caller == "chat" else None
    mcp_access_token_id = mcp_access_token.id if caller == "mcp_http" else None
    scope = (
        _create_mcp_scope(authority_id, mcp_access_token_id)
        if transaction_id is None
        else _create_chat_scope(authority_id, transaction_id)
    )
    await test_database_session.commit()

    # Act
    result = await _run_search(
        scope,
        create_search_resources(test_database_session, build_arrow_provider(0.0)),
    )

    # Assert: every column except the two that the database fills.
    assert _read_contents(result) == [GOOD_CONTENT]
    [token_usage] = await _read_token_usages(test_database_session)
    saved_values = {
        column.name: getattr(token_usage, column.name)
        for column in TokenUsage.__table__.columns
        if column.name not in {"id", "created_at"}
    }
    assert saved_values == {
        "transaction_id": transaction_id,
        "knowledge_source_id": None,
        "mcp_access_token_id": mcp_access_token_id,
        "operation_type": "retrieval_query" if caller == "chat" else "mcp_query",
        "provider_name": "fake",
        "model_name": "search-model",
        "used_fallback": False,
        "prompt_version": None,
        "tool_round_number": None,
        "input_tokens": ANSWER_TOKENS,
        "output_tokens": 0,
        "token_counts_complete": True,
    }


async def test_search_without_a_searchable_source_saves_no_token_row(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PAYER_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    scope = _create_mcp_scope(authority.id)
    await test_database_session.commit()
    provider = FakeEmbeddingProvider()

    # Act
    result = await _run_search(
        scope, create_search_resources(test_database_session, provider)
    )

    # Assert
    assert result == NOTHING_FOUND
    assert provider.received_requests == []
    assert await _read_token_usages(test_database_session) == []


async def test_token_row_stays_when_the_caller_rolls_back(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PAYER_STORY)

    # Arrange: the caller has written a row that it has not committed.
    authority_id = await _save_authority_with_source(test_database_session)
    transaction = await add_new_transaction(test_database_session)
    scope = _create_chat_scope(authority_id, transaction.id)
    await test_database_session.commit()
    await add_new_authority(test_database_session)

    # Act
    await _run_search(
        scope,
        create_search_resources(test_database_session, build_arrow_provider(0.0)),
    )
    await test_database_session.rollback()

    # Assert: the row of the caller is gone, the cost is not.
    assert await count_rows(test_database_session, Authority) == 1
    assert len(await _read_token_usages(test_database_session)) == 1


# Errors.


@pytest.mark.parametrize("error_class", [RuntimeError, asyncio.CancelledError])
async def test_failed_search_keeps_its_error_and_its_paid_tokens(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    error_class: type[BaseException],
) -> None:
    allure.dynamic.story(PAYER_STORY)

    # Arrange: the search breaks after the provider has answered.
    authority_id = await _save_authority_with_source(test_database_session)
    await test_database_session.commit()

    async def fail(*arguments: object, **values: object) -> NoReturn:
        raise error_class("invented problem")

    monkeypatch.setattr(repository, "find_nearest_chunks", fail)

    # Act
    with pytest.raises(error_class, match="invented problem"):
        await _run_search(
            _create_mcp_scope(authority_id),
            create_search_resources(test_database_session, build_arrow_provider(0.0)),
        )

    # Assert
    token_usages = await _read_token_usages(test_database_session)
    assert [row.input_tokens for row in token_usages] == [ANSWER_TOKENS]


async def test_provider_error_never_looks_like_an_empty_result(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("MEMORY D-076")

    # Arrange
    authority_id = await _save_authority_with_source(test_database_session)
    await test_database_session.commit()
    provider = FakeEmbeddingProvider(
        [EmbeddingProviderUnavailableError(), EmbeddingProviderUnavailableError()]
    )

    # Act
    [answer] = await asyncio.gather(
        _run_search(
            _create_mcp_scope(authority_id),
            create_search_resources(test_database_session, provider),
        ),
        return_exceptions=True,
    )

    # Assert: nobody has looked. Both calls were started, and nobody knows what
    # they cost, so the one row does not look free.
    assert isinstance(answer, EmbeddingProviderUnavailableError)
    assert await _read_counts(test_database_session) == [(0, False)]


async def test_search_after_a_second_try_has_incomplete_counts(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(PAYER_STORY)

    # Arrange: the first call gives no count, the second one answers.
    authority_id = await _save_authority_with_source(test_database_session)
    await test_database_session.commit()
    vector = tuple(build_embedding(0.0))
    provider = FakeEmbeddingProvider(
        [
            EmbeddingProviderUnavailableError(),
            EmbeddingResult(vectors=(vector,), input_tokens=ANSWER_TOKENS),
        ]
    )

    # Act
    result = await _run_search(
        _create_mcp_scope(authority_id),
        create_search_resources(test_database_session, provider),
    )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT]
    assert await _read_counts(test_database_session) == [(ANSWER_TOKENS, False)]


async def test_search_that_is_stopped_while_it_saves_keeps_its_tokens_in_the_log(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PAYER_STORY)

    # Arrange: the time limit of the caller ends exactly during the save.
    authority_id = await _save_authority_with_source(test_database_session)
    await test_database_session.commit()

    async def stop(*arguments: object, **values: object) -> NoReturn:
        raise asyncio.CancelledError

    monkeypatch.setattr(paid_search_service, "record_token_usage", stop)

    # Act
    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(asyncio.CancelledError),
    ):
        await _run_search(
            _create_mcp_scope(authority_id),
            create_search_resources(test_database_session, build_arrow_provider(0.0)),
        )

    # Assert
    [record] = caplog.records
    assert vars(record).get("input_tokens") == ANSWER_TOKENS
    assert vars(record).get("token_counts_complete") is True


async def test_broken_model_setting_stays_an_error(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("MEMORY D-076")
    authority_id = await _save_authority_with_source(test_database_session)
    await test_database_session.commit()

    def fail() -> NoReturn:
        raise InvalidSettingsError("invented setting")

    resources = replace(
        create_search_resources(test_database_session, FakeEmbeddingProvider()),
        build_embedding_model=fail,
    )

    with pytest.raises(InvalidSettingsError, match="invented setting"):
        await _run_search(_create_mcp_scope(authority_id), resources)


@pytest.mark.parametrize("search_fails", [False, True])
async def test_lock_on_the_transaction_row_ends_with_an_error(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    search_fails: bool,
) -> None:
    allure.dynamic.story(PAYER_STORY)

    # Arrange: the caller holds the row that the token row points to.
    assert timedelta(0) < TOKEN_USAGE_LOCK_TIMEOUT <= timedelta(seconds=10)
    monkeypatch.setattr(
        paid_search_service, "TOKEN_USAGE_LOCK_TIMEOUT", timedelta(milliseconds=100)
    )
    authority_id = await _save_authority_with_source(test_database_session)
    transaction = await add_new_transaction(test_database_session)
    transaction_id = transaction.id
    await test_database_session.commit()
    await test_database_session.execute(
        select(Transaction).where(Transaction.id == transaction_id).with_for_update()
    )

    async def fail(*arguments: object, **values: object) -> NoReturn:
        raise RuntimeError("invented problem")

    if search_fails:
        monkeypatch.setattr(repository, "find_nearest_chunks", fail)

    # Act: without the time limit this would hang, so the test stops it.
    with caplog.at_level(logging.DEBUG, logger="app"):
        [error] = await asyncio.gather(
            asyncio.wait_for(
                _run_search(
                    _create_chat_scope(authority_id, transaction_id),
                    create_search_resources(
                        test_database_session, build_arrow_provider(0.0)
                    ),
                ),
                timeout=10,
            ),
            return_exceptions=True,
        )

    # Assert: an error of the search stays the error that the caller sees.
    if search_fails:
        assert isinstance(error, RuntimeError)
    else:
        assert isinstance(error, DBAPIError)
        assert "lock timeout" in str(error)
    # The log line is all that is left of the cost.
    [record] = [record for record in caplog.records if record.name.startswith("app")]
    assert record.levelno == logging.ERROR
    assert record.exc_info is None
    assert vars(record).get("input_tokens") == ANSWER_TOKENS
    assert vars(record).get("operation_type") == "retrieval_query"
    assert vars(record).get("transaction_id") == transaction_id


@pytest.mark.parametrize("broken_part", ["provider", "search", "token row"])
async def test_errors_show_neither_the_query_nor_the_authority(
    test_database_session: AsyncSession,
    caplog: pytest.LogCaptureFixture,
    broken_part: str,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    # Arrange
    authority_id = await _save_authority_with_source(test_database_session)
    await test_database_session.commit()
    provider = build_arrow_provider(0.0)
    mcp_access_token_id = None
    if broken_part == "provider":
        provider = FakeEmbeddingProvider([EmbeddingRequestRefusedError()])
    if broken_part == "token row":
        # No such token exists, so the foreign key refuses the row.
        mcp_access_token_id = uuid4()
    resources = create_search_resources(test_database_session, provider)
    if broken_part == "search":
        # Postgres refuses a negative limit when the statement runs.
        resources = replace(
            resources,
            search_rules=replace(resources.search_rules, candidates_per_method=-1),
        )
    scope = _create_mcp_scope(authority_id, mcp_access_token_id)

    # Act
    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises((DBAPIError, EmbeddingRequestRefusedError)) as error_info,
    ):
        await _run_search(scope, resources, f"{PRIVATE_WORD} Frist")

    # Assert: the whole traceback and every value of every log line.
    visible_text = "".join(traceback.format_exception(error_info.value)) + "".join(
        str(vars(record)) for record in caplog.records
    )
    assert PRIVATE_WORD not in visible_text
    assert str(authority_id) not in visible_text
    assert GOOD_CONTENT not in visible_text
