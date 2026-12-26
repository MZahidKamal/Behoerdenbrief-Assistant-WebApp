"""Random test: the search gives the same result as a simple model (RAG §6.1).

The model is plain Python. It knows no vectors and no SQL: it compares angles
and counts words. It shares no code with the search.
"""

import random
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from fractions import Fraction
from math import cos
from uuid import UUID

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge.constants import IndexingStatus, KnowledgeSourceType
from app.features.knowledge.retrieval import SearchRules
from tests.support.database_rows import add_new_authority
from tests.support.knowledge_search import (
    ANSWER_TOKENS,
    CURRENT_MODEL_NAME,
    SEARCH_TIME,
    build_arrow_provider,
    save_searchable_source,
    search_as_a_caller,
)

pytestmark = [allure.feature("knowledge")]

CASE_COUNT = 150

# Five words with five different stems, and words without any stem.
WORDS = ("Antrag", "Frist", "Bescheid", "Miete", "Kind")
EMPTY_WORDS = "und der"

# The angles of chunks are steps of 0.2. No two different steps have the same
# distance to one of the query angles, so only equal arrows have equal places.
CHUNK_ANGLE_STEP = 0.2
QUERY_ANGLES = (0.03, 0.47, 0.91)

# Without a saved interval, a web page is too old after 60 days.
AGE_LIMIT_DAYS = 60


@dataclass(frozen=True, kw_only=True)
class ModelChunk:
    """What the model knows about one chunk.

    Attributes:
        chunk_id: The id of the saved chunk.
        source_id: The id of its source.
        title: The title of its source.
        source_url: The address of its source, or an empty text.
        position: Its place in the source.
        content: Its words.
        angle: The angle of its arrow.
    """

    chunk_id: UUID
    source_id: UUID
    title: str
    source_url: str
    position: int
    content: str
    angle: float

    @property
    def tie_key(self) -> tuple[str, str, int, UUID]:
        """The order of two chunks that are equally good."""
        return self.title, self.source_url, self.position, self.chunk_id

    def get_word_value(self, search_query: str) -> Fraction:
        """Calculate how well the words fit; 0 when no word is there."""
        counts = Counter(self.content.split())
        return sum(
            (
                Fraction(1, place * place)
                for word in set(search_query.split()) & set(WORDS)
                for place in range(1, counts[word] + 1)
            ),
            Fraction(0),
        )


@dataclass(frozen=True, kw_only=True)
class ModelResult:
    """What the search must give.

    Attributes:
        chunk_ids: The chunks in reading order.
        similarities: Their similarities, in the same order.
        is_weak: Whether the search is weak.
        has_searchable_source: Whether there is a source to search in.
        token_count: The tokens of the embedding.
        rare_cases: The names of the rare cases that happened.
    """

    chunk_ids: list[UUID]
    similarities: list[float]
    is_weak: bool
    has_searchable_source: bool
    token_count: int
    rare_cases: set[str]


def _calculate_result(
    chunks: list[ModelChunk],
    search_queries: list[str],
    *,
    chunk_count: int,
    rules: SearchRules,
) -> ModelResult:
    queries = [query for query in dict.fromkeys(search_queries) if query]
    if not queries or not chunks:
        return ModelResult(
            chunk_ids=[],
            similarities=[],
            is_weak=True,
            has_searchable_source=bool(chunks),
            token_count=0,
            rare_cases={"no query"} if chunks else {"no searchable source"},
        )

    def get_distance(chunk: ModelChunk) -> float:
        return min(abs(chunk.angle - angle) for angle in QUERY_ANGLES[: len(queries)])

    # Two lists for each query, and the parts of the score.
    scores: dict[ModelChunk, Fraction] = {}
    chunks_near_a_query: set[ModelChunk] = set()
    for query, angle in zip(queries, QUERY_ANGLES, strict=False):
        nearest = sorted(chunks, key=lambda c: (abs(c.angle - angle), c.tie_key))
        with_words = sorted(
            (chunk for chunk in chunks if chunk.get_word_value(query) > 0),
            key=lambda c: (-c.get_word_value(query), c.tie_key),
        )
        chunks_near_a_query.update(nearest[: rules.candidates_per_method])
        for ranking in (nearest, with_words):
            for index, chunk in enumerate(ranking[: rules.candidates_per_method]):
                part = Fraction(1, rules.rrf_k + index + 1)
                scores[chunk] = scores.get(chunk, Fraction(0)) + part

    # Take the best ones, each content once.
    selected: list[ModelChunk] = []
    for chunk in sorted(scores, key=lambda c: (-scores[c], get_distance(c), c.tie_key)):
        is_new = all(chunk.content != other.content for other in selected)
        if is_new and len(selected) < chunk_count:
            selected.append(chunk)

    source_order = list(dict.fromkeys(chunk.source_id for chunk in selected))
    in_reading_order = sorted(
        selected, key=lambda c: (source_order.index(c.source_id), c.position)
    )
    similarities = [cos(get_distance(chunk)) for chunk in in_reading_order]
    is_weak = max(similarities) < rules.min_similarity

    rare_cases = {
        "same content twice": len({c.content for c in scores}) < len(scores),
        "equal scores": len(set(scores.values())) < len(scores),
        "only full-text hit": not set(selected) <= chunks_near_a_query,
        "weak": is_weak,
        "not weak": not is_weak,
        "several sources": len(source_order) > 1,
    }
    return ModelResult(
        chunk_ids=[chunk.chunk_id for chunk in in_reading_order],
        similarities=similarities,
        is_weak=is_weak,
        has_searchable_source=True,
        token_count=ANSWER_TOKENS,
        rare_cases={name for name, happened in rare_cases.items() if happened},
    )


