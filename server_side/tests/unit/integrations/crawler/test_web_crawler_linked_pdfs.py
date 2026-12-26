"""Unit tests for the real crawler: fetch the PDFs that a page links to."""

import logging
from contextlib import aclosing

import allure
import httpx
import pytest

from app.integrations.crawler import web_crawler
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawledDocumentKind,
    CrawlErrorCode,
    CrawlFailureReason,
    SkippedLinkedPdf,
)
from tests.support.simulated_web import (
    PUBLIC_IPV4_ADDRESS,
    SimulatedWeb,
    WebAnswer,
    redirect_to,
)

pytestmark = [allure.feature("knowledge")]

LINKS_STORY = "RAG §4"
SAFETY_STORY = "SECURITY §12"

HOST = "www.example.test"
SITE = f"https://{HOST}"
PAGE = f"{SITE}/page"
ROBOTS = f"{SITE}/robots.txt"
FIRST_PDF = f"{SITE}/first.pdf"
SECOND_PDF = f"{SITE}/second.pdf"

PDF_CONTENT = b"%PDF-1.7\n"


def _page_with_links(*links: str) -> WebAnswer:
    return WebAnswer(parts=("".join(f'<a href="{link}">' for link in links).encode(),))


def _pdf() -> WebAnswer:
    return WebAnswer(parts=(PDF_CONTENT,), headers={"Content-Type": "application/pdf"})


def _robots(line: str) -> WebAnswer:
    return WebAnswer(
        parts=(f"User-agent: *\n{line}".encode(),),
        headers={"Content-Type": "text/plain"},
    )


async def _crawl(web: SimulatedWeb) -> list[CrawledDocument | SkippedLinkedPdf]:
    # The first result is always the page, so only the rest is returned.
    page, *linked_results = [
        result async for result in web.build_crawler().crawl_page(PAGE)
    ]
    assert isinstance(page, CrawledDocument)
    return linked_results


async def test_crawl_page_returns_linked_pdfs_after_page() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            PAGE: _page_with_links("/second.pdf", "/first.pdf", "/second.pdf"),
            FIRST_PDF: _pdf(),
            SECOND_PDF: _pdf(),
        }
    )

    # Act
    results = await _crawl(web)

    # Assert: the order of the page, and one second between two requests.
    assert results == [
        CrawledDocument(
            kind=CrawledDocumentKind.PDF,
            requested_address=address,
            final_address=address,
            content=PDF_CONTENT,
        )
        for address in (SECOND_PDF, FIRST_PDF)
    ]
    assert web.requested_addresses == [ROBOTS, PAGE, SECOND_PDF, FIRST_PDF]
    assert web.clock.pauses == [1, 1, 1]


async def test_crawl_page_fetches_pdf_only_when_caller_asks_for_it() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb({PAGE: _page_with_links("/first.pdf"), FIRST_PDF: _pdf()})

    # Act: take only the page.
    async with aclosing(web.build_crawler().crawl_page(PAGE)) as results:
        await anext(results)

    # Assert
    assert web.requested_addresses == [ROBOTS, PAGE]


async def test_crawl_page_reads_no_link_before_the_caller_asks_for_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §8")

    # Arrange: remember when the page is read for its links.
    read_pages: list[bytes] = []

    def remember_page(
        content: bytes, _charset: str | None, **_options: str
    ) -> list[str]:
        read_pages.append(content)
        return []

    monkeypatch.setattr(web_crawler, "find_linked_pdfs", remember_page)
    web = SimulatedWeb({PAGE: _page_with_links("/first.pdf")})

    # Act: the caller scans the page while the crawler waits here.
    async with aclosing(web.build_crawler().crawl_page(PAGE)) as results:
        await anext(results)
        pages_read_before_the_scan = list(read_pages)
        with pytest.raises(StopAsyncIteration):
            await anext(results)

    # Assert
    assert pages_read_before_the_scan == []
    assert len(read_pages) == 1


async def test_crawl_page_keeps_the_address_of_the_link_after_a_redirect() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            PAGE: _page_with_links("/first.pdf"),
            FIRST_PDF: redirect_to("/second.pdf"),
            SECOND_PDF: _pdf(),
        }
    )

    # Act
    [pdf] = await _crawl(web)

    # Assert
    assert isinstance(pdf, CrawledDocument)
    assert (pdf.requested_address, pdf.final_address) == (FIRST_PDF, SECOND_PDF)


