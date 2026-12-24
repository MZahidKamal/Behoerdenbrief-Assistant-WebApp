"""A small web for crawler tests: recorded answers, name service and clock.

Nothing here uses the network, and no test really waits for a pause.
"""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from dataclasses import dataclass, field

import httpx

from app.integrations.crawler.web_crawler import HttpWebCrawler

# Public IP addresses for the invented hosts. Nothing ever connects to them.
PUBLIC_IPV4_ADDRESS = "93.184.215.14"
OTHER_PUBLIC_IPV4_ADDRESS = "93.184.215.15"
PUBLIC_IPV6_ADDRESS = "2606:2800:21f:cb07:6820:80da:af6b:8b2c"

HTML_HEADERS = {"Content-Type": "text/html; charset=utf-8"}

SIMULATED_USER_AGENT = "Behoerdenbrief-Assistant/1.0"
SIMULATED_TIMEOUT_SECONDS = 20.0


class SecondsClock:
    """A clock that moves only when a test or a pause moves it."""

    def __init__(self) -> None:
        self.seconds = 1000.0
        self.pauses: list[float] = []

    def read(self) -> float:
        """Return the seconds of the clock.

        Returns:
            The seconds since an unknown moment, like `time.monotonic`.
        """
        return self.seconds

    async def sleep(self, seconds: float) -> None:
        """Remember the pause and move the clock forward without waiting.

        Args:
            seconds: The length of the pause.
        """
        self.pauses.append(seconds)
        self.seconds += seconds


@dataclass(frozen=True)
class WebAnswer:
    """The recorded answer of a web server.

    Attributes:
        parts: The body, in the parts in which it arrives.
        headers: The headers. `Content-Length` only when a test names it.
        status_code: The HTTP status.
        before_part: Runs before each part, for example to move the clock.
        real_seconds_per_part: A real pause before each part, for the tests of
            the time limit.
    """

    parts: Iterable[bytes] = (b"<html>text</html>",)
    headers: Mapping[str, str] = field(default_factory=lambda: HTML_HEADERS)
    status_code: int = 200
    before_part: Callable[[], None] | None = None
    real_seconds_per_part: float = 0.0


def redirect_to(link: str, status_code: int = 301) -> WebAnswer:
    """Build the answer that sends the crawler to another address.

    Args:
        link: The value of the header `Location`.
        status_code: The status of the redirect.

    Returns:
        The answer.
    """
    return WebAnswer(parts=(), headers={"Location": link}, status_code=status_code)


@dataclass(frozen=True)
class SentRequest:
    """One request that reached the simulated web.

    Attributes:
        address: The address with the name from the `Host` header.
        connected_host: The host of the connection.
        certificate_name: The name that the certificate must have.
        headers: The headers of the request.
        seconds: The time of the clock.
    """

    address: str
    connected_host: str
    certificate_name: object
    headers: httpx.Headers
    seconds: float


class _AnswerStream(httpx.AsyncByteStream):
    def __init__(self, answer: WebAnswer, web: SimulatedWeb) -> None:
        self._answer = answer
        self._web = web

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for part in self._answer.parts:
            if self._answer.before_part is not None:
                self._answer.before_part()
            await asyncio.sleep(self._answer.real_seconds_per_part)
            self._web.sent_byte_count += len(part)
            yield part


class SimulatedWeb(httpx.AsyncBaseTransport):
    """Gives recorded answers and remembers every request.

    An address without an answer gives `404`.

    Args:
        answers: The answer or the error for each address.
        clock: The clock that the crawler uses.
    """

    def __init__(
        self,
        answers: Mapping[str, WebAnswer | Exception],
        clock: SecondsClock | None = None,
    ) -> None:
        self.answers = dict(answers)
        self.clock = clock or SecondsClock()
        self.requests: list[SentRequest] = []
        self.sent_byte_count = 0
        # Errors for connections to single IP addresses.
        self.connection_errors: dict[str, Exception] = {}

        # The answers of the name service. Each lookup of a host takes the next
        # answer; the last one stays.
        self.ip_addresses_by_host: dict[str, list[list[str]]] = defaultdict(
            lambda: [[PUBLIC_IPV4_ADDRESS]]
        )
        self.resolved_hosts: list[str] = []
        # How far each lookup moves the clock.
        self.seconds_per_lookup = 0.0

    @property
    def requested_addresses(self) -> list[str]:
        """The addresses of all requests in their order."""
        return [request.address for request in self.requests]

    async def resolve_host(self, host: str) -> list[str]:
        """Answer a lookup of the crawler.

        Args:
            host: The host name.

        Returns:
            The IP addresses of the test.

        Raises:
            OSError: The test has no address for the host.
        """
        self.resolved_hosts.append(host)
        self.clock.seconds += self.seconds_per_lookup
        answers = self.ip_addresses_by_host[host]
        ip_addresses = answers.pop(0) if len(answers) > 1 else answers[0]
        if not ip_addresses:
            raise OSError("The name is not known.")
        return ip_addresses

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Give the recorded answer for a request.

        Args:
            request: The request of the crawler.

        Returns:
            The answer.

        Raises:
            Exception: The recorded error of this address or IP address.
        """
        connected_host = request.url.host
        address = (
            f"https://{request.headers['Host']}{request.url.raw_path.decode('ascii')}"
        )
        self.requests.append(
            SentRequest(
                address=address,
                connected_host=connected_host,
                certificate_name=request.extensions.get("sni_hostname"),
                headers=request.headers,
                seconds=self.clock.seconds,
            )
        )
        if connected_host in self.connection_errors:
            raise self.connection_errors[connected_host]

        answer = self.answers.get(address, WebAnswer(status_code=404))
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(
            answer.status_code,
            headers=dict(answer.headers),
            stream=_AnswerStream(answer, self),
        )

    def build_crawler(
        self, timeout_seconds: float = SIMULATED_TIMEOUT_SECONDS
    ) -> HttpWebCrawler:
        """Build the real crawler on top of this web.

        Args:
            timeout_seconds: The time limit of one request.

        Returns:
            The crawler.
        """
        return HttpWebCrawler(
            SIMULATED_USER_AGENT,
            timeout_seconds,
            http_transport=self,
            host_resolver=self.resolve_host,
            read_clock=self.clock.read,
            sleep=self.clock.sleep,
        )
