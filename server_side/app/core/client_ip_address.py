"""Find the IP address of a client and turn it into a counter identifier.

The per-IP rate limits count requests for each IP address (SECURITY §11). This
module does two steps, and `identify_client` runs both:

1. `find_client_ip_address` finds the address of the client. Behind a proxy,
   the direct connection is the proxy, so the address is read from the
   `X-Forwarded-For` header. Each proxy adds the address it received from to
   the right end of that header. So the client can write only the entries on
   the left, and the entries our own proxies added on the right can be
   trusted. We take the entry that the N-th proxy from the right added, where
   N is `TRUSTED_PROXY_COUNT` (MEMORY D-181).
2. `build_client_ip_identifier` turns the address into the identifier of the
   counter: an HMAC (a hash with a secret key). So Redis never holds an IP
   address, which is personal data, and nobody can turn an identifier back
   into an address without the key.
"""

import hashlib
import hmac
import ipaddress
import logging
from typing import Final

from starlette.types import Scope

logger = logging.getLogger(__name__)

type ClientIpAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

# 32 bytes is the output length of SHA-256, the usual minimum for an HMAC key
# (MEMORY D-124, D-181).
RATE_LIMIT_IP_HASH_KEY_LENGTH_IN_BYTES: Final = 32

# The identifier of every request whose address cannot be found. They all
# share one counter. This is safer than no limit at all (MEMORY D-181).
UNKNOWN_CLIENT_IDENTIFIER: Final = "unknown"

# A home or a phone usually gets a whole IPv6 network of 2^64 addresses, so
# all addresses with the same first 64 bits count as one client.
IPV6_COUNTED_PREFIX_LENGTH: Final = 64
IPV6_ADDRESS_LENGTH: Final = 128

# ASGI writes header names in lower case.
FORWARDED_FOR_HEADER_NAME: Final = b"x-forwarded-for"


def find_client_ip_address(
    scope: Scope, trusted_proxy_count: int
) -> ClientIpAddress | None:
    """Find the IP address of the client of a request.

    Args:
        scope: The ASGI scope of the request.
        trusted_proxy_count: How many proxies in front of the API add an entry
            to `X-Forwarded-For`. 0 means: use the direct connection and
            ignore the header.

    Returns:
        The address, or `None` when it cannot be found: no connection
        address, too few header entries, or an entry that is not an IP
        address (an entry with a port, like `1.2.3.4:5678`, is not one).
    """
    address_text: str | None
    if trusted_proxy_count == 0:
        # No proxy is trusted, so a header could come from anyone. Only the
        # address of the direct connection is safe.
        client = scope.get("client")
        address_text = client[0] if client else None
    else:
        address_text = _read_trusted_forwarded_for_entry(scope, trusted_proxy_count)

    if address_text is None:
        return None

    # A text that is not an IP address (a forged or broken entry) is refused,
    # so it can never become part of a key.
    try:
        return ipaddress.ip_address(address_text)
    except ValueError:
        return None


def build_client_ip_identifier(
    client_ip_address: ClientIpAddress | None, hash_key: bytes
) -> str:
    """Turn a client IP address into the identifier of a rate limit counter.

    Args:
        client_ip_address: The address from `find_client_ip_address`, or
            `None` when it was not found.
        hash_key: The secret key for the HMAC (`RATE_LIMIT_IP_HASH_KEY`).

    Returns:
        64 hexadecimal characters, or `unknown` when there is no address.
        The same client always gets the same identifier.
    """
    if client_ip_address is None:
        return UNKNOWN_CLIENT_IDENTIFIER

    # Hash only the part of the address that counts as one client. The key
    # is secret, so only we can make or check an identifier.
    counted_address = _find_counted_address(client_ip_address)
    return hmac.new(
        hash_key, str(counted_address).encode("ascii"), hashlib.sha256
    ).hexdigest()


def identify_client(scope: Scope, trusted_proxy_count: int, hash_key: bytes) -> str:
    """Find the client of a request and give it the identifier of its counters.

    Args:
        scope: The ASGI scope of the request.
        trusted_proxy_count: How many proxies in front of the API add an entry
            to `X-Forwarded-For`. 0 means: use the direct connection.
        hash_key: The secret key for the HMAC (`RATE_LIMIT_IP_HASH_KEY`).

    Returns:
        The identifier from `build_client_ip_identifier`: 64 hexadecimal
        characters, or `unknown` when the address was not found.
    """
    client_ip_address = find_client_ip_address(scope, trusted_proxy_count)

    # One WARNING line, never with an address (RULES §8). A wrong
    # `TRUSTED_PROXY_COUNT` shows up here (MEMORY K-54).
    if client_ip_address is None:
        logger.warning("The client IP address was not found.")

    return build_client_ip_identifier(client_ip_address, hash_key)


def _read_trusted_forwarded_for_entry(
    scope: Scope, trusted_proxy_count: int
) -> str | None:
    # A request can have the header more than once. HTTP says to join the
    # values with a comma, in the order they were sent.
    header_values = [
        value for name, value in scope["headers"] if name == FORWARDED_FOR_HEADER_NAME
    ]
    if not header_values:
        return None
    entries = [
        entry.strip() for entry in b", ".join(header_values).decode("latin1").split(",")
    ]

    # Every proxy adds one entry on the right. With fewer entries than
    # trusted proxies, the header does not come from our proxies.
    if len(entries) < trusted_proxy_count:
        return None

    # The entry added by the outermost trusted proxy is the client. Entries
    # further left were written by the client and are never used.
    return entries[-trusted_proxy_count]


def _find_counted_address(client_ip_address: ClientIpAddress) -> ClientIpAddress:
    if isinstance(client_ip_address, ipaddress.IPv4Address):
        return client_ip_address

    # An IPv4 client that reaches us through IPv6 must count like the same
    # client on IPv4.
    if client_ip_address.ipv4_mapped is not None:
        return client_ip_address.ipv4_mapped

    # Set the last 64 bits to zero: every address of the same network gets the
    # same identifier. Shifting the number avoids text forms like `fe80::1%eth0`.
    host_bit_count = IPV6_ADDRESS_LENGTH - IPV6_COUNTED_PREFIX_LENGTH
    network_number = (int(client_ip_address) >> host_bit_count) << host_bit_count
    return ipaddress.IPv6Address(network_number)
