"""Integration tests: the search in the knowledge sources on the TestDB (RAG §6.1).

Each query is an arrow, and so is each chunk. The similarity of both is the
cosine of the angle between them (`tests/support/knowledge_search.py`).
"""

import logging
import traceback
from collections.abc import Awaitable, Callable, Collection, Sequence
from datetime import timedelta
from math import cos
from uuid import UUID

import allure
import pytest
from sqlalchemy import Connection, delete, event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.search_rules import SearchRules
from app.features.knowledge import repository, service
from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.features.knowledge.embedding import EmbeddingAnswerInvalidError, UsedTokens
from app.features.knowledge.models import (
    ApplicationSetting,
    KnowledgeChunk,
    KnowledgeSource,
)
from app.features.knowledge.repository import FoundChunk
from app.features.knowledge.retrieval import KnowledgeSearchResult
from app.integrations.embeddings.base import (
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from tests.factories.knowledge import build_embedding
from tests.support.database_rows import add_new_authority
from tests.support.knowledge_search import (
    ANSWER_TOKENS,
    SEARCH_TIME,
    build_arrow_provider,
    build_search_scope,
    get_session_factory,
    save_searchable_source,
    search_as_a_caller,
)

pytestmark = [allure.feature("knowledge")]

SEARCH_STORY = "RAG §6.1"
SOURCE_STORY = "RAG §6.1: searchable source"
PRIVACY_STORY = "SECURITY §15"

GOOD_CONTENT = "Die Frist beträgt einen Monat."
ONE_MOMENT = timedelta(microseconds=1)

# A traceback also shows the lines of the test, so they use only this name.
PRIVATE_WORD = "Geheimwort"


def _read_contents(result: KnowledgeSearchResult) -> list[str]:
    return [chunk.content for chunk in result.chunks]


def _assert_nothing_to_search(
    result: KnowledgeSearchResult, provider: FakeEmbeddingProvider
) -> None:
    assert result == KnowledgeSearchResult(
        chunks=(), is_weak=True, has_searchable_source=False, embedding_tokens=0
    )
    # No call, so no money.
    assert provider.received_requests == []


# Which sources the search uses.


async def test_search_finds_only_chunks_of_the_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange: the chunk of the other authority is nearer and has more words.
    own_authority = await add_new_authority(test_database_session)
    other_authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, own_authority.id, [("Die Frist läuft.", 0.5)]
    )
    await save_searchable_source(
        test_database_session, other_authority.id, [("Frist für den Antrag", 0.0)]
    )

    # Act
    result = await search_as_a_caller(
        test_database_session,
        own_authority.id,
        ["Frist Antrag"],
        build_arrow_provider(0.0),
    )

    # Assert
    assert _read_contents(result) == ["Die Frist läuft."]


async def test_search_without_a_source_makes_no_embedding_call(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SOURCE_STORY)

    # Arrange: only another authority has a source, and one has no chunks.
    authority = await add_new_authority(test_database_session)
    other_authority = await add_new_authority(test_database_session)
    await save_searchable_source(test_database_session, authority.id, [])
    await save_searchable_source(
        test_database_session, other_authority.id, [(GOOD_CONTENT, 0.0)]
    )
    provider = build_arrow_provider(0.0)

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, ["Frist"], provider
    )

    # Assert
    _assert_nothing_to_search(result, provider)


