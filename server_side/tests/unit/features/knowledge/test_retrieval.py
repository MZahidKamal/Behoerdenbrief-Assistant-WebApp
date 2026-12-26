"""Unit tests: fusion, selection and weak retrieval (RAG §6.1, §9.5).

All ranks and scores are calculated by hand.
"""

from fractions import Fraction
from uuid import UUID

import allure
import pytest

from app.core.config import get_settings
from app.core.search_rules import SearchRules
from app.features.knowledge.repository import FoundChunk
from app.features.knowledge.retrieval import (
    KnowledgeSearchResult,
    fuse_rankings,
    is_weak_retrieval,
    select_best_chunks,
    sort_for_reading,
)

pytestmark = [allure.feature("knowledge")]

FUSION_STORY = "RAG §9.5: fusion"
WEAK_STORY = "RAG §9.5: weak retrieval"

A, B, C, D = (UUID(int=number) for number in range(1, 5))
FIRST_SOURCE = UUID(int=101)
SECOND_SOURCE = UUID(int=102)


def _build_chunk(
    chunk_id: UUID,
    *,
    similarity: float = 0.8,
    content: str | None = None,
    source_id: UUID = FIRST_SOURCE,
    title: str = "Merkblatt",
    source_url: str | None = None,
    position: int = 0,
) -> FoundChunk:
    # Without a content of its own, each chunk has another text.
    return FoundChunk(
        chunk_id=chunk_id,
        knowledge_source_id=source_id,
        source_title=title,
        source_url=source_url,
        section_title=None,
        document_url=None,
        page_number=None,
        content=content or f"Text {chunk_id}",
        chunk_position=position,
        similarity=similarity,
    )


def _select_ids(
    chunks: list[FoundChunk], scores: dict[UUID, Fraction], chunk_count: int = 6
) -> list[UUID]:
    best_chunks = select_best_chunks(chunks, scores, chunk_count=chunk_count)
    return [chunk.chunk_id for chunk in best_chunks]


# Fusion.


def test_fusion_adds_one_part_for_each_list() -> None:
    allure.dynamic.story(FUSION_STORY)

    scores = fuse_rankings([[A, B, C], [B, D], [D, B]], rrf_k=60)

    # The rank starts at 1, so the first place gives 1/61.
    assert scores == {
        A: Fraction(1, 61),
        B: Fraction(1, 62) + Fraction(1, 61) + Fraction(1, 62),
        C: Fraction(1, 63),
        D: Fraction(1, 62) + Fraction(1, 61),
    }


@pytest.mark.parametrize(
    ("rrf_k", "best_chunk_id"),
    # B has rank 3 in two lists, and A has the ranks 1 and 10.
    # With 60: B has 2/63 = 0.0317 and A has 1/61 + 1/70 = 0.0307.
    # With 1: B has 2/4 = 0.50 and A has 1/2 + 1/11 = 0.59.
    [(60, B), (1, A)],
)
def test_fusion_uses_the_constant(rrf_k: int, best_chunk_id: UUID) -> None:
    allure.dynamic.story(FUSION_STORY)

    others = [UUID(int=number) for number in range(1000, 1009)]
    rankings = [[A, C, D], [C, D, B], [D, C, B], [*others, A]]

    scores = fuse_rankings(rankings, rrf_k=rrf_k)

    assert max((A, B), key=scores.__getitem__) == best_chunk_id


def test_fusion_gives_equal_scores_in_every_order_of_the_lists() -> None:
    allure.dynamic.story(FUSION_STORY)

    # The ranks 1, 2, 3 in three orders. The sums of floats are not all equal.
    scores = fuse_rankings([[A, B, C], [B, C, A], [C, A, B]], rrf_k=60)

    assert scores[A] == scores[B] == scores[C]


def test_fusion_of_no_lists_and_of_empty_lists_is_empty() -> None:
    allure.dynamic.story(FUSION_STORY)

    assert fuse_rankings([], rrf_k=60) == {}
    assert fuse_rankings([[], []], rrf_k=60) == {}


# Selection.


