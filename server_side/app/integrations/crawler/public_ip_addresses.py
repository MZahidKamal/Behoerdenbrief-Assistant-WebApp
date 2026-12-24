"""Find the IP addresses of a host and check that all of them are public.

A normal host name can lead to an address of our own network, for example to
Redis. So the crawler checks every address before it connects (SECURITY §12).
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from typing import Final

from app.integrations.crawler.base import CrawlFailureReason, create_crawl_error

# Finds the IP addresses of a host name. A test passes its own function.
type HostResolver = Callable[[str], Awaitable[list[str]]]

# These IPv6 addresses hold an IPv4 address inside, or belong to no public
# network. Python calls some of them public, for example the mapped form of a
# public IPv4 address. A gateway could turn them into an address of our network.
_REFUSED_IPV6_NETWORKS: Final = tuple(
    ipaddress.IPv6Network(network)
    for network in (
        "::/96",  # old form with an IPv4 address at the end
        "::ffff:0:0/96",  # mapped IPv4 address
        "64:ff9b::/96",  # NAT64
        "64:ff9b:1::/48",  # NAT64 for a local network
        "2001::/32",  # Teredo
        "2002::/16",  # 6to4
        "fec0::/10",  # old local addresses
    )
)

_HTTPS_PORT: Final = 443


async def resolve_host(host: str) -> list[str]:
    """Ask the name service of the system for all IP addresses of a host.

    Args:
        host: The host name in its ASCII form.

    Returns:
        The IP addresses in the order of the system.

    Raises:
        OSError: The name cannot be resolved.
    """
    # The event loop runs the blocking call in a thread.
    found_addresses = await asyncio.get_running_loop().getaddrinfo(
        host, _HTTPS_PORT, type=socket.SOCK_STREAM
    )
    return [str(socket_address[0]) for *_, socket_address in found_addresses]


def is_public_ip_address(ip_address: str) -> bool:
    """Tell whether an IP address belongs to the public internet.

    Args:
        ip_address: The address as text.

    Returns:
        `False` also for a text that is no IP address.
    """
    try:
        parsed_address = ipaddress.ip_address(ip_address)
    except ValueError:
        return False

    if parsed_address.is_multicast or not parsed_address.is_global:
        return False
    if isinstance(parsed_address, ipaddress.IPv4Address):
        return True

    # An address with a zone (`%eth0`) is valid only inside a local network.
    return parsed_address.scope_id is None and not any(
        parsed_address in network for network in _REFUSED_IPV6_NETWORKS
    )


async def find_public_ip_addresses(host: str, host_resolver: HostResolver) -> list[str]:
    """Find the IP addresses of a host and refuse a host that is not public.

    One address that is not public refuses the whole host. Otherwise a name
    with one good and one bad address could still lead into our network.

    Args:
        host: The host name in its ASCII form.
        host_resolver: Finds the addresses.

    Returns:
        The addresses without repetition, IPv4 before IPv6.

    Raises:
        CrawlFailedError: An address is not public.
        TemporaryCrawlFailedError: The name cannot be resolved now.
    """
    # `UnicodeError`: Python cannot turn every text into a name for the lookup.
    # The new error comes after the `except` block, so the first one, which can
    # hold the host, is not attached to it.
    try:
        ip_addresses = await host_resolver(host)
    except OSError, UnicodeError:
        ip_addresses = []
    if not ip_addresses:
        raise create_crawl_error(CrawlFailureReason.HOST_NOT_RESOLVED)

    if not all(is_public_ip_address(ip_address) for ip_address in ip_addresses):
        raise create_crawl_error(CrawlFailureReason.ADDRESS_REFUSED)

    # `dict.fromkeys` removes repeated addresses and keeps the order. An IPv6
    # address always has a colon, and `False` comes before `True`.
    return sorted(dict.fromkeys(ip_addresses), key=lambda address: ":" in address)