async def test_crawl_page_fetches_ten_pdfs_when_page_links_to_more() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    links = [f"/{number}.pdf" for number in range(1, 13)]
    web = SimulatedWeb(
        {PAGE: _page_with_links(*links), **{f"{SITE}{link}": _pdf() for link in links}}
    )

    # Act
    results = await _crawl(web)

    # Assert
    assert len(results) == 10
    assert web.requested_addresses[2:] == [f"{SITE}{link}" for link in links[:10]]


async def test_crawl_page_follows_no_link_when_page_is_a_pdf() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange: a PDF with HTML after its start.
    content = PDF_CONTENT + b'<a href="/first.pdf">'
    web = SimulatedWeb({PAGE: WebAnswer(parts=(content,)), FIRST_PDF: _pdf()})

    # Act and assert
    assert await _crawl(web) == []


async def test_crawl_page_uses_final_address_when_links_are_relative() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            PAGE: redirect_to("/folder/final"),
            f"{SITE}/folder/final": _page_with_links("a.pdf"),
            f"{SITE}/folder/a.pdf": _pdf(),
        }
    )

    # Act
    [result] = await _crawl(web)

    # Assert
    assert isinstance(result, CrawledDocument)
    assert result.final_address == f"{SITE}/folder/a.pdf"


@pytest.mark.parametrize(
    ("answer", "reason", "is_temporary"),
    [
        (WebAnswer(status_code=404), CrawlFailureReason.UNEXPECTED_STATUS, False),
        (WebAnswer(status_code=503), CrawlFailureReason.SERVER_NOT_AVAILABLE, True),
        (httpx.ReadError("broken"), CrawlFailureReason.CONNECTION_FAILED, True),
        # An HTML page behind the link, with many and with few bytes.
        (WebAnswer(), CrawlFailureReason.WRONG_CONTENT_TYPE, False),
        (WebAnswer(parts=(b"<p>",)), CrawlFailureReason.WRONG_CONTENT_TYPE, False),
        (
            redirect_to("https://other.test/a.pdf"),
            CrawlFailureReason.OTHER_SITE,
            False,
        ),
        (
            redirect_to("http://www.example.test/a.pdf"),
            CrawlFailureReason.ADDRESS_REFUSED,
            False,
        ),
    ],
)
async def test_crawl_page_goes_on_when_one_linked_pdf_fails(
    answer: WebAnswer | Exception, reason: CrawlFailureReason, is_temporary: bool
) -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            PAGE: _page_with_links("/first.pdf", "/second.pdf"),
            FIRST_PDF: answer,
            SECOND_PDF: _pdf(),
        }
    )

    # Act
    skipped_pdf, second_pdf = await _crawl(web)

    # Assert
    assert skipped_pdf == SkippedLinkedPdf(address=FIRST_PDF, reason=reason)
    assert reason.error_code == CrawlErrorCode.FETCH_FAILED
    assert reason.is_temporary == is_temporary
    assert isinstance(second_pdf, CrawledDocument)


async def test_crawl_page_skips_pdf_when_robots_file_forbids_it() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            ROBOTS: _robots("Disallow: /first"),
            PAGE: _page_with_links("/first.pdf", "/second.pdf"),
            FIRST_PDF: _pdf(),
            SECOND_PDF: _pdf(),
        }
    )

    # Act
    skipped_pdf, _ = await _crawl(web)

    # Assert: nothing was sent to the forbidden address.
    assert FIRST_PDF not in web.requested_addresses
    assert skipped_pdf == SkippedLinkedPdf(
        address=FIRST_PDF, reason=CrawlFailureReason.ROBOTS_DISALLOWED
    )


async def test_crawl_page_sends_nothing_when_pdf_is_on_another_site() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    other_pdf = "https://other.test/a.pdf"
    web = SimulatedWeb({PAGE: _page_with_links(other_pdf), other_pdf: _pdf()})

    # Act
    results = await _crawl(web)

    # Assert
    assert web.resolved_hosts == [HOST, HOST]
    assert results == []


async def test_crawl_page_checks_ip_address_again_when_it_fetches_a_pdf() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: the name leads into our network after the page.
    web = SimulatedWeb({PAGE: _page_with_links("/first.pdf"), FIRST_PDF: _pdf()})
    public_answer = [PUBLIC_IPV4_ADDRESS]
    web.ip_addresses_by_host[HOST] = [public_answer, public_answer, ["10.0.0.5"]]

    # Act
    results = await _crawl(web)

    # Assert
    assert web.requested_addresses == [ROBOTS, PAGE]
    assert results == [
        SkippedLinkedPdf(address=FIRST_PDF, reason=CrawlFailureReason.ADDRESS_REFUSED)
    ]