@pytest.mark.parametrize(
    ("interval_days", "limit_days"),
    # 60 days, or the interval and 30 days, when that is more. Without a saved
    # interval, the default of 30 days holds.
    [(None, 60), (10, 60), (30, 60), (31, 61), (45, 75)],
)
@pytest.mark.parametrize("is_too_old", [False, True], ids=["at_limit", "too_old"])
async def test_search_uses_a_web_page_only_up_to_its_age_limit(
    test_database_session: AsyncSession,
    interval_days: int | None,
    limit_days: int,
    is_too_old: bool,
) -> None:
    allure.dynamic.story(SOURCE_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    if interval_days is not None:
        test_database_session.add(
            ApplicationSetting(
                setting_key="recrawl_interval_days", setting_value=interval_days
            )
        )
    oldest_good_time = SEARCH_TIME - timedelta(days=limit_days)
    await save_searchable_source(
        test_database_session,
        authority.id,
        [(GOOD_CONTENT, 0.0)],
        source_type=KnowledgeSourceType.URL,
        last_indexed_at=oldest_good_time - (ONE_MOMENT if is_too_old else timedelta()),
    )
    provider = build_arrow_provider(0.0)

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, ["Frist"], provider
    )

    # Assert
    if is_too_old:
        _assert_nothing_to_search(result, provider)
    else:
        assert _read_contents(result) == [GOOD_CONTENT]


@pytest.mark.parametrize("interval_days", [1, 30, 31, 365])
async def test_search_ends_exactly_at_the_time_that_the_admin_sees(
    test_database_session: AsyncSession, interval_days: int
) -> None:
    allure.dynamic.story(SOURCE_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    test_database_session.add(
        ApplicationSetting(
            setting_key="recrawl_interval_days", setting_value=interval_days
        )
    )
    knowledge_source, _ = await save_searchable_source(
        test_database_session,
        authority.id,
        [(GOOD_CONTENT, 0.0)],
        source_type=KnowledgeSourceType.URL,
        indexing_status=IndexingStatus.FAILED,
        error_code="fetch_failed",
    )
    admin_source = await service.get_source(test_database_session, knowledge_source.id)
    searchable_until = admin_source.searchable_until
    assert searchable_until is not None

    # Act
    result_at_the_time = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist"],
        build_arrow_provider(0.0),
        now=searchable_until,
    )
    later_provider = build_arrow_provider(0.0)
    result_one_moment_later = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist"],
        later_provider,
        now=searchable_until + ONE_MOMENT,
    )

    # Assert
    assert _read_contents(result_at_the_time) == [GOOD_CONTENT]
    _assert_nothing_to_search(result_one_moment_later, later_provider)


@pytest.mark.parametrize(
    "source_type", [KnowledgeSourceType.PDF, KnowledgeSourceType.TEXT]
)
async def test_search_uses_pdf_and_text_sources_of_every_age(
    test_database_session: AsyncSession, source_type: str
) -> None:
    allure.dynamic.story(SOURCE_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session,
        authority.id,
        [(GOOD_CONTENT, 0.0)],
        source_type=source_type,
        last_indexed_at=SEARCH_TIME - timedelta(days=2000),
    )

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, ["Frist"], build_arrow_provider(0.0)
    )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT]


@pytest.mark.parametrize(
    "embedding_model",
    ["fake/other-model", "other/search-model", None],
    ids=["other_model", "other_provider", "empty"],
)
async def test_search_never_uses_vectors_of_another_model(
    test_database_session: AsyncSession, embedding_model: str | None
) -> None:
    allure.dynamic.story(SOURCE_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session,
        authority.id,
        [(GOOD_CONTENT, 0.0)],
        embedding_model=embedding_model,
    )
    provider = build_arrow_provider(0.0)

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, ["Frist"], provider
    )

    # Assert
    _assert_nothing_to_search(result, provider)


async def test_search_leaves_out_only_the_source_of_another_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SOURCE_STORY)

    # Arrange: both searches would find the chunk of the old model first.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session,
        authority.id,
        [("Frist Antrag", 0.0)],
        embedding_model="fake/other-model",
    )
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.4)]
    )

    # Act
    result = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist Antrag"],
        build_arrow_provider(0.0),
    )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT]


@pytest.mark.parametrize("indexing_status", list(IndexingStatus))
async def test_search_uses_good_chunks_whatever_the_status_is(
    test_database_session: AsyncSession, indexing_status: IndexingStatus
) -> None:
    allure.dynamic.story(SOURCE_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session,
        authority.id,
        [(GOOD_CONTENT, 0.0)],
        source_type=KnowledgeSourceType.URL,
        indexing_status=indexing_status,
    )

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, ["Frist"], build_arrow_provider(0.0)
    )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT]
    assert result.has_searchable_source is True


