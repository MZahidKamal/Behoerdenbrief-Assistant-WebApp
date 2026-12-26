"""The real crawler: it opens official web pages over HTTPS.

An address comes from outside, so every request follows the same steps, also
for robots.txt and after each redirect (SECURITY §12, MEMORY D-221):

1. Read the robots.txt of the host and check the address.
2. Wait, so the site gets at most one request per second.
3. Find the IP addresses of the host. All of them must be public.
4. Connect to exactly such an IP address. The name goes only into the `Host`
   header and into the check of the certificate. So a second answer of the name
   service cannot lead somewhere else.
5. Count the bytes while reading and stop at the limit.

Every request has its own HTTP client. So no cookie and no open connection
stays for the next one. No httpx error leaves this module, and log lines hold
only the host, the status and the reason (RULES §7, §8).
"""

import asyncio
import logging
import ssl
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Final

import httpx

from app.core.config import Settings
from app.core.public_web_address import (
    PublicWebAddressFormatError,
    PublicWebAddressTooLongError,
    normalize_public_web_address,
)
from app.core.request_size_limit import BYTES_PER_MEGABYTE
from app.core.uploaded_file_checks import (
    MAX_UPLOADED_FILE_BYTES,
    UploadedFileType,
    detect_file_type,
)
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawledDocumentKind,
    CrawlFailedError,
    CrawlFailureReason,
    SkippedLinkedPdf,
    create_crawl_error,
)
from app.integrations.crawler.linked_pdfs import find_linked_pdfs
from app.integrations.crawler.public_ip_addresses import (
    HostResolver,
    find_public_ip_addresses,
    resolve_host,
)
from app.integrations.crawler.robots_rules import (
    RobotsRules,
    drop_cut_last_line,
    parse_robots_rules,
)
from app.integrations.crawler.site_addresses import (
    complete_address,
    get_host,
    is_same_site,
)

logger = logging.getLogger(__name__)

# A crawl of one page with all its files ends after this time. The pauses count
# too, because a site can ask for long ones.
MAX_CRAWL_SECONDS: Final = 600.0

MIN_PAUSE_SECONDS: Final = 1.0
# A site that asks for a longer pause gets this one (RAG §4).
MAX_PAUSE_SECONDS: Final = 30.0

MAX_REDIRECTS: Final = 5
MAX_TRIED_IP_ADDRESSES: Final = 4
# One IP address that does not answer must not use up the whole time.
CONNECT_TIMEOUT_SECONDS: Final = 5.0

# RFC 9309 asks a crawler to read at least 500 KiB.
MAX_ROBOTS_FILE_BYTES: Final = 500 * 1024
# The limit of a PDF is the same as for an uploaded one.
MAX_DOCUMENT_BYTES: Final = {
    CrawledDocumentKind.HTML: 5 * BYTES_PER_MEGABYTE,
    CrawledDocumentKind.PDF: MAX_UPLOADED_FILE_BYTES,
}

HTML_CONTENT_TYPES: Final = frozenset({"text/html", "application/xhtml+xml"})
# So many bytes show whether a document is a PDF.
KIND_BYTES: Final = 5

REDIRECT_STATUSES: Final = frozenset(
    {
        HTTPStatus.MOVED_PERMANENTLY,
        HTTPStatus.FOUND,
        HTTPStatus.SEE_OTHER,
        HTTPStatus.TEMPORARY_REDIRECT,
        HTTPStatus.PERMANENT_REDIRECT,
    }
)
# The place in a response where we keep the link of a redirect.
REDIRECT_LINK_EXTENSION: Final = "redirect_link"


@dataclass(frozen=True)
class _Redirect:
    # What the server wrote into `Location`, or nothing.
    link: str


@dataclass(frozen=True)
class _DocumentAnswer:
    kind: CrawledDocumentKind
    content: bytes
    charset: str | None


@dataclass(frozen=True, kw_only=True)
class _CrawlerParts:
    # Everything that all crawls of one crawler share.
    user_agent: str
    request_timeout_seconds: float
    http_transport: httpx.AsyncBaseTransport | None
    host_resolver: HostResolver
    read_clock: Callable[[], float]
    sleep: Callable[[float], Awaitable[None]]