async def _save_random_sources(
    session: AsyncSession, authority_id: UUID, randomness: random.Random
) -> list[ModelChunk]:
    # Save some sources and give back the chunks that the search may use.
    searchable_chunks: list[ModelChunk] = []
    for _ in range(randomness.randint(0, 7)):
        source_type = randomness.choice(list(KnowledgeSourceType))
        age_days = randomness.choice([0, 59, 60, 61, 100])
        model_name = randomness.choice([CURRENT_MODEL_NAME] * 4 + ["fake/old", None])
        knowledge_source, saved_chunks = await save_searchable_source(
            session,
            authority_id,
            [
                (
                    " ".join(randomness.choices((*WORDS, "Haus"), k=length)),
                    randomness.randint(0, 12) * CHUNK_ANGLE_STEP,
                )
                for length in randomness.choices([1, 1, 5], k=randomness.randint(0, 6))
            ],
            source_type=source_type,
            indexing_status=randomness.choice(list(IndexingStatus)),
            title=randomness.choice(["Merkblatt", "Antrag", "Über uns"]),
            last_indexed_at=SEARCH_TIME - timedelta(days=age_days),
            embedding_model=model_name,
        )
        is_too_old = source_type == "url" and age_days > AGE_LIMIT_DAYS
        if is_too_old or model_name != CURRENT_MODEL_NAME:
            continue
        searchable_chunks += [
            ModelChunk(
                chunk_id=chunk.id,
                source_id=knowledge_source.id,
                title=knowledge_source.title,
                source_url=knowledge_source.source_url or "",
                position=chunk.chunk_position,
                content=chunk.content,
                # The first two numbers of the arrow give its angle back.
                angle=_read_angle(list(chunk.embedding)),
            )
            for chunk in saved_chunks
        ]
    return searchable_chunks


def _read_angle(embedding: list[float]) -> float:
    # The step whose cosine and sine are nearest to the two numbers.
    return min(
        (step * CHUNK_ANGLE_STEP for step in range(13)),
        key=lambda angle: abs(cos(angle) - embedding[0]),
    )


async def test_search_gives_the_result_of_a_simple_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RAG §6.1")

    randomness = random.Random(195)  # noqa: S311  (test data, no secret)
    rare_case_counts: Counter[str] = Counter()
    for case_number in range(CASE_COUNT):
        # Arrange: the first case has nothing at all. The rows of the earlier
        # cases stay, as the sources of other authorities.
        authority = await add_new_authority(test_database_session)
        is_empty_case = case_number == 0
        chunks = (
            []
            if is_empty_case
            else await _save_random_sources(
                test_database_session, authority.id, randomness
            )
        )
        search_queries = [
            " ".join(randomness.sample(WORDS, k=randomness.randint(0, 2)))
            or randomness.choice([EMPTY_WORDS, ""])
            for _ in range(0 if is_empty_case else randomness.randint(0, 3))
        ]
        rules = SearchRules(
            candidates_per_method=randomness.randint(1, 5),
            rrf_k=randomness.choice([1, 60]),
            min_similarity=randomness.choice([0.3, 0.9, 0.99]),
        )
        chunk_count = randomness.randint(1, rules.candidates_per_method)
        expected = _calculate_result(
            chunks, search_queries, chunk_count=chunk_count, rules=rules
        )
        query_count = len([query for query in dict.fromkeys(search_queries) if query])

        # Act
        result = await search_as_a_caller(
            test_database_session,
            authority.id,
            search_queries,
            build_arrow_provider(*QUERY_ANGLES[:query_count]),
            chunk_count=chunk_count,
            search_rules=rules,
        )

        # Assert
        assert [chunk.chunk_id for chunk in result.chunks] == expected.chunk_ids, (
            f"case {case_number}"
        )
        assert [chunk.similarity for chunk in result.chunks] == pytest.approx(
            expected.similarities, abs=1e-6
        )
        assert result.is_weak is expected.is_weak
        assert result.has_searchable_source is expected.has_searchable_source
        assert result.embedding_tokens == expected.token_count
        rare_case_counts.update(expected.rare_cases)

    # A rare case that never happens proves nothing.
    print(sorted(rare_case_counts.items()))
    assert all(
        rare_case_counts[name] >= 8
        for name in (
            "no searchable source",
            "no query",
            "same content twice",
            "equal scores",
            "only full-text hit",
            "weak",
            "not weak",
            "several sources",
        )
    ), rare_case_counts