# The German full-text search.

WORD_CHUNKS = {
    "return": "Die Rücksendung des Fragebogens ist kostenlos.",
    "street": "Ihre Straße und Hausnummer.",
    "law": "Das steht in § 28 SGB 5.",
    "insurance": "Die Kranken-Versicherung zahlt.",
    "name": "Das Formular von O'Neill.",
    "path": r"Der Ordner C:\Formulare liegt bereit.",
}


@pytest.mark.parametrize(
    ("search_query", "found_names"),
    [
        ("RÜCKSENDUNGEN", {"return"}),
        ("Strasse", {"street"}),
        ("straße", {"street"}),
        ("§ 28", {"law"}),
        ("SGB 5", {"law"}),
        # Postgres reads "-5" as a number of its own.
        ("SGB-5", {"law"}),
        ("Frist -28 Tage", {"law"}),
        ("Versicherung", {"insurance"}),
        # The signs of a web search are normal text here.
        ('"Fragebogen Rücksendung"', {"return"}),
        ("Straße -Fragebogen", {"street", "return"}),
        ("Straße or Fragebogen", {"street", "return"}),
        # The signs of the tsquery syntax, and the two that escape a word.
        ("Fragebogen & !Straße | (Hausnummer) <-> :*", {"street", "return"}),
        ("Fragebogen:*", {"return"}),
        ("O'Neill", {"name"}),
        ("'''", set[str]()),
        (r"C:\Formulare\ ", {"name", "path"}),
        (r"\' | 'Straße", {"street"}),
        ("https://amt.example.test/it's?a=b&c='d' Fragebogen", {"return"}),
        # Only words that every text has.
        ("der die das und", set[str]()),
        ("Quittung", set[str]()),
        # A compound word is one word for Postgres (known limit, MEMORY D-332).
        ("Fragebogenrücksendung", set[str]()),
    ],
)
async def test_word_search_takes_every_query_as_normal_text(
    test_database_session: AsyncSession, search_query: str, found_names: set[str]
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    _, chunks = await save_searchable_source(
        test_database_session,
        authority.id,
        [(content, 0.0) for content in WORD_CHUNKS.values()],
    )
    name_by_id = {
        chunk.id: name for chunk, name in zip(chunks, WORD_CHUNKS, strict=True)
    }

    # Act
    found_ids = await repository.find_chunks_with_words(
        test_database_session,
        build_search_scope(authority.id),
        search_query=search_query,
        limit=20,
    )

    # Assert
    assert {name_by_id[chunk_id] for chunk_id in found_ids} == found_names


async def test_word_search_finds_a_chunk_without_the_last_word(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange: the query of RAG §6.1. The chunk has three of its four words.
    authority = await add_new_authority(test_database_session)
    _, (chunk,) = await save_searchable_source(
        test_database_session,
        authority.id,
        [("Fragebogen zur Familienversicherung: Die Frist ist ein Monat.", 0.0)],
    )

    # Act
    found_ids = await repository.find_chunks_with_words(
        test_database_session,
        build_search_scope(authority.id),
        search_query="Fragebogen Familienversicherung Frist Rücksendung",
        limit=20,
    )

    # Assert
    assert found_ids == [chunk.id]


async def test_word_search_prefers_different_words_to_repeated_ones(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange: the positions are the wrong order. The long chunk shows that the
    # length of a chunk does not count.
    filler = "Die Krankenkasse prüft einmal im Jahr die Angaben zum Einkommen. " * 30
    contents = {
        "one word, 40 times": "Die Frist beginnt neu, und die Frist endet. " * 20,
        "two words": "Die Frist für den Fragebogen.",
        "all words, long": filler
        + "Fragebogen Familienversicherung Frist Rücksendung. "
        + filler,
    }
    authority = await add_new_authority(test_database_session)
    _, chunks = await save_searchable_source(
        test_database_session,
        authority.id,
        [(content, 0.0) for content in contents.values()],
    )
    name_by_id = {chunk.id: name for chunk, name in zip(chunks, contents, strict=True)}

    # Act
    found_ids = await repository.find_chunks_with_words(
        test_database_session,
        build_search_scope(authority.id),
        search_query="Fragebogen Familienversicherung Frist Rücksendung",
        limit=20,
    )

    # Assert
    assert [name_by_id[chunk_id] for chunk_id in found_ids] == [
        "all words, long",
        "two words",
        "one word, 40 times",
    ]


@pytest.mark.parametrize("word_count", [500, 20_000])
async def test_word_search_takes_a_very_long_query(
    test_database_session: AsyncSession, word_count: int
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    _, (chunk,) = await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )
    many_words = " ".join(f"wort{number}" for number in range(word_count))

    # Act
    found_ids = await repository.find_chunks_with_words(
        test_database_session,
        build_search_scope(authority.id),
        search_query=f"{many_words} Frist",
        limit=20,
    )

    # Assert
    assert found_ids == [chunk.id]


# The vector search.


async def test_vector_search_gives_all_candidates_beside_a_crowd_of_near_chunks(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §6.1: exact search")

    # Arrange: 300 chunks of another authority are nearer than the 25 own ones.
    # The settings end with the transaction. They make Postgres use every index
    # that it can use.
    own_authority = await add_new_authority(test_database_session)
    other_authority = await add_new_authority(test_database_session)
    _, own_chunks = await save_searchable_source(
        test_database_session,
        own_authority.id,
        [(f"Eigener Text {number}", 1.0 + number / 100) for number in range(25)],
    )
    await save_searchable_source(
        test_database_session,
        other_authority.id,
        [(f"Fremder Text {number}", number / 10_000) for number in range(300)],
    )
    for setting in ("enable_seqscan", "enable_sort"):
        await test_database_session.execute(text(f"SET LOCAL {setting} = off"))

    sent_statements: list[tuple[str, tuple[object, ...]]] = []

    def remember_statement(
        _connection: Connection,
        _cursor: object,
        statement: str,
        parameters: tuple[object, ...],
        *_: object,
    ) -> None:
        sent_statements.append((statement, tuple(parameters)))

    # Act
    assert isinstance(test_database_session.bind, AsyncEngine)
    event.listen(
        test_database_session.bind.sync_engine,
        "before_cursor_execute",
        remember_statement,
    )
    found_ids = await repository.find_nearest_chunks(
        test_database_session,
        build_search_scope(own_authority.id),
        query_vector=build_embedding(0.0),
        limit=20,
    )
    search_statement, search_parameters = sent_statements[-1]

    # Assert: all 20 come, and the plan of this statement has no HNSW index.
    assert found_ids == [chunk.id for chunk in own_chunks[:20]]
    connection = await test_database_session.connection()
    plan = await connection.exec_driver_sql(
        f"EXPLAIN {search_statement}", search_parameters
    )
    assert "ix_knowledge_chunks_embedding" not in "\n".join(plan.scalars())

    # The check of this test: with the same data and settings, a plain search
    # uses the index and loses its rows.
    plain_search = await test_database_session.scalars(
        text(
            "SELECT id FROM knowledge_chunks WHERE authority_id = :authority_id "
            "ORDER BY embedding <=> CAST(:query_vector AS vector) LIMIT 20"
        ),
        {
            "authority_id": own_authority.id,
            "query_vector": str(build_embedding(0.0)),
        },
    )
    assert len(plain_search.all()) < 20


async def test_both_searches_order_equal_chunks_by_title_and_position(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange: equal words and equal arrows. "Z" comes before "a" and "Ä" comes
    # last, as in Python, whatever the language of the database is.
    authority = await add_new_authority(test_database_session)
    expected_ids: dict[str, list[UUID]] = {}
    for title in ("a", "Ä", "Z"):
        _, chunks = await save_searchable_source(
            test_database_session,
            authority.id,
            [(GOOD_CONTENT, 0.0), (GOOD_CONTENT, 0.0)],
            title=title,
        )
        expected_ids[title] = [chunk.id for chunk in chunks]
    scope = build_search_scope(authority.id)

    # Act
    nearest_ids = await repository.find_nearest_chunks(
        test_database_session, scope, query_vector=build_embedding(0.0), limit=20
    )
    ids_with_words = await repository.find_chunks_with_words(
        test_database_session, scope, search_query="Frist", limit=20
    )

    # Assert
    ordered_ids = expected_ids["Z"] + expected_ids["a"] + expected_ids["Ä"]
    assert nearest_ids == ordered_ids
    assert ids_with_words == ordered_ids


# The whole search.


async def test_search_gives_everything_for_a_prompt_and_a_source_list(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    knowledge_source, _ = await save_searchable_source(
        test_database_session,
        authority.id,
        [],
        source_type=KnowledgeSourceType.URL,
        title="Familienversicherung",
        source_url="https://amt.example.test/familie",
    )
    chunk = KnowledgeChunk(
        knowledge_source_id=knowledge_source.id,
        authority_id=authority.id,
        chunk_position=4,
        content=GOOD_CONTENT,
        embedding=build_embedding(0.6),
        document_url="https://amt.example.test/merkblatt.pdf",
        page_number=3,
        section_title="Fristen",
        token_count=8,
    )
    test_database_session.add(chunk)
    await test_database_session.flush()
    provider = build_arrow_provider(0.0)

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, ["Frist"], provider
    )

    # Assert: the similarity first, because it is not an exact number.
    similarity = result.chunks[0].similarity
    assert similarity == pytest.approx(cos(0.6), abs=1e-6)
    assert result == KnowledgeSearchResult(
        chunks=(
            FoundChunk(
                chunk_id=chunk.id,
                knowledge_source_id=knowledge_source.id,
                source_title="Familienversicherung",
                source_url="https://amt.example.test/familie",
                section_title="Fristen",
                document_url="https://amt.example.test/merkblatt.pdf",
                page_number=3,
                content=GOOD_CONTENT,
                chunk_position=4,
                similarity=similarity,
            ),
        ),
        is_weak=False,
        has_searchable_source=True,
        embedding_tokens=ANSWER_TOKENS,
    )
    assert provider.received_model_names == ["search-model"]


async def test_search_cleans_the_queries_before_the_provider_gets_them(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §10")

    # Arrange
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )
    provider = build_arrow_provider(0.0)

    # Act: a number, a repeated query and a query without a letter.
    await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist 0123456789", "Frist", "12345"],
        provider,
    )

    # Assert
    (request,) = provider.received_requests
    assert [query.text for query in request.texts] == ["Frist"]


@pytest.mark.parametrize("search_queries", [[], ["", "123456"]], ids=["none", "empty"])
async def test_search_without_a_query_makes_no_embedding_call(
    test_database_session: AsyncSession, search_queries: list[str]
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )
    provider = build_arrow_provider()

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, search_queries, provider
    )

    # Assert: the authority has a source all the same.
    assert result == KnowledgeSearchResult(
        chunks=(), is_weak=True, has_searchable_source=True, embedding_tokens=0
    )
    assert provider.received_requests == []


async def test_chunk_of_the_word_search_gets_its_real_similarity(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange: with one candidate, the vector search takes only the first chunk
    # and the full-text search only the second one.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session,
        authority.id,
        [("Etwas anderes.", 0.1), (GOOD_CONTENT, 1.2)],
    )

    # Act
    result = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist"],
        build_arrow_provider(0.0),
        search_rules=SearchRules(candidates_per_method=1, rrf_k=60, min_similarity=0.5),
    )

    # Assert
    assert [chunk.similarity for chunk in result.chunks] == pytest.approx(
        [cos(0.1), cos(1.2)], abs=1e-6
    )


async def test_similarity_of_a_chunk_is_the_best_one_of_all_queries(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange: the chunk is near to the second of three queries.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 1.4)]
    )

    # Act
    result = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist", "Monat", "Antrag"],
        build_arrow_provider(0.0, 1.5, 0.2),
    )

    # Assert
    assert result.chunks[0].similarity == pytest.approx(cos(0.1), abs=1e-6)
    assert result.is_weak is False