class HttpWebCrawler:
    """The crawler for real web sites. It has every method of `WebCrawler`.

    Args:
        user_agent: The name that a site sees, with the product name first.
        request_timeout_seconds: The time for one request with its redirects
            and name lookups. The pauses do not count.
        http_transport: Only for tests: a fake transport, so no network is
            used. `None` uses the real network.
        host_resolver: Finds the IP addresses of a host.
        read_clock: Tells the seconds of a clock that never jumps.
        sleep: Waits for some seconds.
    """

    def __init__(
        self,
        user_agent: str,
        request_timeout_seconds: float,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
        host_resolver: HostResolver = resolve_host,
        read_clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._parts = _CrawlerParts(
            user_agent=user_agent,
            request_timeout_seconds=request_timeout_seconds,
            http_transport=http_transport,
            host_resolver=host_resolver,
            read_clock=read_clock,
            sleep=sleep,
        )

    async def crawl_page(
        self, page_address: str
    ) -> AsyncGenerator[CrawledDocument | SkippedLinkedPdf]:
        """Fetch a page and then the PDFs that it links to, one after the other.

        Args:
            page_address: The address of an HTML page or of a PDF.

        Yields:
            First the page, then each linked PDF or why it was skipped.

        Raises:
            CrawlFailedError: The page cannot be fetched. A temporary problem
                is a `TemporaryCrawlFailedError`.
        """
        crawl = _Crawl(self._parts)
        normalized_address = _normalize_page_address(page_address)
        page = await crawl.fetch_page(normalized_address)

        # The caller scans the page now. When it is infected, the caller stops
        # here, so nobody reads it for its links (SECURITY §8).
        yield page

        # A PDF has no links that we follow. Reading a big page takes time, so
        # it runs in a thread and does not stop other work.
        pdf_addresses: list[str] = []
        if page.kind == CrawledDocumentKind.HTML:
            pdf_addresses = await asyncio.to_thread(
                find_linked_pdfs,
                page.content,
                page.charset,
                page_address=normalized_address,
                final_address=page.final_address,
            )

        # Only one document is in memory at a time.
        del page
        for pdf_address in pdf_addresses:
            yield await crawl.fetch_linked_pdf(pdf_address)


class _Crawl:
    # One crawl of one page. It remembers the rules of robots.txt and the time
    # of the last request, so it is never used for a second page.
    def __init__(self, parts: _CrawlerParts) -> None:
        self._parts = parts
        self._product_name = parts.user_agent.partition("/")[0].partition(" ")[0]
        self._robots_results: dict[str, RobotsRules | CrawlFailedError] = {}
        self._end_seconds = parts.read_clock() + MAX_CRAWL_SECONDS
        self._last_request_end_seconds: float | None = None
        # The longest pause that a host of this site asks for. With and without
        # `www.` it is often the same server, so it counts for both.
        self._crawl_delay_seconds = 0.0

    async def fetch_page(self, address: str) -> CrawledDocument:
        return await self._fetch_document(address, is_linked_pdf=False)

    async def fetch_linked_pdf(
        self, address: str
    ) -> CrawledDocument | SkippedLinkedPdf:
        # One broken link must not stop the crawl of the others.
        try:
            return await self._fetch_document(address, is_linked_pdf=True)
        except CrawlFailedError as error:
            return SkippedLinkedPdf(address=address, reason=error.reason)

    async def _fetch_document(
        self, address: str, *, is_linked_pdf: bool
    ) -> CrawledDocument:
        try:
            if is_linked_pdf:
                self._check_linked_pdfs_allowed()
            final_address, answer = await self._fetch(
                address,
                _read_linked_pdf if is_linked_pdf else _read_document,
                checks_robots=True,
                is_linked_pdf=is_linked_pdf,
            )
        except CrawlFailedError as error:
            logger.warning(
                "The crawler could not fetch an address",
                extra={
                    "host": get_host(address),
                    "status_code": error.status_code,
                    "error_type": error.reason.value,
                },
            )
            raise
        return CrawledDocument(
            kind=answer.kind,
            requested_address=address,
            final_address=final_address,
            content=answer.content,
            charset=answer.charset,
        )

    def _check_linked_pdfs_allowed(self) -> None:
        # A site that asks for a very long pause gets only the one page.
        if self._crawl_delay_seconds > MAX_PAUSE_SECONDS:
            raise create_crawl_error(CrawlFailureReason.CRAWL_DELAY_TOO_LONG)

    async def _fetch[Answer](
        self,
        address: str,
        read_answer: Callable[[httpx.Response], Awaitable[Answer]],
        *,
        checks_robots: bool,
        is_linked_pdf: bool = False,
    ) -> tuple[str, Answer]:
        # The steps are the same for the first address and after each redirect.
        current_address = address
        used_seconds = 0.0
        for _ in range(MAX_REDIRECTS + 1):
            if checks_robots:
                robots_rules = await self._get_robots_rules(get_host(current_address))
                # A new host can ask for a longer pause than the page did.
                if is_linked_pdf:
                    self._check_linked_pdfs_allowed()
                if not robots_rules.is_allowed(current_address):
                    raise create_crawl_error(CrawlFailureReason.ROBOTS_DISALLOWED)
            await self._wait_before_request()

            # The pauses and the reading of robots.txt do not use up the time.
            start_seconds = self._parts.read_clock()
            answer = await self._send_request(
                current_address,
                read_answer,
                self._parts.request_timeout_seconds - used_seconds,
            )
            used_seconds += self._parts.read_clock() - start_seconds
            if not isinstance(answer, _Redirect):
                return current_address, answer
            current_address = _follow_redirect(current_address, answer)
        raise create_crawl_error(CrawlFailureReason.TOO_MANY_REDIRECTS)

    async def _get_robots_rules(self, host: str) -> RobotsRules:
        # Read the file once per host. A failure is kept too, or every address
        # of this host would try it again.
        if host not in self._robots_results:
            try:
                _, robots_file = await self._fetch(
                    f"https://{host}/robots.txt", _read_robots_file, checks_robots=False
                )
            except CrawlFailedError as error:
                self._robots_results[host] = error
            else:
                robots_rules = await asyncio.to_thread(
                    parse_robots_rules, robots_file, self._product_name
                )
                self._robots_results[host] = robots_rules
                self._crawl_delay_seconds = max(
                    self._crawl_delay_seconds, robots_rules.crawl_delay_seconds
                )

        robots_result = self._robots_results[host]
        if isinstance(robots_result, CrawlFailedError):
            raise create_crawl_error(robots_result.reason, robots_result.status_code)
        return robots_result

    async def _wait_before_request(self) -> None:
        if self._last_request_end_seconds is None:
            return
        pause_seconds = min(
            max(MIN_PAUSE_SECONDS, self._crawl_delay_seconds), MAX_PAUSE_SECONDS
        )
        # A pause that ends after the crawl would be useless waiting.
        next_request_seconds = self._last_request_end_seconds + pause_seconds
        if next_request_seconds >= self._end_seconds:
            raise create_crawl_error(CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED)

        # A timer can end a little too early, so look at the clock again.
        while (wait_seconds := next_request_seconds - self._parts.read_clock()) > 0:
            await self._parts.sleep(wait_seconds)

    async def _send_request[Answer](
        self,
        address: str,
        read_answer: Callable[[httpx.Response], Awaitable[Answer]],
        request_seconds_left: float,
    ) -> Answer | _Redirect:
        # The time of the request is cut to what is left of the whole crawl.
        crawl_seconds_left = self._end_seconds - self._parts.read_clock()
        seconds_left = min(request_seconds_left, crawl_seconds_left)
        time_limit_reason = (
            CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED
            if crawl_seconds_left < request_seconds_left
            else CrawlFailureReason.REQUEST_TIME_LIMIT_REACHED
        )
        if seconds_left <= 0:
            raise create_crawl_error(time_limit_reason)

        try:
            async with asyncio.timeout(seconds_left):
                return await self._send_to_public_ip_address(address, read_answer)
        except TimeoutError:
            failure_reason = time_limit_reason
        except httpx.HTTPError as error:
            failure_reason = (
                CrawlFailureReason.BROKEN_CERTIFICATE
                if _is_certificate_error(error)
                else CrawlFailureReason.CONNECTION_FAILED
            )
        finally:
            self._last_request_end_seconds = self._parts.read_clock()

        # Outside the `except` block, so the httpx error is not attached to the
        # new one. Its text can hold the address.
        raise create_crawl_error(failure_reason)

    async def _send_to_public_ip_address[Answer](
        self,
        address: str,
        read_answer: Callable[[httpx.Response], Awaitable[Answer]],
    ) -> Answer | _Redirect:
        ip_addresses = await find_public_ip_addresses(
            get_host(address), self._parts.host_resolver
        )

        # When no connection is possible, the next IP address can still work. A
        # wrong certificate is a clear answer, so there is no second try.
        *other_ip_addresses, last_ip_address = ip_addresses[:MAX_TRIED_IP_ADDRESSES]
        for ip_address in other_ip_addresses:
            try:
                return await self._send_to_ip_address(address, ip_address, read_answer)
            except (httpx.ConnectError, httpx.ConnectTimeout) as error:
                if _is_certificate_error(error):
                    raise
        return await self._send_to_ip_address(address, last_ip_address, read_answer)

    async def _send_to_ip_address[Answer](
        self,
        address: str,
        ip_address: str,
        read_answer: Callable[[httpx.Response], Awaitable[Answer]],
    ) -> Answer | _Redirect:
        host = get_host(address)
        async with (
            # `trust_env=False`: no proxy, no certificates and no login data
            # from the environment. A proxy would look up the name again.
            httpx.AsyncClient(
                transport=self._parts.http_transport,
                trust_env=False,
                follow_redirects=False,
                timeout=httpx.Timeout(None, connect=CONNECT_TIMEOUT_SECONDS),
                event_hooks={"response": [_take_redirect_link]},
            ) as http_client,
            http_client.stream(
                "GET",
                # The checked IP address, never the name.
                httpx.URL(address).copy_with(host=ip_address),
                headers={
                    "Host": host,
                    "User-Agent": self._parts.user_agent,
                    "Accept": "text/html, application/xhtml+xml, application/pdf",
                    # A packed answer could grow in memory.
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
                # The certificate must belong to the name.
                extensions={"sni_hostname": host},
            ) as response,
        ):
            if response.status_code in REDIRECT_STATUSES:
                return _Redirect(response.extensions[REDIRECT_LINK_EXTENSION])
            return await read_answer(response)


def build_web_crawler(settings: Settings) -> HttpWebCrawler:
    """Build the crawler from the settings.

    Args:
        settings: The app settings.

    Returns:
        The crawler for real web sites.
    """
    return HttpWebCrawler(settings.crawler_user_agent, settings.crawler_timeout_seconds)


def _normalize_page_address(address: str) -> str:
    try:
        normalized_address = normalize_public_web_address(address)
    except PublicWebAddressFormatError, PublicWebAddressTooLongError:
        normalized_address = None
    if normalized_address is None:
        # Nothing is logged, because this address has no safe host.
        raise create_crawl_error(CrawlFailureReason.ADDRESS_REFUSED)
    return normalized_address


async def _take_redirect_link(response: httpx.Response) -> None:
    # httpx reads `Location` even when it does not follow it, and a broken link
    # looks like a network error then. So it never sees the header.
    response.extensions[REDIRECT_LINK_EXTENSION] = response.headers.pop("Location", "")


def _follow_redirect(address: str, redirect: _Redirect) -> str:
    try:
        next_address = complete_address(address, redirect.link)
    except PublicWebAddressFormatError, PublicWebAddressTooLongError:
        next_address = None
    if next_address is None or not redirect.link:
        raise create_crawl_error(CrawlFailureReason.ADDRESS_REFUSED)
    if not is_same_site(address, next_address):
        raise create_crawl_error(CrawlFailureReason.OTHER_SITE)
    return next_address


def _is_certificate_error(error: BaseException | None) -> bool:
    # httpx and httpcore put their own errors around the one of `ssl`. httpcore
    # also removes the cause, and then only the context still has it.
    while error is not None:
        if isinstance(error, ssl.SSLCertVerificationError):
            return True
        error = error.__cause__ or error.__context__
    return False


def _check_answer(response: httpx.Response) -> None:
    status_code = response.status_code
    if status_code != HTTPStatus.OK:
        is_temporary = (
            status_code == HTTPStatus.TOO_MANY_REQUESTS
            or status_code >= HTTPStatus.INTERNAL_SERVER_ERROR
        )
        raise create_crawl_error(
            CrawlFailureReason.SERVER_NOT_AVAILABLE
            if is_temporary
            else CrawlFailureReason.UNEXPECTED_STATUS,
            status_code,
        )

    # We asked for a plain answer. A server that packs it anyway is refused.
    content_encoding = response.headers.get("Content-Encoding", "")
    if content_encoding.strip().lower() not in {"", "identity"}:
        raise create_crawl_error(CrawlFailureReason.ENCODED_ANSWER)


async def _read_robots_file(response: httpx.Response) -> bytes:
    # RFC 9309 §2.3.1.3: without a robots.txt, everything is allowed. A `429`
    # says only that the server is busy.
    if (
        httpx.codes.is_client_error(response.status_code)
        and response.status_code != HTTPStatus.TOO_MANY_REQUESTS
    ):
        return b""
    _check_answer(response)

    # The rest of a too long file is ignored.
    content = bytearray()
    async for part in response.aiter_raw():
        content += part
        if len(content) > MAX_ROBOTS_FILE_BYTES:
            return drop_cut_last_line(bytes(content[:MAX_ROBOTS_FILE_BYTES]))
    return bytes(content)


async def _read_linked_pdf(response: httpx.Response) -> _DocumentAnswer:
    return await _read_document(response, needs_pdf=True)


async def _read_document(
    response: httpx.Response, *, needs_pdf: bool = False
) -> _DocumentAnswer:
    _check_answer(response)

    # The size is counted while reading, because `Content-Length` can be wrong
    # or missing. The first bytes decide which limit counts.
    content = bytearray()
    kind: CrawledDocumentKind | None = None
    async for part in response.aiter_raw():
        content += part
        if kind is None and len(content) >= KIND_BYTES:
            kind = _find_document_kind(content, response, needs_pdf=needs_pdf)
        if kind is not None and len(content) > MAX_DOCUMENT_BYTES[kind]:
            raise create_crawl_error(CrawlFailureReason.TOO_LARGE)

    # A very short page has no more bytes than this.
    if kind is None:
        kind = _find_document_kind(content, response, needs_pdf=needs_pdf)
    charset = _read_charset(response) if kind == CrawledDocumentKind.HTML else None
    return _DocumentAnswer(kind, bytes(content), charset)


def _find_document_kind(
    content: bytearray, response: httpx.Response, *, needs_pdf: bool
) -> CrawledDocumentKind:
    # Only its first bytes make a PDF. The content type proves nothing.
    if detect_file_type(bytes(content[:KIND_BYTES])) == UploadedFileType.PDF:
        return CrawledDocumentKind.PDF
    # A link to a PDF can lead to an HTML page, for example an error page.
    content_type = response.headers.get("Content-Type", "").partition(";")[0]
    if not needs_pdf and content_type.strip().lower() in HTML_CONTENT_TYPES:
        return CrawledDocumentKind.HTML
    raise create_crawl_error(CrawlFailureReason.WRONG_CONTENT_TYPE)


def _read_charset(response: httpx.Response) -> str | None:
    # A server can write any text here. Only a name that Python can use for a
    # text is returned.
    charset = response.charset_encoding
    if charset is None:
        return None
    try:
        b"a".decode(charset, errors="replace")
    except LookupError, ValueError:
        return None
    return charset