async def test_crawl_page_skips_all_pdfs_when_site_wants_very_long_pauses() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            ROBOTS: _robots("Crawl-delay: 30.5"),
            PAGE: _page_with_links("/first.pdf", "https://example.test/a.pdf"),
            FIRST_PDF: _pdf(),
        }
    )

    # Act
    results = await _crawl(web)

    # Assert: only the page was fetched, and also nothing from the bare host.
    assert web.requested_addresses == [ROBOTS, PAGE]
    assert [
        result.reason for result in results if isinstance(result, SkippedLinkedPdf)
    ] == [CrawlFailureReason.CRAWL_DELAY_TOO_LONG] * 2


async def test_crawl_page_skips_pdf_when_its_host_wants_very_long_pauses() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange: only the host without `www.` asks for a long pause.
    web = SimulatedWeb(
        {
            PAGE: _page_with_links("https://example.test/a.pdf"),
            "https://example.test/robots.txt": _robots("Crawl-delay: 31"),
            "https://example.test/a.pdf": _pdf(),
        }
    )

    # Act
    results = await _crawl(web)

    # Assert
    assert "https://example.test/a.pdf" not in web.requested_addresses
    assert results == [
        SkippedLinkedPdf(
            address="https://example.test/a.pdf",
            reason=CrawlFailureReason.CRAWL_DELAY_TOO_LONG,
        )
    ]


async def test_crawl_page_keeps_long_pause_when_pdf_is_on_host_without_www() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange: only the host with `www.` asks for a pause.
    web = SimulatedWeb(
        {
            ROBOTS: _robots("Crawl-delay: 20"),
            PAGE: _page_with_links("https://example.test/a.pdf"),
            "https://example.test/a.pdf": _pdf(),
        }
    )

    # Act
    await _crawl(web)

    # Assert: before the page, the second robots.txt and the PDF.
    assert web.clock.pauses == [20, 20, 20]


async def test_crawl_page_skips_rest_when_crawl_takes_too_long() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange: the first PDF needs nearly all of the 600 seconds.
    web = SimulatedWeb(
        {
            PAGE: _page_with_links("/first.pdf", "/second.pdf", "/third.pdf"),
            SECOND_PDF: _pdf(),
        }
    )

    def use_up_time() -> None:
        web.clock.seconds += 597

    web.answers[FIRST_PDF] = WebAnswer(parts=(PDF_CONTENT,), before_part=use_up_time)

    # Act
    first_pdf, *other_results = await _crawl(web)

    # Assert: the rest is a temporary problem and sends no request.
    assert isinstance(first_pdf, CrawledDocument)
    assert web.requested_addresses == [ROBOTS, PAGE, FIRST_PDF]
    assert other_results == [
        SkippedLinkedPdf(
            address=f"{SITE}/{name}.pdf",
            reason=CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED,
        )
        for name in ("second", "third")
    ]


async def test_crawl_page_skips_pdf_when_caller_needed_all_the_time() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange
    web = SimulatedWeb({PAGE: _page_with_links("/first.pdf"), FIRST_PDF: _pdf()})

    # Act: the caller works with the page until the crawl is over.
    async with aclosing(web.build_crawler().crawl_page(PAGE)) as results:
        await anext(results)
        web.clock.seconds += 600
        result = await anext(results)

    # Assert
    assert web.requested_addresses == [ROBOTS, PAGE]
    assert result == SkippedLinkedPdf(
        address=FIRST_PDF, reason=CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED
    )


async def test_crawl_page_logs_no_address_when_linked_pdf_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("RULES §8")

    # Arrange
    web = SimulatedWeb({PAGE: _page_with_links("/first.pdf")})

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        [skipped_pdf] = await _crawl(web)

    # Assert: the default answer of the simulated web is 404.
    [record] = [record for record in caplog.records if record.name.startswith("app")]
    assert vars(record)["host"] == HOST
    assert vars(record)["status_code"] == 404
    all_values = " ".join(str(value) for value in vars(record).values())
    assert "first.pdf" not in all_values
    assert HOST not in repr(skipped_pdf)
