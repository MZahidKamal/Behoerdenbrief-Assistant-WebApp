"""Tests of the crawler with real connections to a server on this computer.

The other tests use a fake transport, so they cannot see the certificate check
or a proxy. Here the whole HTTP code is real. Only the last step is changed: a
connection to a public IP address ends at the local server.
"""

from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from pathlib import Path

import allure
import anyio
import anyio.abc
import pytest

from app.core.config import Settings
from app.core.logging import configure_logging
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawlFailedError,
    CrawlFailureReason,
    TemporaryCrawlFailedError,
)
from app.integrations.crawler.web_crawler import HttpWebCrawler
from tests.support.local_tls_server import (
    LocalTlsServer,
    create_test_certificates,
    run_local_tls_server,
)
from tests.support.logging_state import keep_logging_state
from tests.support.simulated_web import PUBLIC_IPV4_ADDRESS, SecondsClock

pytestmark = [allure.feature("knowledge")]

SAFETY_STORY = "SECURITY §12"

HOST = "www.example.test"
PAGE = f"https://{HOST}/page"


@dataclass
class _LocalNetwork:
    server: LocalTlsServer
    # The host and port of every connection that the crawler asked for.
    connections: list[tuple[str, int]] = field(default_factory=list)


@pytest.fixture
async def local_network(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, request: pytest.FixtureRequest
) -> AsyncIterator[_LocalNetwork]:
    """Run the local server and lead every connection to it.

    The parameter of the test is the name in the certificate of the server.
    Without a parameter it is the right name.

    Args:
        monkeypatch: Changes the connection and the trusted certificates.
        tmp_path: The folder for the certificates.
        request: Holds the parameter.

    Yields:
        The server and the list of connections.
    """
    certificates = create_test_certificates(tmp_path, getattr(request, "param", HOST))
    connect_really = anyio.connect_tcp
    async with run_local_tls_server(certificates) as server:
        network = _LocalNetwork(server)

        async def connect_to_local_server(
            remote_host: str, remote_port: int, **_: object
        ) -> anyio.abc.SocketStream:
            network.connections.append((remote_host, remote_port))
            return await connect_really("127.0.0.1", server.port)

        monkeypatch.setattr(anyio, "connect_tcp", connect_to_local_server)
        # httpx trusts the list of `certifi`. Here it is only our authority.
        monkeypatch.setattr("certifi.where", lambda: str(certificates.authority_path))
        yield network


async def _resolve_host(_: str) -> list[str]:
    return [PUBLIC_IPV4_ADDRESS]


async def _crawl_page() -> CrawledDocument | CrawlFailedError:
    # A failure is returned, so a test can first check the connections.
    clock = SecondsClock()
    crawler = HttpWebCrawler(
        "Behoerdenbrief-Assistant/1.0",
        20,
        host_resolver=_resolve_host,
        read_clock=clock.read,
        sleep=clock.sleep,
    )
    async with aclosing(crawler.crawl_page(PAGE)) as documents:
        try:
            page = await anext(documents)
        except CrawlFailedError as error:
            return error
    assert isinstance(page, CrawledDocument)
    return page


async def test_crawl_page_returns_page_when_certificate_has_right_name(
    local_network: _LocalNetwork,
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Act
    result = await _crawl_page()

    # Assert: the connection goes to the IP address, the request to the name.
    assert isinstance(result, CrawledDocument)
    assert result.content == b"<html>real</html>"
    assert local_network.connections == [(PUBLIC_IPV4_ADDRESS, 443)] * 2
    robots_request, page_request = local_network.server.requests
    assert robots_request.startswith(f"GET /robots.txt HTTP/1.1\r\nHost: {HOST}\r\n")
    assert page_request.startswith(f"GET /page HTTP/1.1\r\nHost: {HOST}\r\n")


@pytest.mark.parametrize(
    "local_network",
    ["other.example.test", "example.test", "www.example.test.other.test"],
    indirect=True,
)
async def test_crawl_page_fails_when_certificate_has_wrong_name(
    local_network: _LocalNetwork,
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Act
    result = await _crawl_page()

    # Assert: no request was sent.
    assert isinstance(result, CrawlFailedError)
    assert result.reason == CrawlFailureReason.BROKEN_CERTIFICATE
    assert not isinstance(result, TemporaryCrawlFailedError)
    assert local_network.server.requests == []


async def test_crawl_page_fails_when_certificate_has_unknown_authority(
    local_network: _LocalNetwork, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange: trust another authority than the one of the server.
    other_folder = tmp_path / "other"
    other_folder.mkdir()
    other_certificates = create_test_certificates(other_folder, HOST)
    monkeypatch.setattr("certifi.where", lambda: str(other_certificates.authority_path))

    # Act
    result = await _crawl_page()

    # Assert
    assert isinstance(result, CrawlFailedError)
    assert result.reason == CrawlFailureReason.BROKEN_CERTIFICATE
    assert local_network.server.requests == []


@pytest.mark.parametrize("variable_name", ["HTTPS_PROXY", "ALL_PROXY"])
async def test_crawl_page_uses_no_proxy_when_environment_names_one(
    local_network: _LocalNetwork, monkeypatch: pytest.MonkeyPatch, variable_name: str
) -> None:
    allure.dynamic.story(SAFETY_STORY)

    # Arrange
    monkeypatch.setenv(variable_name, "http://proxy.example.test:3128")

    # Act
    result = await _crawl_page()

    # Assert
    assert set(local_network.connections) == {(PUBLIC_IPV4_ADDRESS, 443)}
    assert isinstance(result, CrawledDocument)


async def test_crawl_page_writes_no_address_when_log_level_is_debug(
    local_network: _LocalNetwork, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Arrange
    with keep_logging_state():
        configure_logging(Settings(app_env="production", log_level="DEBUG"))

        # Act
        await _crawl_page()

    # Assert: the requests were real, but no line shows them.
    output = capsys.readouterr().out
    assert len(local_network.server.requests) == 2
    assert "httpcore" not in output
    assert PUBLIC_IPV4_ADDRESS not in output
    assert "/page" not in output
