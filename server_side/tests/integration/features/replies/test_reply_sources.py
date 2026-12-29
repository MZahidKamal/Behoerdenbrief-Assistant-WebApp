"""Integration tests: the sources of a step that writes a reply (RAG §6.2, T-249).

The rows are on the TestDB, and a fake gives the vectors.
"""

import asyncio
import math
from collections.abc import Sequence
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge.knowledge_block_service import load_knowledge_blocks
from app.features.letters.chat_letter_service import (
    LetterForReply,
    find_letter_for_reply,
)
from app.features.replies import reply_sources_service
from app.features.replies.reply_sources_service import (
    ReplySourceTools,
    get_reply_sources,
)
from app.features.transactions.models import TokenUsage
from app.integrations.embeddings.base import (
    EmbeddingProvider,
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.prompt_building import KnowledgeBlock
from tests.support.database_rows import add_new_authority, add_new_transaction
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.fixed_clock import FixedClock
from tests.support.knowledge_search import (
    ANSWER_TOKENS,
    DEFAULT_SEARCH_RULES,
    SEARCH_TIME,
    build_arrow_provider,
    get_session_factory,
    save_searchable_source,
)

pytestmark = [allure.feature("replies")]

SOURCES_STORY = "RAG §6.2"
COST_STORY = "MEMORY D-349"

QUERIES = ("Frist verlängern", "Wohngeld Unterlagen")
FIRST_TEXT, SECOND_TEXT, THIRD_TEXT = "Erster Text", "Zweiter Text", "Dritter Text"


class _HangingProvider:
    """A provider that never answers."""

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        """Wait until somebody stops the call."""
        await asyncio.Event().wait()
        raise AssertionError("Nobody sets this event.")


async def _save_chunks(session: AsyncSession) -> tuple[UUID, list[UUID]]:
    authority = await add_new_authority(session)
    _, chunks = await save_searchable_source(
        session,
        authority.id,
        [(FIRST_TEXT, 0.0), (SECOND_TEXT, 0.1), (THIRD_TEXT, 0.2)],
        title="Merkblatt",
    )
    return authority.id, [chunk.id for chunk in chunks]


def _build_letter(
    authority_id: UUID,
    source_chunk_ids: Sequence[UUID],
    search_queries: tuple[str, ...] = QUERIES,
) -> LetterForReply:
    return LetterForReply(
        user_id=uuid4(),
        authority_id=authority_id,
        letter_text="Erfundener Brief",
        source_chunk_ids=tuple(source_chunk_ids),
        is_ready=True,
        search_queries=search_queries,
    )


async def _get_sources(
    session: AsyncSession,
    letter: LetterForReply,
    provider: EmbeddingProvider,
    *,
    chunk_count: int = 6,
) -> tuple[KnowledgeBlock, ...]:
    # The search has sessions of its own, so it sees only committed rows.
    transaction = await add_new_transaction(session)
    transaction_id = transaction.id
    stored_blocks = await load_knowledge_blocks(session, letter.source_chunk_ids)
    await session.commit()
    return await get_reply_sources(
        letter,
        stored_blocks,
        transaction_id=transaction_id,
        tools=ReplySourceTools(
            session_factory=get_session_factory(session),
            build_embedding_model=lambda: EmbeddingModel(
                provider=provider, provider_name="fake", model_name="search-model"
            ),
            search_rules=DEFAULT_SEARCH_RULES,
            chunk_count=chunk_count,
            clock=FixedClock(SEARCH_TIME),
        ),
    )


async def _list_paid_searches(
    session: AsyncSession,
) -> list[tuple[str, int, bool]]:
    rows = await session.scalars(select(TokenUsage))
    return [
        (row.operation_type, row.input_tokens, row.token_counts_complete)
        for row in rows
    ]


async def test_existing_sources_are_used_in_their_order_without_a_search(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    authority_id, chunk_ids = await _save_chunks(test_database_session)
    provider = FakeEmbeddingProvider()
    # One chunk stands there twice, and that does not mean that one is gone.
    letter = _build_letter(authority_id, [chunk_ids[2], chunk_ids[0], chunk_ids[2]])

    blocks = await _get_sources(test_database_session, letter, provider)

    assert [block.text for block in blocks] == [THIRD_TEXT, FIRST_TEXT]
    assert provider.received_requests == []
    assert await _list_paid_searches(test_database_session) == []


async def test_explanation_without_a_source_starts_no_search(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    authority_id, _ = await _save_chunks(test_database_session)
    provider = FakeEmbeddingProvider()

    blocks = await _get_sources(
        test_database_session, _build_letter(authority_id, []), provider
    )

    assert blocks == ()
    assert provider.received_requests == []


async def test_one_missing_source_gives_only_the_chunks_of_a_new_search(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    authority_id, chunk_ids = await _save_chunks(test_database_session)
    # The same words at another authority must never be found.
    other_authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, other_authority.id, [("Andere Behörde", 0.0)]
    )
    provider = build_arrow_provider(0.0, 0.0)

    # Act: the third chunk still exists, but it is not among the best two.
    blocks = await _get_sources(
        test_database_session,
        _build_letter(authority_id, [chunk_ids[2], uuid4()]),
        provider,
        chunk_count=2,
    )

    # Assert
    assert [block.chunk_id for block in blocks] == chunk_ids[:2]
    assert [block.text for block in blocks] == [FIRST_TEXT, SECOND_TEXT]
    assert {block.title for block in blocks} == {"Merkblatt"}
    [request] = provider.received_requests
    assert tuple(query.text for query in request.texts) == QUERIES
    assert await _list_paid_searches(test_database_session) == [
        ("retrieval_query", ANSWER_TOKENS, True)
    ]


async def test_weak_new_search_gives_no_source_but_is_paid(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    authority_id, _ = await _save_chunks(test_database_session)

    # The opposite direction of every chunk.
    blocks = await _get_sources(
        test_database_session,
        _build_letter(authority_id, [uuid4()], QUERIES[:1]),
        build_arrow_provider(math.pi),
    )

    assert blocks == ()
    assert await _list_paid_searches(test_database_session) == [
        ("retrieval_query", ANSWER_TOKENS, True)
    ]


@pytest.mark.parametrize("missing_part", ["query", "source"])
async def test_nothing_to_search_with_gives_no_source_and_costs_nothing(
    missing_part: str, test_database_session: AsyncSession
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    if missing_part == "query":
        authority_id, _ = await _save_chunks(test_database_session)
        letter = _build_letter(authority_id, [uuid4()], ())
    else:
        authority = await add_new_authority(test_database_session)
        letter = _build_letter(authority.id, [uuid4()])
    provider = FakeEmbeddingProvider()

    blocks = await _get_sources(test_database_session, letter, provider)

    assert blocks == ()
    assert provider.received_requests == []
    assert await _list_paid_searches(test_database_session) == []


@pytest.mark.parametrize(
    "error",
    [
        EmbeddingProviderUnavailableError(),
        EmbeddingRequestRefusedError("Invented refusal"),
    ],
    ids=["unavailable", "refused"],
)
async def test_provider_error_is_never_a_missing_source(
    error: EmbeddingProviderUnavailableError | EmbeddingRequestRefusedError,
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SOURCES_STORY)
    monkeypatch.setattr("app.features.knowledge.embedding.RETRY_PAUSE_SECONDS", 0.0)
    authority_id, chunk_ids = await _save_chunks(test_database_session)

    # Two good sources are left, but the third one is gone.
    with pytest.raises(type(error)):
        await _get_sources(
            test_database_session,
            _build_letter(authority_id, [*chunk_ids[:2], uuid4()]),
            FakeEmbeddingProvider([error, error]),
        )


async def test_search_that_takes_too_long_can_run_again_and_has_its_cost(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(COST_STORY)
    monkeypatch.setattr(reply_sources_service, "SOURCE_SEARCH_TIME_LIMIT_SECONDS", 0.5)
    authority_id, _ = await _save_chunks(test_database_session)

    # Act: without the limit this would hang, so the test stops it.
    with pytest.raises(EmbeddingProviderUnavailableError) as error:
        async with asyncio.timeout(10):
            await _get_sources(
                test_database_session,
                _build_letter(authority_id, [uuid4()]),
                _HangingProvider(),
            )

    # Assert: nobody knows what the stopped call cost, so it does not look free.
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__
    assert await _list_paid_searches(test_database_session) == [
        ("retrieval_query", 0, False)
    ]


async def test_unknown_letter_gives_nothing_for_the_reply(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.2")

    letter = await find_letter_for_reply(
        test_database_session, letter_id=uuid4(), encryption_keys=TEST_ENCRYPTION_KEYS
    )

    assert letter is None
