"""The interface of the crawler: what it returns and how it fails.

The crawler opens addresses from outside with our server. So most reasons
below are safety rules (SECURITY §12). A crawl gives one document after the
other, so never all files are in memory together (MEMORY D-221).

Error texts and log lines never hold a full address, an IP address or content
(RULES §8). `repr` hides them too, because a printed object can end up in a
log line.
"""

from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

from app.core.exceptions import TemporaryError


class CrawlErrorCode(StrEnum):
    """The codes that a knowledge source stores (API_DESIGN §3.4)."""

    ROBOTS_DISALLOWED = "robots_disallowed"
    FETCH_FAILED = "fetch_failed"


class CrawlFailureReason(StrEnum):
    """Why an address was not fetched. The values are for log lines."""

    # The robots.txt of the site does not want it.
    ROBOTS_DISALLOWED = "robots_disallowed"
    CRAWL_DELAY_TOO_LONG = "crawl_delay_too_long"

    # The same request can work later.
    HOST_NOT_RESOLVED = "host_not_resolved"
    CONNECTION_FAILED = "connection_failed"
    REQUEST_TIME_LIMIT_REACHED = "request_time_limit_reached"
    CRAWL_TIME_LIMIT_REACHED = "crawl_time_limit_reached"
    SERVER_NOT_AVAILABLE = "server_not_available"

    # The same request would fail again.
    ADDRESS_REFUSED = "address_refused"
    BROKEN_CERTIFICATE = "broken_certificate"
    OTHER_SITE = "other_site"
    TOO_MANY_REDIRECTS = "too_many_redirects"
    UNEXPECTED_STATUS = "unexpected_status"
    ENCODED_ANSWER = "encoded_answer"
    WRONG_CONTENT_TYPE = "wrong_content_type"
    TOO_LARGE = "too_large"

    @property
    def error_code(self) -> CrawlErrorCode:
        """The code that a knowledge source stores for this reason."""
        if self in _ROBOTS_REASONS:
            return CrawlErrorCode.ROBOTS_DISALLOWED
        return CrawlErrorCode.FETCH_FAILED

    @property
    def is_temporary(self) -> bool:
        """Whether the same request can work a moment later."""
        return self in _TEMPORARY_REASONS


_ROBOTS_REASONS = frozenset(
    {CrawlFailureReason.ROBOTS_DISALLOWED, CrawlFailureReason.CRAWL_DELAY_TOO_LONG}
)
_TEMPORARY_REASONS = frozenset(
    {
        CrawlFailureReason.HOST_NOT_RESOLVED,
        CrawlFailureReason.CONNECTION_FAILED,
        CrawlFailureReason.REQUEST_TIME_LIMIT_REACHED,
        CrawlFailureReason.CRAWL_TIME_LIMIT_REACHED,
        CrawlFailureReason.SERVER_NOT_AVAILABLE,
    }
)


class CrawlFailedError(Exception):
    """An address was not fetched, and a second try would fail again.

    Use `create_crawl_error`, so a temporary reason gets the right class.

    Attributes:
        code: The code that a knowledge source stores.
        reason: The exact reason, for log lines.
        status_code: The HTTP status, or `None` when the status was not the
            cause.

    Args:
        reason: Why the address was not fetched.
        status_code: The HTTP status that was the cause.
    """

    def __init__(
        self, reason: CrawlFailureReason, status_code: int | None = None
    ) -> None:
        super().__init__(f"The crawler could not fetch an address: {reason}.")
        self.code = reason.error_code
        self.reason = reason
        self.status_code = status_code


class TemporaryCrawlFailedError(CrawlFailedError, TemporaryError):
    """An address was not fetched, but a second try can work."""


def create_crawl_error(
    reason: CrawlFailureReason, status_code: int | None = None
) -> CrawlFailedError:
    """Create the error for a reason.

    Args:
        reason: Why the address was not fetched.
        status_code: The HTTP status that was the cause.

    Returns:
        A `TemporaryCrawlFailedError` for a temporary reason, or else a
        `CrawlFailedError`.
    """
    if reason.is_temporary:
        return TemporaryCrawlFailedError(reason, status_code)
    return CrawlFailedError(reason, status_code)


class CrawledDocumentKind(StrEnum):
    """What a fetched document is, found in its content."""

    HTML = "html"
    PDF = "pdf"


@dataclass(frozen=True, kw_only=True)
class CrawledDocument:
    """One fetched page or PDF. Nobody has scanned or read it yet.

    Attributes:
        kind: HTML or PDF.
        requested_address: The address of the page or of the link, before any
            redirect. It has the fixed form of `normalize_public_web_address`,
            and it is the same in `SkippedLinkedPdf.address`.
        final_address: The address after all redirects.
        content: The bytes as the server sent them.
        charset: For HTML the charset from the header, when Python knows it.
            It is only what the server says, and `None` for a PDF.
    """

    kind: CrawledDocumentKind
    requested_address: str = field(repr=False)
    final_address: str = field(repr=False)
    content: bytes = field(repr=False)
    charset: str | None = None


@dataclass(frozen=True, kw_only=True)
class SkippedLinkedPdf:
    """A PDF that a page links to, but that was not fetched.

    Attributes:
        address: The address in the link.
        reason: Why it was not fetched. `reason.is_temporary` tells whether it
            can work later.
    """

    address: str = field(repr=False)
    reason: CrawlFailureReason


@runtime_checkable
class WebCrawler(Protocol):
    """What the backend needs from a crawler."""

    def crawl_page(
        self, page_address: str
    ) -> AsyncGenerator[CrawledDocument | SkippedLinkedPdf]:
        """Fetch a page and then the PDFs that it links to.

        Nothing is sent before the first document is asked for. Each PDF is
        fetched only when the caller asks for the next result. The page is read
        for its links only then too, so the caller can scan it before. Close
        the generator when you stop early (`contextlib.aclosing`).

        Args:
            page_address: The address of an HTML page or of a PDF.

        Returns:
            First the page, then each linked PDF or why it was skipped.

        Raises:
            CrawlFailedError: The page cannot be fetched. A temporary problem
                is a `TemporaryCrawlFailedError`.
        """
        ...
