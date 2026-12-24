"""Unit tests for the IP address check of the crawler."""

import ipaddress

import allure
import pytest

from app.integrations.crawler.base import (
    CrawlFailedError,
    CrawlFailureReason,
    TemporaryCrawlFailedError,
)
from app.integrations.crawler.public_ip_addresses import (
    find_public_ip_addresses,
    is_public_ip_address,
    resolve_host,
)

pytestmark = [allure.feature("knowledge")]

ADDRESS_CHECK_STORY = "SECURITY §12"

HOST = "www.example.test"


@pytest.mark.parametrize(
    "ip_address",
    ["93.184.215.14", "1.1.1.1", "2606:4700:4700::1111", "2a00:1450:4001:80b::2003"],
)
def test_is_public_ip_address_returns_true_when_address_is_public(
    ip_address: str,
) -> None:
    allure.dynamic.story(ADDRESS_CHECK_STORY)

    # Act and assert
    assert is_public_ip_address(ip_address)


@pytest.mark.parametrize(
    "ip_address",
    [
        # Our own computer and "no address".
        "127.0.0.1",
        "127.8.9.1",
        "0.0.0.0",  # noqa: S104  (an address to refuse, nothing listens on it)
        "::1",
        "::",
        # Private networks, also of a hosting provider, and link-local ones.
        "10.0.0.5",
        "172.16.0.1",
        "172.18.0.2",
        "192.168.1.1",
        "100.64.0.1",
        "169.254.169.254",
        "fc00::1",
        "fd12:3456:789a::1",
        "fe80::1",
        "fe80::1%eth0",
        "2606:4700:4700::1111%eth0",
        "fec0::1",
        # Reserved, for examples, for tests and for many receivers.
        "192.0.2.1",
        "198.18.0.1",
        "203.0.113.7",
        "240.0.0.1",
        "255.255.255.255",
        "224.0.0.1",
        "239.255.255.250",
        "ff02::1",
        "ff0e::1",
        "2001:db8::1",
        # IPv6 with an IPv4 address inside. Also a public one is refused.
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.5",
        "::ffff:93.184.215.14",
        "::127.0.0.1",
        "::93.184.215.14",
        "2002:7f00:1::",
        "2002:5db8:d70e::1",
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",
        "64:ff9b::7f00:1",
        "64:ff9b::5db8:d70e",
        "64:ff9b:1::a00:5",
        # No IP address.
        "",
        "localhost",
        "127.1",
        "010.0.0.1",
        "0x7f.0.0.1",
    ],
)
def test_is_public_ip_address_returns_false_when_address_is_not_public(
    ip_address: str,
) -> None:
    allure.dynamic.story(ADDRESS_CHECK_STORY)

    # Act and assert
    assert not is_public_ip_address(ip_address)


async def test_find_public_ip_addresses_sorts_ipv4_first_when_host_has_both() -> None:
    allure.dynamic.story(ADDRESS_CHECK_STORY)

    # Arrange
    async def resolve(host: str) -> list[str]:
        assert host == HOST
        return ["2606:4700:4700::1111", "1.1.1.1", "2606:4700:4700::1001", "1.1.1.1"]

    # Act
    ip_addresses = await find_public_ip_addresses(HOST, resolve)

    # Assert
    assert ip_addresses == ["1.1.1.1", "2606:4700:4700::1111", "2606:4700:4700::1001"]


@pytest.mark.parametrize(
    "resolved_addresses",
    [
        ["127.0.0.1"],
        ["1.1.1.1", "10.0.0.5"],
        ["10.0.0.5", "1.1.1.1"],
        ["1.1.1.1", "2606:4700:4700::1111", "::ffff:10.0.0.5"],
        # The bad address is behind the ones that would be tried.
        ["1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9", "192.168.0.1"],
    ],
)
async def test_find_public_ip_addresses_refuses_host_when_one_address_is_not_public(
    resolved_addresses: list[str],
) -> None:
    allure.dynamic.story(ADDRESS_CHECK_STORY)

    # Arrange
    async def resolve(_: str) -> list[str]:
        return resolved_addresses

    # Act
    with pytest.raises(CrawlFailedError) as raised:
        await find_public_ip_addresses(HOST, resolve)

    # Assert
    assert raised.value.reason == CrawlFailureReason.ADDRESS_REFUSED
    assert not isinstance(raised.value, TemporaryCrawlFailedError)


@pytest.mark.parametrize("error", [OSError("no answer"), UnicodeError("label"), None])
async def test_find_public_ip_addresses_raises_temporary_error_when_lookup_fails(
    error: Exception | None,
) -> None:
    allure.dynamic.story("RAG §4")

    # Arrange: an error, or an answer without an address.
    async def resolve(_: str) -> list[str]:
        if error is not None:
            raise error
        return []

    # Act
    with pytest.raises(TemporaryCrawlFailedError) as raised:
        await find_public_ip_addresses(HOST, resolve)

    # Assert: the first error can hold the host, so it is not attached.
    assert raised.value.reason == CrawlFailureReason.HOST_NOT_RESOLVED
    assert raised.value.__context__ is None


async def test_resolve_host_returns_ip_addresses_of_this_computer() -> None:
    allure.dynamic.story(ADDRESS_CHECK_STORY)

    # Act: this name needs no network.
    ip_addresses = await resolve_host("localhost")

    # Assert
    assert ip_addresses
    assert all(ipaddress.ip_address(address).is_loopback for address in ip_addresses)