@pytest.mark.parametrize(
    ("min_similarity", "is_weak"), [(0.5, False), (0.500001, True)]
)
async def test_weak_search_still_gives_its_chunks(
    test_database_session: AsyncSession, min_similarity: float, is_weak: bool
) -> None:
    allure.dynamic.story("RAG §8.2")

    # Arrange: the similarity of (1, 0, 0, 0) and (1, 1, 1, 1) is exactly 0.5.
    authority = await add_new_authority(test_database_session)
    knowledge_source, _ = await save_searchable_source(
        test_database_session, authority.id, []
    )
    test_database_session.add(
        KnowledgeChunk(
            knowledge_source_id=knowledge_source.id,
            authority_id=authority.id,
            chunk_position=0,
            content=GOOD_CONTENT,
            embedding=[1.0] * 4 + [0.0] * 764,
            token_count=8,
        )
    )

    # Act
    result = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist"],
        build_arrow_provider(0.0),
        search_rules=SearchRules(
            candidates_per_method=20, rrf_k=60, min_similarity=min_similarity
        ),
    )

    # Assert
    assert result.chunks[0].similarity == 0.5
    assert result.is_weak is is_weak
    assert _read_contents(result) == [GOOD_CONTENT]


async def test_content_of_two_sources_takes_only_one_place(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(SEARCH_STORY)

    # Arrange: two web pages link the same PDF. The titles are in the chunk
    # headers, so the two vectors are a little different.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.3)], title="Seite A"
    )
    await save_searchable_source(
        test_database_session,
        authority.id,
        [(GOOD_CONTENT, 0.1), ("Etwas anderes.", 0.9)],
        title="Seite B",
    )

    # Act
    result = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Quittung"],
        build_arrow_provider(0.0),
        chunk_count=2,
    )

    # Assert: the nearer one stays, and the free place is used.
    assert [(chunk.source_title, chunk.content) for chunk in result.chunks] == [
        ("Seite B", GOOD_CONTENT),
        ("Seite B", "Etwas anderes."),
    ]