def test_selection_takes_the_best_scores() -> None:
    allure.dynamic.story(FUSION_STORY)

    # The similarity does not count as long as the scores are different.
    chunks = [_build_chunk(A, similarity=0.9), _build_chunk(B), _build_chunk(C)]
    scores = {A: Fraction(1, 63), B: Fraction(1, 61), C: Fraction(1, 62)}

    assert _select_ids(chunks, scores) == [B, C, A]
    assert _select_ids(chunks, scores, chunk_count=2) == [B, C]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (_build_chunk(D, similarity=0.9), _build_chunk(A, title="Antrag")),
        (_build_chunk(D, title="Antrag"), _build_chunk(A, source_url="https://a")),
        (
            _build_chunk(D, source_url="https://a", position=5),
            _build_chunk(A, source_url="https://b", position=1),
        ),
        (_build_chunk(D, position=1), _build_chunk(A, position=2)),
        (_build_chunk(A), _build_chunk(D)),
    ],
    ids=["similarity", "title", "address", "position", "id"],
)
def test_selection_orders_equal_scores(first: FoundChunk, second: FoundChunk) -> None:
    allure.dynamic.story(FUSION_STORY)

    scores = {A: Fraction(1, 61), D: Fraction(1, 61)}
    expected_ids = [first.chunk_id, second.chunk_id]

    # The order in which the database gives the chunks changes nothing.
    assert _select_ids([first, second], scores) == expected_ids
    assert _select_ids([second, first], scores) == expected_ids


def test_selection_takes_the_same_content_only_once() -> None:
    allure.dynamic.story(FUSION_STORY)

    # A and C have the same text, and C has the better score. The free place
    # goes to B.
    chunks = [
        _build_chunk(A, content="Die Frist ist ein Monat."),
        _build_chunk(B),
        _build_chunk(C, content="Die Frist ist ein Monat."),
        # Not exactly the same text.
        _build_chunk(D, content="Die Frist ist ein Monat"),
    ]
    scores = {
        A: Fraction(1, 62),
        B: Fraction(1, 64),
        C: Fraction(1, 61),
        D: Fraction(1, 63),
    }

    assert _select_ids(chunks, scores, chunk_count=3) == [C, D, B]


def test_reading_order_keeps_the_chunks_of_a_source_together() -> None:
    allure.dynamic.story("RAG §6.1")

    best_chunks = [
        _build_chunk(A, source_id=SECOND_SOURCE, position=7),
        _build_chunk(B, source_id=FIRST_SOURCE, position=2),
        _build_chunk(C, source_id=SECOND_SOURCE, position=3),
        _build_chunk(D, source_id=FIRST_SOURCE, position=0),
    ]

    reading_order = [chunk.chunk_id for chunk in sort_for_reading(best_chunks)]

    # The second source has the best chunk, so it comes first.
    assert reading_order == [C, A, D, B]


# Weak retrieval.


@pytest.mark.parametrize(
    ("similarities", "is_weak"),
    [
        ([], True),
        ([0.49], True),
        # Exactly at the limit.
        ([0.5], False),
        # The best one decides, wherever it stands.
        ([0.1, 0.6, 0.2], False),
        ([-0.4, -0.2], True),
    ],
)
def test_retrieval_is_weak_below_the_limit(
    similarities: list[float], is_weak: bool
) -> None:
    allure.dynamic.story(WEAK_STORY)

    chunks = [
        _build_chunk(UUID(int=number), similarity=similarity)
        for number, similarity in enumerate(similarities, start=1)
    ]

    assert is_weak_retrieval(chunks, min_similarity=0.5) is is_weak


def test_retrieval_without_chunks_is_weak_also_for_the_lowest_limit() -> None:
    allure.dynamic.story(WEAK_STORY)

    assert is_weak_retrieval([], min_similarity=0.0) is True
    assert is_weak_retrieval([_build_chunk(A, similarity=0.0)], min_similarity=0) is (
        False
    )


# Settings and privacy.


def test_search_rules_come_from_the_settings() -> None:
    allure.dynamic.story("ARCHITECTURE §11")

    # Four different numbers, so no field can take the value of another one.
    settings = get_settings().model_copy(
        update={
            "retrieval_top_k": 3,
            "retrieval_candidates_per_method": 11,
            "rrf_k": 22,
            "retrieval_min_similarity": 0.33,
        }
    )

    assert SearchRules.from_settings(settings) == SearchRules(
        candidates_per_method=11, rrf_k=22, min_similarity=0.33
    )


def test_search_result_hides_the_text_of_its_chunks() -> None:
    allure.dynamic.story("SECURITY §15")

    result = KnowledgeSearchResult(
        chunks=(_build_chunk(A, content="Geheimwort"),),
        is_weak=False,
        has_searchable_source=True,
        embedding_tokens=1,
    )

    assert "Geheimwort" not in repr(result)
    assert "Geheimwort" not in str(result)
