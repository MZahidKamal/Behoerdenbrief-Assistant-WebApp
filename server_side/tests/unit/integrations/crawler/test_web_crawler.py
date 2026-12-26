"""Unit tests for the real crawler: fetch one page safely and politely."""

import logging
import ssl
from collections.abc import Callable
from contextlib import aclosing
from itertools import chain, repeat

import allure
import httpx
import pytest

from app.core.config import load_settings
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawledDocumentKind,
    CrawlErrorCode,
    CrawlFailedError,
    CrawlFailureReason,
    TemporaryCrawlFailedError,
    WebCrawler,
)
from app.integrations.crawler.web_crawler import build_web_crawler
from tests.support.simulated_web import (
    OTHER_PUBLIC_IPV4_ADDRESS,
    PUBLIC_IPV4_ADDRESS,
    PUBLIC_IPV6_ADDRESS,
    SIMULATED_USER_AGENT,
    SimulatedWeb,
    WebAnswer,
    redirect_to,
)

pytestmark = [allure.feature("knowledge")]

FETCH_STORY = "RAG §4"
SAFETY_STORY = "SECURITY §12"

HOST = "www.example.test"
PAGE = f"https://{HOST}/page"
OTHER_PAGE = f"https://{HOST}/other"
ROBOTS = f"https://{HOST}/robots.txt"

PDF_START = b"%PDF-1.7\n"
MEGABYTE = 1024 * 1024

TEXT_HEADERS = {"Content-Type": "text/plain"}


async def _fetch_page(web: SimulatedWeb, address: str = PAGE) -> CrawledDocument:
    async with aclosing(web.build_crawler().crawl_page(address)) as documents:
        page = await anext(documents)
    assert isinstance(page, CrawledDocument)
    return page


async def _fail_page(
    web: SimulatedWeb, address: str = PAGE, timeout_seconds: float = 20.0
) -> CrawlFailedError:
    crawler = web.build_crawler(timeout_seconds)
    with pytest.raises(CrawlFailedError) as raised:
        async with aclosing(crawler.crawl_page(address)) as documents:
            await anext(documents)
    return raised.value


def _robots(*lines: str) -> WebAnswer:
    robots_file = "\n".join(("User-agent: *", *lines)).encode()
    return WebAnswer(parts=(robots_file,), headers=TEXT_HEADERS)


# --- The document -----------------------------------------------------------


async def test_crawl_page_returns_html_when_page_is_html() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: the server sends the page in two parts.
    web = SimulatedWeb({PAGE: WebAnswer(parts=(b"<ht", b"ml>\xc3\xa4</html>"))})
    crawler = web.build_crawler()

    # Act
    documents = [document async for document in crawler.crawl_page(PAGE)]

    # Assert: the bytes stay as they are.
    assert documents == [
        CrawledDocument(
            kind=CrawledDocumentKind.HTML,
            requested_address=PAGE,
            final_address=PAGE,
            content=b"<html>\xc3\xa4</html>",
            charset="utf-8",
        )
    ]
    assert web.requested_addresses == [ROBOTS, PAGE]


