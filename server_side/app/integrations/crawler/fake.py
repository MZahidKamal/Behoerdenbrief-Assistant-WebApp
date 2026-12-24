"""The fake crawler for tests. It opens no address."""

from collections.abc import AsyncGenerator, Mapping, Sequence

from app.integrations.crawler.base import (
    CrawledDocument,
    CrawlFailedError,
    CrawlFailureReason,
    create_crawl_error,
)


class FakeWebCrawler:
    """Returns the results that a test has set for each address.

    An address without a result fails like a page that does not exist.

    Args:
        results: For each page address the documents in their order, or the
            error that the crawl raises.

    Attributes:
        crawled_addresses: Every address that was crawled, in this order.
    """

    def __init__(
        self, results: Mapping[str, Sequence[CrawledDocument] | CrawlFailedError]
    ) -> None:
        self._results = dict(results)
        self.crawled_addresses: list[str] = []

    async def crawl_page(self, page_address: str) -> AsyncGenerator[CrawledDocument]:
        """Return the results of a page one after the other.

        Args:
            page_address: The address of the page.

        Yields:
            The documents of the test.

        Raises:
            CrawlFailedError: The test has set an error or nothing.
        """
        self.crawled_addresses.append(page_address)
        result = self._results.get(page_address)
        if result is None:
            raise create_crawl_error(CrawlFailureReason.UNEXPECTED_STATUS, 404)
        if isinstance(result, CrawlFailedError):
            raise result
        for document in result:
            yield document
