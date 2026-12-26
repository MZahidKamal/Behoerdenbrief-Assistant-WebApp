"""Unit tests for the crawler interface, its errors and the fake."""

import allure
import pytest

from app.core.exceptions import TemporaryError
from app.features.knowledge.constants import KnowledgeSourceErrorCode
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawledDocumentKind,
    CrawlErrorCode,
    CrawlFailedError,
    CrawlFailureReason,
    WebCrawler,
    create_crawl_error,
)
from app.integrations.crawler.fake import FakeWebCrawler

pytestmark = [allure.feature("knowledge")]

ERROR_STORY = "RULES §7"

PAGE = "https://www.example.test/page"

ROBOTS_REASONS = {
    CrawlFailureReason.ROBOTS_DISALLOWED,
    CrawlFailureReason.CRAWL_DELAY_TOO_LONG,
}
TEMPORARY_REASONS = {
    CrawlFailureReason.HOST_NOT_RESOLVED,
    CrawlFailureReason.CONNECTION_FAILED,
    CrawlFailureReason.REQUEST_TIME_LIMIT_REACHED,
    CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED,
    CrawlFailureReason.SERVER_NOT_AVAILABLE,
}


@pytest.mark.parametrize("reason", list(CrawlFailureReason))
def test_create_crawl_error_sets_code_and_class_when_reason_is_given(
    reason: CrawlFailureReason,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Act
    error = create_crawl_error(reason, 418)

    # Assert: only a `TemporaryError` makes a background task try again.
    assert error.reason == reason
    assert error.status_code == 418
    assert isinstance(error, TemporaryError) == (reason in TEMPORARY_REASONS)
    assert error.code == (
        CrawlErrorCode.ROBOTS_DISALLOWED
        if reason in ROBOTS_REASONS
        else CrawlErrorCode.FETCH_FAILED
    )


def test_crawl_error_codes_are_codes_of_a_knowledge_source() -> None:
    allure.dynamic.story("API_DESIGN §3.4")

    # Act and assert: the crawler may not import the feature, so check it here.
    assert {code.value for code in CrawlErrorCode} <= {
        code.value for code in KnowledgeSourceErrorCode
    }


async def test_fake_web_crawler_returns_documents_when_test_has_set_them() -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Arrange
    document = CrawledDocument(
        kind=CrawledDocumentKind.HTML,
        requested_address=PAGE,
        final_address=PAGE,
        content=b"<p>",
    )
    crawler = FakeWebCrawler({PAGE: [document]})

    # Act
    results = [result async for result in crawler.crawl_page(PAGE)]

    # Assert
    assert isinstance(crawler, WebCrawler)
    assert results == [document]
    assert crawler.crawled_addresses == [PAGE]


@pytest.mark.parametrize(
    ("results", "reason"),
    [
        ({}, CrawlFailureReason.UNEXPECTED_STATUS),
        (
            {PAGE: create_crawl_error(CrawlFailureReason.CONNECTION_FAILED)},
            CrawlFailureReason.CONNECTION_FAILED,
        ),
    ],
)
async def test_fake_web_crawler_raises_error_when_page_has_no_document(
    results: dict[str, CrawlFailedError], reason: CrawlFailureReason
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Arrange
    crawler = FakeWebCrawler(results)

    # Act
    with pytest.raises(CrawlFailedError) as raised:
        _ = [result async for result in crawler.crawl_page(PAGE)]

    # Assert
    assert raised.value.reason == reason
