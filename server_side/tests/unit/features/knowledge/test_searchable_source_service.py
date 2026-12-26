"""Unit tests: how long the search uses a web page (RAG §6.1)."""

from datetime import UTC, datetime, timedelta

import allure
import pytest

from app.features.knowledge.constants import KnowledgeSourceType
from app.features.knowledge.searchable_source_service import (
    calculate_searchable_until,
    calculate_web_page_age_limit,
)

pytestmark = [allure.feature("knowledge"), allure.story("RAG §6.1: searchable source")]

LAST_GOOD_RUN = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
AGE_LIMIT = timedelta(days=61)


@pytest.mark.parametrize(
    ("interval_days", "limit_days"),
    [(1, 60), (29, 60), (30, 60), (31, 61), (365, 395)],
)
def test_age_limit_is_the_larger_of_both_rules(
    interval_days: int, limit_days: int
) -> None:
    assert calculate_web_page_age_limit(interval_days) == timedelta(days=limit_days)


def test_web_page_with_chunks_is_searchable_until_the_age_limit() -> None:
    searchable_until = calculate_searchable_until(
        source_type=KnowledgeSourceType.URL,
        chunk_count=1,
        last_indexed_at=LAST_GOOD_RUN,
        age_limit=AGE_LIMIT,
    )

    assert searchable_until == datetime(2027, 1, 1, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("source_type", "chunk_count", "last_indexed_at"),
    [
        (KnowledgeSourceType.PDF, 1, LAST_GOOD_RUN),
        (KnowledgeSourceType.TEXT, 1, LAST_GOOD_RUN),
        (KnowledgeSourceType.URL, 0, LAST_GOOD_RUN),
        (KnowledgeSourceType.URL, 1, None),
    ],
    ids=["pdf", "text", "no_chunks", "never_indexed"],
)
def test_other_sources_have_no_end_of_their_time(
    source_type: str, chunk_count: int, last_indexed_at: datetime | None
) -> None:
    searchable_until = calculate_searchable_until(
        source_type=source_type,
        chunk_count=chunk_count,
        last_indexed_at=last_indexed_at,
        age_limit=AGE_LIMIT,
    )

    assert searchable_until is None


def test_unknown_age_limit_gives_no_time() -> None:
    searchable_until = calculate_searchable_until(
        source_type=KnowledgeSourceType.URL,
        chunk_count=1,
        last_indexed_at=LAST_GOOD_RUN,
        age_limit=None,
    )

    assert searchable_until is None