# Transactions, and a source that changes during the search.


class _ActingProvider:
    # A provider that does something at the moment when it is called.
    def __init__(
        self, provider: FakeEmbeddingProvider, action: Callable[[], Awaitable[None]]
    ) -> None:
        self._provider = provider
        self._action = action

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        await self._action()
        return await self._provider.embed_texts(request, model_name)


async def test_no_transaction_is_open_while_the_provider_works(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RULES §4.2")

    # Arrange: ask the database itself, on a connection of its own.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )
    open_transaction_counts: list[int] = []

    async def count_open_transactions() -> None:
        async with get_session_factory(test_database_session)() as other_session:
            count = await other_session.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() "
                    "AND pid <> pg_backend_pid() AND xact_start IS NOT NULL "
                    "AND backend_type = 'client backend'"
                )
            )
            assert count is not None
            open_transaction_counts.append(count)

    # Act
    await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist"],
        _ActingProvider(build_arrow_provider(0.0), count_open_transactions),
    )

    # Assert
    assert open_transaction_counts == [0]


async def test_source_that_disappears_during_the_embedding_gives_an_empty_result(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §4")

    # Arrange
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )

    async def delete_all_sources() -> None:
        async with get_session_factory(test_database_session)() as other_session:
            await other_session.execute(delete(KnowledgeSource))
            await other_session.commit()

    # Act
    result = await search_as_a_caller(
        test_database_session,
        authority.id,
        ["Frist"],
        _ActingProvider(build_arrow_provider(0.0), delete_all_sources),
    )

    # Assert: the tokens are paid all the same.
    assert result == KnowledgeSearchResult(
        chunks=(),
        is_weak=True,
        has_searchable_source=False,
        embedding_tokens=ANSWER_TOKENS,
    )