@pytest.mark.parametrize(
    "content_type", ["application/pdf", "application/octet-stream", "text/html"]
)
async def test_crawl_page_returns_pdf_when_content_starts_as_pdf(
    content_type: str,
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: single bytes, so the start comes in many parts.
    headers = {"Content-Type": f"{content_type}; charset=utf-8"}
    parts = [bytes([byte]) for byte in PDF_START]
    web = SimulatedWeb({PAGE: WebAnswer(parts=parts, headers=headers)})

    # Act
    document = await _fetch_page(web)

    # Assert
    assert document.kind == CrawledDocumentKind.PDF
    assert document.content == PDF_START
    assert document.charset is None


@pytest.mark.parametrize(
    ("content_type", "charset"),
    [
        ("text/html; charset=ISO-8859-1", "iso-8859-1"),
        ('Text/HTML;charset="windows-1252"', "windows-1252"),
        ("application/xhtml+xml", None),
        ("text/html; charset=unknown-name", None),
        ("text/html; charset=hex", None),
        ("text/html; charset=", None),
    ],
)
async def test_crawl_page_returns_charset_when_python_knows_it(
    content_type: str, charset: str | None
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: a page with fewer bytes than the start of a PDF.
    answer = WebAnswer(parts=(b"<p>",), headers={"Content-Type": content_type})

    # Act
    document = await _fetch_page(SimulatedWeb({PAGE: answer}))

    # Assert
    assert document.kind == CrawledDocumentKind.HTML
    assert document.charset == charset


@pytest.mark.parametrize(
    ("headers", "content"),
    [
        ({"Content-Type": "text/plain"}, b"<html>text</html>"),
        ({"Content-Type": "application/json"}, b"{}"),
        ({}, b"<html>text</html>"),
        # The content type alone makes no PDF, and the start is at byte 0.
        ({"Content-Type": "application/pdf"}, b"<html>text</html>"),
        ({"Content-Type": "application/pdf"}, b"\n%PDF-1.7"),
        ({"Content-Type": "application/pdf"}, b"%PDF"),
        ({"Content-Type": "application/pdf"}, b""),
    ],
)
async def test_crawl_page_fails_when_type_is_wrong(
    headers: dict[str, str], content: bytes
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    web = SimulatedWeb({PAGE: WebAnswer(parts=(content,), headers=headers)})

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.WRONG_CONTENT_TYPE
    assert not isinstance(error, TemporaryCrawlFailedError)


@pytest.mark.parametrize(
    ("status_code", "reason"),
    [
        (201, CrawlFailureReason.UNEXPECTED_STATUS),
        (206, CrawlFailureReason.UNEXPECTED_STATUS),
        (304, CrawlFailureReason.UNEXPECTED_STATUS),
        (401, CrawlFailureReason.UNEXPECTED_STATUS),
        (403, CrawlFailureReason.UNEXPECTED_STATUS),
        (404, CrawlFailureReason.UNEXPECTED_STATUS),
        (410, CrawlFailureReason.UNEXPECTED_STATUS),
        (429, CrawlFailureReason.SERVER_NOT_AVAILABLE),
        (500, CrawlFailureReason.SERVER_NOT_AVAILABLE),
        (503, CrawlFailureReason.SERVER_NOT_AVAILABLE),
    ],
)
async def test_crawl_page_fails_when_status_is_not_200(
    status_code: int, reason: CrawlFailureReason
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    web = SimulatedWeb({PAGE: WebAnswer(status_code=status_code)})

    # Act
    error = await _fail_page(web)

    # Assert: only a busy or broken server is a temporary problem.
    assert error.reason == reason
    assert error.status_code == status_code
    assert error.code == CrawlErrorCode.FETCH_FAILED
    assert isinstance(error, TemporaryCrawlFailedError) == (
        reason == CrawlFailureReason.SERVER_NOT_AVAILABLE
    )


# --- Limits -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("first_bytes", "limit_megabytes"), [(b"<html>", 5), (PDF_START, 10)]
)
@pytest.mark.parametrize("content_length", [None, "10"])
async def test_crawl_page_stops_reading_when_document_is_too_large(
    first_bytes: bytes, limit_megabytes: int, content_length: str | None
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: one megabyte too much. `Content-Length` is missing or wrong.
    part = b"a" * 64 * 1024
    part_count = (limit_megabytes + 1) * MEGABYTE // len(part)
    parts = chain([first_bytes], repeat(part, part_count))
    headers = {"Content-Type": "text/html"}
    if content_length is not None:
        headers["Content-Length"] = content_length
    web = SimulatedWeb({PAGE: WebAnswer(parts=parts, headers=headers)})

    # Act
    error = await _fail_page(web)

    # Assert: reading ends at most one part after the limit.
    assert error.reason == CrawlFailureReason.TOO_LARGE
    assert not isinstance(error, TemporaryCrawlFailedError)
    assert web.sent_byte_count <= limit_megabytes * MEGABYTE + 64 * 1024


@pytest.mark.parametrize(
    ("first_bytes", "limit_megabytes"), [(b"<html>", 5), (PDF_START, 10)]
)
async def test_crawl_page_returns_document_when_size_is_exactly_the_limit(
    first_bytes: bytes, limit_megabytes: int
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    content = first_bytes.ljust(limit_megabytes * MEGABYTE, b"a")
    web = SimulatedWeb({PAGE: WebAnswer(parts=(content,))})

    # Act
    document = await _fetch_page(web)

    # Assert
    assert len(document.content) == limit_megabytes * MEGABYTE


@pytest.mark.parametrize("address", [PAGE, ROBOTS])
@pytest.mark.parametrize("content_encoding", ["gzip", "br", "identity, gzip", "x"])
async def test_crawl_page_fails_when_answer_is_packed(
    address: str, content_encoding: str
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: the other address gives a normal answer.
    headers = {"Content-Type": "text/html", "Content-Encoding": content_encoding}
    web = SimulatedWeb({PAGE: WebAnswer(), address: WebAnswer(headers=headers)})

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.ENCODED_ANSWER
    assert not isinstance(error, TemporaryCrawlFailedError)


async def test_crawl_page_returns_page_when_encoding_is_identity() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    headers = {"Content-Type": "text/html", "Content-Encoding": "Identity"}
    web = SimulatedWeb({PAGE: WebAnswer(headers=headers)})

    # Act
    document = await _fetch_page(web)

    # Assert
    assert document.content == b"<html>text</html>"


# --- robots.txt ---------------------------------------------------------------


async def test_crawl_page_sends_no_page_request_when_robots_file_forbids_it() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    web = SimulatedWeb({ROBOTS: _robots("Disallow: /page"), PAGE: WebAnswer()})

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.ROBOTS_DISALLOWED
    assert error.code == CrawlErrorCode.ROBOTS_DISALLOWED
    assert not isinstance(error, TemporaryCrawlFailedError)
    assert web.requested_addresses == [ROBOTS]


async def test_crawl_page_uses_own_group_when_robots_file_names_our_crawler() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: the version of our user agent is no part of the name.
    robots_file = b"User-agent: behoerdenbrief-assistant\nDisallow: /"
    robots_answer = WebAnswer(parts=(robots_file,), headers=TEXT_HEADERS)
    web = SimulatedWeb({ROBOTS: robots_answer, PAGE: WebAnswer()})

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.ROBOTS_DISALLOWED


@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 410])
async def test_crawl_page_returns_page_when_robots_file_is_missing(
    status_code: int,
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: the text of an error page is no robots.txt.
    robots_answer = WebAnswer(
        parts=(b"User-agent: *\nDisallow: /",), status_code=status_code
    )
    web = SimulatedWeb({ROBOTS: robots_answer, PAGE: WebAnswer()})

    # Act
    document = await _fetch_page(web)

    # Assert
    assert document.final_address == PAGE


@pytest.mark.parametrize(
    ("robots_answer", "reason"),
    [
        (WebAnswer(status_code=429), CrawlFailureReason.SERVER_NOT_AVAILABLE),
        (WebAnswer(status_code=500), CrawlFailureReason.SERVER_NOT_AVAILABLE),
        (WebAnswer(status_code=503), CrawlFailureReason.SERVER_NOT_AVAILABLE),
        (httpx.ConnectError("refused"), CrawlFailureReason.CONNECTION_FAILED),
        (httpx.ReadError("broken"), CrawlFailureReason.CONNECTION_FAILED),
    ],
)
async def test_crawl_page_fetches_nothing_when_robots_file_is_not_available(
    robots_answer: WebAnswer | Exception, reason: CrawlFailureReason
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    web = SimulatedWeb({ROBOTS: robots_answer, PAGE: WebAnswer()})

    # Act
    error = await _fail_page(web)

    # Assert
    assert web.requested_addresses == [ROBOTS]
    assert error.reason == reason
    assert isinstance(error, TemporaryCrawlFailedError)


async def test_crawl_page_ignores_rules_when_they_are_after_500_kibibytes() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: the cut goes through `Disallow: /page`. Its first half would be
    # another rule, `Disallow: /`.
    limit = 500 * 1024
    start = b"User-agent: *\nDisallow: /other\n".ljust(limit - 12, b"#") + b"\n"
    robots_file = start + b"Disallow: /page\nDisallow: /"
    assert robots_file[:limit].endswith(b"\nDisallow: /")
    robots_answer = WebAnswer(parts=(robots_file,), headers=TEXT_HEADERS)
    web = SimulatedWeb({ROBOTS: robots_answer, PAGE: WebAnswer()})

    # Act
    document = await _fetch_page(web)
    other_error = await _fail_page(web, OTHER_PAGE)

    # Assert: the rule before the cut counts.
    assert document.final_address == PAGE
    assert other_error.reason == CrawlFailureReason.ROBOTS_DISALLOWED


async def test_crawl_page_checks_robots_rules_again_when_page_redirects() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            ROBOTS: _robots("Disallow: /other"),
            PAGE: redirect_to("/other"),
            OTHER_PAGE: WebAnswer(),
        }
    )

    # Act
    error = await _fail_page(web)

    # Assert: the file was read only once.
    assert error.reason == CrawlFailureReason.ROBOTS_DISALLOWED
    assert web.requested_addresses == [ROBOTS, PAGE]


async def test_crawl_page_reads_robots_file_of_each_host_when_host_changes() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: the host without `www.` has other rules.
    web = SimulatedWeb(
        {
            PAGE: redirect_to("https://example.test/page"),
            "https://example.test/robots.txt": _robots("Disallow: /page"),
            "https://example.test/page": WebAnswer(),
        }
    )

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.ROBOTS_DISALLOWED
    assert web.requested_addresses == [ROBOTS, PAGE, "https://example.test/robots.txt"]


async def test_crawl_page_uses_rules_when_robots_file_redirects() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            ROBOTS: redirect_to("/robots/file.txt"),
            f"https://{HOST}/robots/file.txt": _robots("Disallow: /page"),
            PAGE: WebAnswer(),
        }
    )

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.ROBOTS_DISALLOWED


# --- Safe addresses -----------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "http://www.example.test/page",
        "https://127.0.0.1/page",
        "https://[::1]/page",
        "https://redis/page",
        "https://redis.internal/page",
        "https://user:password@www.example.test/page",
        "https://www.example.test:6379/page",
        "ftp://www.example.test/page",
        "no address",
        f"https://www.example.test/{'a' * 2000}",
    ],
)
async def test_crawl_page_sends_nothing_when_address_is_not_allowed(
    address: str,
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    web = SimulatedWeb({})

    # Act
    error = await _fail_page(web, address)

    # Assert
    assert error.reason == CrawlFailureReason.ADDRESS_REFUSED
    assert not isinstance(error, TemporaryCrawlFailedError)
    assert web.resolved_hosts == []
    assert web.requests == []


@pytest.mark.parametrize(
    "ip_addresses",
    [
        ["10.0.0.5"],
        [PUBLIC_IPV4_ADDRESS, "10.0.0.5"],
        [PUBLIC_IPV4_ADDRESS, "::ffff:10.0.0.5"],
        [PUBLIC_IPV4_ADDRESS, "64:ff9b::a00:5"],
    ],
)
async def test_crawl_page_sends_nothing_when_one_ip_address_is_not_public(
    ip_addresses: list[str],
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    web = SimulatedWeb({PAGE: WebAnswer()})
    web.ip_addresses_by_host[HOST] = [ip_addresses]

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.ADDRESS_REFUSED
    assert not isinstance(error, TemporaryCrawlFailedError)
    assert web.requests == []


async def test_crawl_page_checks_ip_address_again_when_page_redirects() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: the name leads into our network only after the redirect.
    web = SimulatedWeb({PAGE: redirect_to("/other"), OTHER_PAGE: WebAnswer()})
    public_answer = [PUBLIC_IPV4_ADDRESS]
    web.ip_addresses_by_host[HOST] = [public_answer, public_answer, ["10.0.0.5"]]

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.ADDRESS_REFUSED
    assert web.requested_addresses == [ROBOTS, PAGE]


async def test_crawl_page_connects_to_checked_ip_address_when_answer_changes() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: robots.txt and the page get a public address. Every later lookup,
    # for example one for the connection, would lead into our network.
    web = SimulatedWeb({PAGE: WebAnswer()})
    web.ip_addresses_by_host[HOST] = [
        [PUBLIC_IPV4_ADDRESS],
        [OTHER_PUBLIC_IPV4_ADDRESS],
        ["10.0.0.5"],
    ]

    # Act
    await _fetch_page(web)

    # Assert: one lookup per request, and the connection goes to its answer.
    assert [request.connected_host for request in web.requests] == [
        PUBLIC_IPV4_ADDRESS,
        OTHER_PUBLIC_IPV4_ADDRESS,
    ]
    assert web.resolved_hosts == [HOST, HOST]
    assert {request.certificate_name for request in web.requests} == {HOST}


async def test_crawl_page_keeps_path_and_query_when_it_connects_by_ip_address() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    address = f"https://{HOST}/a%2Fb%20c/?__blob=publicationFile&v=1%262"
    web = SimulatedWeb({address: WebAnswer()})
    web.ip_addresses_by_host[HOST] = [[PUBLIC_IPV6_ADDRESS]]

    # Act
    document = await _fetch_page(web, address)

    # Assert
    assert document.final_address == address
    assert web.requests[-1].connected_host == PUBLIC_IPV6_ADDRESS


async def test_crawl_page_tries_next_ip_address_when_connection_fails() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: IPv4 comes first, although the name service names it last.
    web = SimulatedWeb({PAGE: WebAnswer()})
    web.ip_addresses_by_host[HOST] = [
        [PUBLIC_IPV6_ADDRESS, PUBLIC_IPV4_ADDRESS, OTHER_PUBLIC_IPV4_ADDRESS]
    ]
    web.connection_errors = {
        PUBLIC_IPV4_ADDRESS: httpx.ConnectError("refused"),
        OTHER_PUBLIC_IPV4_ADDRESS: httpx.ConnectTimeout("slow"),
    }

    # Act
    await _fetch_page(web)

    # Assert
    tried_hosts = [request.connected_host for request in web.requests]
    assert tried_hosts[:3] == [
        PUBLIC_IPV4_ADDRESS,
        OTHER_PUBLIC_IPV4_ADDRESS,
        PUBLIC_IPV6_ADDRESS,
    ]


async def test_crawl_page_tries_four_ip_addresses_when_no_connection_works() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    ip_addresses = [f"93.184.215.{number}" for number in range(1, 7)]
    web = SimulatedWeb({PAGE: WebAnswer()})
    web.ip_addresses_by_host[HOST] = [ip_addresses]
    web.connection_errors = dict.fromkeys(ip_addresses, httpx.ConnectError("refused"))

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.CONNECTION_FAILED
    assert isinstance(error, TemporaryCrawlFailedError)
    assert [request.connected_host for request in web.requests] == ip_addresses[:4]


async def test_crawl_page_stops_at_first_ip_address_when_certificate_is_wrong() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: httpx keeps the error of `ssl` as the cause.
    certificate_error = httpx.ConnectError("wrong certificate")
    certificate_error.__cause__ = ssl.SSLCertVerificationError("wrong name")
    web = SimulatedWeb({PAGE: WebAnswer()})
    web.ip_addresses_by_host[HOST] = [[PUBLIC_IPV4_ADDRESS, OTHER_PUBLIC_IPV4_ADDRESS]]
    web.connection_errors = {PUBLIC_IPV4_ADDRESS: certificate_error}

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.BROKEN_CERTIFICATE
    assert not isinstance(error, TemporaryCrawlFailedError)
    assert len(web.requests) == 1


async def test_crawl_page_sends_only_needed_headers_when_site_sets_cookies() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: robots.txt and the redirect try to set a cookie.
    cookie_header = {"Set-Cookie": "id=1; Path=/"}
    web = SimulatedWeb(
        {
            ROBOTS: WebAnswer(headers=TEXT_HEADERS | cookie_header),
            PAGE: WebAnswer(
                headers={"Location": "/other"} | cookie_header, status_code=302
            ),
            OTHER_PAGE: WebAnswer(),
        }
    )

    # Act
    await _fetch_page(web)

    # Assert: exactly these headers, so no cookie, login data or `Referer`.
    assert len(web.requests) == 3
    for request in web.requests:
        assert dict(request.headers) == {
            "host": HOST,
            "user-agent": SIMULATED_USER_AGENT,
            "accept": "text/html, application/xhtml+xml, application/pdf",
            "accept-encoding": "identity",
            "connection": "close",
        }


# --- Redirects ----------------------------------------------------------------


@pytest.mark.parametrize("status_code", [301, 302, 303, 307, 308])
async def test_crawl_page_returns_final_address_when_page_redirects(
    status_code: int,
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            PAGE: redirect_to("other?x=1#part", status_code),
            f"{OTHER_PAGE}?x=1": WebAnswer(),
        }
    )

    # Act
    document = await _fetch_page(web)

    # Assert
    assert document.final_address == f"{OTHER_PAGE}?x=1"


@pytest.mark.parametrize(
    ("first_host", "second_host"),
    [("example.test", "www.example.test"), ("www.example.test", "example.test")],
)
async def test_crawl_page_follows_redirect_when_only_www_differs(
    first_host: str, second_host: str
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    second_page = f"https://{second_host}/page"
    web = SimulatedWeb(
        {
            f"https://{first_host}/page": redirect_to(second_page),
            second_page: WebAnswer(),
        }
    )

    # Act
    document = await _fetch_page(web, f"https://{first_host}/page")

    # Assert
    assert document.final_address == second_page


@pytest.mark.parametrize(
    ("link", "reason"),
    [
        ("http://www.example.test/other", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://93.184.215.14/other", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://127.0.0.1/other", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://redis/other", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://redis.internal/other", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://www.example.test:6379/", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://www.example.test@redis/", CrawlFailureReason.ADDRESS_REFUSED),
        ("file:///etc/passwd", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://[::1", CrawlFailureReason.ADDRESS_REFUSED),
        ("/" + "a" * 2000, CrawlFailureReason.ADDRESS_REFUSED),
        ("", CrawlFailureReason.ADDRESS_REFUSED),
        ("https://other.test/page", CrawlFailureReason.OTHER_SITE),
        ("//other.test/page", CrawlFailureReason.OTHER_SITE),
        ("https://files.example.test/page", CrawlFailureReason.OTHER_SITE),
        ("https://www.example.test.other.test/", CrawlFailureReason.OTHER_SITE),
    ],
)
async def test_crawl_page_stops_when_redirect_leads_to_forbidden_address(
    link: str, reason: CrawlFailureReason
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    web = SimulatedWeb({PAGE: redirect_to(link)})

    # Act
    error = await _fail_page(web)

    # Assert: nothing was sent to the new address, not even a name lookup.
    assert error.reason == reason
    assert not isinstance(error, TemporaryCrawlFailedError)
    assert web.requested_addresses == [ROBOTS, PAGE]
    assert set(web.resolved_hosts) == {HOST}


async def test_crawl_page_fetches_nothing_when_robots_file_redirects_away() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    web = SimulatedWeb(
        {ROBOTS: redirect_to("https://other.test/robots.txt"), PAGE: WebAnswer()}
    )

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.OTHER_SITE
    assert web.requested_addresses == [ROBOTS]


async def test_crawl_page_returns_page_when_it_redirects_five_times() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    pages = [f"https://{HOST}/{number}" for number in range(6)]
    answers: dict[str, WebAnswer | Exception] = {
        page: redirect_to(next_page)
        for page, next_page in zip(pages, pages[1:], strict=False)
    }
    web = SimulatedWeb({**answers, pages[5]: WebAnswer()})

    # Act
    document = await _fetch_page(web, pages[0])

    # Assert
    assert document.final_address == pages[5]


async def test_crawl_page_stops_after_five_redirects_when_they_are_endless() -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    web = SimulatedWeb({PAGE: redirect_to("/other"), OTHER_PAGE: redirect_to("/page")})

    # Act
    error = await _fail_page(web)

    # Assert: robots.txt, the page and five more requests.
    assert error.reason == CrawlFailureReason.TOO_MANY_REDIRECTS
    assert not isinstance(error, TemporaryCrawlFailedError)
    assert len(web.requests) == 7


# --- Pauses and time limits -----------------------------------------------------


@pytest.mark.parametrize(
    ("robots_line", "pause_seconds"),
    [
        ("Allow: /", 1),
        ("Crawl-delay: 0.2", 1),
        ("Crawl-delay: 2.5", 2.5),
        ("Crawl-delay: 30", 30),
        ("Crawl-delay: 86400", 30),
    ],
)
async def test_crawl_page_waits_between_requests_when_site_asks_for_it(
    robots_line: str, pause_seconds: float
) -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    web = SimulatedWeb(
        {
            ROBOTS: _robots(robots_line),
            PAGE: redirect_to("/other"),
            OTHER_PAGE: WebAnswer(),
        }
    )

    # Act
    await _fetch_page(web)

    # Assert
    start_seconds = web.requests[0].seconds
    assert [request.seconds - start_seconds for request in web.requests] == [
        0,
        pause_seconds,
        2 * pause_seconds,
    ]


async def test_crawl_page_starts_pause_after_answer_when_server_is_slow() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: robots.txt needs 7 seconds.
    web = SimulatedWeb({PAGE: WebAnswer()})
    web.answers[ROBOTS] = WebAnswer(before_part=_move_clock(web, 7))

    # Act
    await _fetch_page(web)

    # Assert: the second starts one second after the end of the first.
    assert web.requests[1].seconds - web.requests[0].seconds == 8


def _move_clock(web: SimulatedWeb, seconds: float) -> Callable[[], None]:
    def move_clock() -> None:
        web.clock.seconds += seconds

    return move_clock


async def test_crawl_page_waits_between_hosts_when_only_www_differs() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange
    second_page = "https://example.test/page"
    web = SimulatedWeb({PAGE: redirect_to(second_page), second_page: WebAnswer()})

    # Act
    await _fetch_page(web)

    # Assert: robots.txt and page of both hosts.
    assert len(web.requests) == 4
    assert web.clock.pauses == [1, 1, 1]


@pytest.mark.parametrize("slow_address", [ROBOTS, PAGE])
async def test_crawl_page_fails_when_server_sends_slowly(slow_address: str) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: an endless answer that never makes a long pause. So a limit for
    # each single step would never end it.
    slow_answer = WebAnswer(parts=repeat(b"<"), real_seconds_per_part=0.005)
    web = SimulatedWeb({PAGE: WebAnswer(), slow_address: slow_answer})

    # Act
    error = await _fail_page(web, timeout_seconds=0.1)

    # Assert
    assert error.reason == CrawlFailureReason.REQUEST_TIME_LIMIT_REACHED
    assert isinstance(error, TemporaryCrawlFailedError)


async def test_crawl_page_counts_time_of_all_redirects_when_they_are_slow() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: each name lookup needs 7 of the 20 seconds, so three fit.
    web = SimulatedWeb({PAGE: redirect_to("/page")})
    web.seconds_per_lookup = 7

    # Act
    error = await _fail_page(web)

    # Assert: robots.txt has its own time.
    assert error.reason == CrawlFailureReason.REQUEST_TIME_LIMIT_REACHED
    assert web.requested_addresses == [ROBOTS, PAGE, PAGE, PAGE]


async def test_crawl_page_does_not_count_pauses_when_site_wants_long_ones() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: a pause of 30 seconds is longer than the time of a request.
    web = SimulatedWeb(
        {
            ROBOTS: _robots("Crawl-delay: 30"),
            PAGE: redirect_to("/other"),
            OTHER_PAGE: WebAnswer(),
        }
    )

    # Act
    document = await _fetch_page(web)

    # Assert
    assert document.final_address == OTHER_PAGE


async def test_crawl_page_fails_when_next_pause_ends_after_the_crawl() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: after robots.txt, only 5 of the 600 seconds are left.
    web = SimulatedWeb({PAGE: WebAnswer()})
    robots_file = b"User-agent: *\nCrawl-delay: 5"
    web.answers[ROBOTS] = WebAnswer(
        parts=(robots_file,), headers=TEXT_HEADERS, before_part=_move_clock(web, 595)
    )

    # Act
    error = await _fail_page(web)

    # Assert: nobody waited for nothing.
    assert error.reason == CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED
    assert error.code == CrawlErrorCode.FETCH_FAILED
    assert isinstance(error, TemporaryCrawlFailedError)
    assert web.requested_addresses == [ROBOTS]
    assert web.clock.pauses == []


async def test_crawl_page_cuts_request_time_when_crawl_ends_soon() -> None:
    allure.dynamic.story(FETCH_STORY)

    # Arrange: after robots.txt and the pause, 0.1 seconds are left. The page
    # never ends.
    web = SimulatedWeb(
        {PAGE: WebAnswer(parts=repeat(b"<"), real_seconds_per_part=0.005)}
    )
    web.answers[ROBOTS] = WebAnswer(before_part=_move_clock(web, 598.9))

    # Act
    error = await _fail_page(web)

    # Assert
    assert error.reason == CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED
    assert web.requested_addresses == [ROBOTS, PAGE]


# --- Errors and logs ------------------------------------------------------------


@pytest.mark.parametrize(
    "http_error",
    [
        httpx.ConnectError(f"no way to {PAGE}"),
        httpx.ReadError(f"broken {PAGE}"),
        httpx.RemoteProtocolError(f"strange {PAGE}"),
    ],
)
async def test_crawl_page_hides_httpx_error_when_network_fails(
    http_error: Exception,
) -> None:
    allure.dynamic.story("RULES §7")

    # Arrange
    web = SimulatedWeb({PAGE: http_error})

    # Act
    error = await _fail_page(web)

    # Assert: a final failure logs the error with everything attached to it.
    assert error.reason == CrawlFailureReason.CONNECTION_FAILED
    assert isinstance(error, TemporaryCrawlFailedError)
    assert error.__cause__ is None
    assert error.__context__ is None
    assert "/page" not in str(error)


async def test_crawl_page_logs_only_host_status_and_reason_when_it_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("RULES §8")

    # Arrange
    web = SimulatedWeb({PAGE: WebAnswer(parts=(b"secret content",), status_code=503)})

    # Act
    with caplog.at_level(logging.DEBUG, logger="app"):
        await _fail_page(web)

    # Assert
    [record] = [record for record in caplog.records if record.name.startswith("app")]
    assert record.levelno == logging.WARNING
    assert vars(record)["host"] == HOST
    assert vars(record)["status_code"] == 503
    assert vars(record)["error_type"] == "server_not_available"
    all_values = " ".join(str(value) for value in vars(record).values())
    for hidden_text in ("/page", PUBLIC_IPV4_ADDRESS, "secret content"):
        assert hidden_text not in all_values


async def test_crawled_document_hides_address_and_content_when_printed() -> None:
    allure.dynamic.story("RULES §8")

    # Act
    printed_document = repr(await _fetch_page(SimulatedWeb({PAGE: WebAnswer()})))

    # Assert
    assert HOST not in printed_document
    assert "text" not in printed_document


def test_build_web_crawler_returns_crawler_from_settings() -> None:
    allure.dynamic.story("ARCHITECTURE §11")

    # Act
    crawler = build_web_crawler(load_settings(environment_file=None))

    # Assert
    assert isinstance(crawler, WebCrawler)