async def test_chunks_that_disappear_after_the_search_are_still_loaded(
    test_database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §4")

    # Arrange: another transaction deletes the chunks between the statement
    # that finds them and the statement that loads their text.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0), ("Monat", 0.2)]
    )
    load_found_chunks = repository.load_found_chunks

    async def delete_and_load(
        database_session: AsyncSession,
        chunk_ids: Collection[UUID],
        *,
        query_vectors: Sequence[Sequence[float]],
    ) -> list[FoundChunk]:
        async with get_session_factory(test_database_session)() as other_session:
            await other_session.execute(delete(KnowledgeChunk))
            await other_session.commit()
        return await load_found_chunks(
            database_session, chunk_ids, query_vectors=query_vectors
        )

    monkeypatch.setattr(repository, "load_found_chunks", delete_and_load)

    # Act
    result = await search_as_a_caller(
        test_database_session, authority.id, ["Frist"], build_arrow_provider(0.0)
    )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT, "Monat"]


# Tokens and privacy.


async def test_search_counts_the_tokens_of_a_refused_answer(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §6.1")

    # Arrange: the answer has no vector, but the provider wants its money.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )
    provider = FakeEmbeddingProvider([EmbeddingResult(vectors=(), input_tokens=9)])
    used_tokens = UsedTokens()

    # Act and assert
    with pytest.raises(EmbeddingAnswerInvalidError):
        await search_as_a_caller(
            test_database_session,
            authority.id,
            ["Frist"],
            provider,
            used_tokens=used_tokens,
        )
    assert used_tokens.input_tokens == 9


async def test_query_over_the_limit_of_the_model_is_refused_and_not_cut(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §2")

    # Arrange: the fake refuses more than 2,048 tokens of 3 characters.
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )

    # Act and assert
    with pytest.raises(EmbeddingRequestRefusedError) as error_info:
        await search_as_a_caller(
            test_database_session,
            authority.id,
            [f"{PRIVATE_WORD} " * 600],
            FakeEmbeddingProvider(),
        )
    assert PRIVATE_WORD not in "".join(traceback.format_exception(error_info.value))


async def test_search_writes_no_log_line(
    test_database_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    await save_searchable_source(
        test_database_session, authority.id, [(GOOD_CONTENT, 0.0)]
    )

    # Act: the driver would refuse the second character and show the query.
    with caplog.at_level(logging.DEBUG, logger="app"):
        result = await search_as_a_caller(
            test_database_session,
            authority.id,
            ["Geheimwort\x00 Frist\ud800"],
            build_arrow_provider(0.0),
        )

    # Assert
    assert _read_contents(result) == [GOOD_CONTENT]
    assert [record for record in caplog.records if record.name.startswith("app")] == []


@pytest.mark.parametrize("search_name", ["vector", "words"])
async def test_database_error_does_not_show_the_query(
    test_database_session: AsyncSession, search_name: str
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    # Arrange: Postgres refuses a negative limit when the statement runs.
    authority = await add_new_authority(test_database_session)
    scope = build_search_scope(authority.id)

    # Act
    with pytest.raises(DBAPIError, match="LIMIT must not be negative") as error_info:
        if search_name == "vector":
            await repository.find_nearest_chunks(
                test_database_session,
                scope,
                query_vector=[0.123456] * 768,
                limit=-1,
            )
        else:
            await repository.find_chunks_with_words(
                test_database_session, scope, search_query=PRIVATE_WORD, limit=-1
            )

    # Assert: the whole traceback, as a log line would show it.
    error_text = "".join(traceback.format_exception(error_info.value))
    assert PRIVATE_WORD not in error_text
    assert "0.123456, " not in error_text
