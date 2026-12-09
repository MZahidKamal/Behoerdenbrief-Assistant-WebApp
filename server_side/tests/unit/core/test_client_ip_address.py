"""Unit tests for finding the client IP address and its identifier."""

import hashlib
import hmac
import ipaddress
import logging

import allure
import pytest
from starlette.types import Scope

from app.core.client_ip_address import (
    UNKNOWN_CLIENT_IDENTIFIER,
    build_client_ip_identifier,
    find_client_ip_address,
    identify_client,
)

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3, MEMORY D-181).
CLIENT_IP_STORY = "SECURITY §11"

CLIENT_LOGGER_NAME = "app.core.client_ip_address"

# Invented keys and addresses. The addresses are from the ranges that RFC 5737
# and RFC 3849 keep for examples.
HASH_KEY = bytes(range(32))
OTHER_HASH_KEY = bytes(range(1, 33))
CONNECTION_ADDRESS = "192.0.2.10"
CLIENT_ADDRESS = "203.0.113.50"
FORGED_ADDRESS = "198.51.100.1"


def _build_scope(
    connection_address: str | None = CONNECTION_ADDRESS,
    forwarded_for_values: list[str] | None = None,
) -> Scope:
    # The parts of an ASGI scope that the code reads. Another header is added,
    # so a test also proves that only `X-Forwarded-For` is used.
    headers = [(b"host", b"api.example.test")]
    for value in forwarded_for_values or []:
        headers.append((b"x-forwarded-for", value.encode("latin1")))
    client = None if connection_address is None else (connection_address, 50000)
    return {"type": "http", "client": client, "headers": headers}


# --- find_client_ip_address ---------------------------------------------------


def test_find_client_ip_address_returns_connection_address_when_no_proxy() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    scope = _build_scope()

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=0)

    # Assert
    assert result == ipaddress.ip_address(CONNECTION_ADDRESS)


def test_find_client_ip_address_ignores_header_when_no_proxy_is_trusted() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: anyone can send this header, so it must not be believed.
    scope = _build_scope(forwarded_for_values=[FORGED_ADDRESS])

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=0)

    # Assert
    assert result == ipaddress.ip_address(CONNECTION_ADDRESS)


def test_find_client_ip_address_returns_none_when_connection_has_no_address() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: for example a connection over a Unix socket.
    scope = _build_scope(connection_address=None)

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=0)

    # Assert
    assert result is None


def test_find_client_ip_address_returns_last_entry_when_one_proxy_is_trusted() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: our proxy added the last entry.
    scope = _build_scope(forwarded_for_values=[CLIENT_ADDRESS])

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=1)

    # Assert
    assert result == ipaddress.ip_address(CLIENT_ADDRESS)


def test_find_client_ip_address_returns_second_last_entry_when_two_proxies() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: the first proxy added the client, the second added the first
    # proxy. The entry on the far left was written by the client.
    scope = _build_scope(
        forwarded_for_values=[
            f"{FORGED_ADDRESS}, {CLIENT_ADDRESS}, {CONNECTION_ADDRESS}"
        ]
    )

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=2)

    # Assert
    assert result == ipaddress.ip_address(CLIENT_ADDRESS)


def test_find_client_ip_address_ignores_forged_entries_when_client_writes_header() -> (
    None
):
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: the client wrote the first entry, our proxy added the second.
    scope = _build_scope(forwarded_for_values=[f"{FORGED_ADDRESS}, {CLIENT_ADDRESS}"])

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=1)

    # Assert: the forged entry on the left is never used.
    assert result == ipaddress.ip_address(CLIENT_ADDRESS)


def test_find_client_ip_address_joins_headers_when_header_is_sent_twice() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: HTTP allows the same header twice; the values are joined in
    # the order they were sent.
    scope = _build_scope(
        forwarded_for_values=[
            f"{FORGED_ADDRESS}, {CLIENT_ADDRESS}",
            CONNECTION_ADDRESS,
        ]
    )

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=2)

    # Assert
    assert result == ipaddress.ip_address(CLIENT_ADDRESS)


def test_find_client_ip_address_returns_ipv6_address_when_entry_is_ipv6() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    scope = _build_scope(forwarded_for_values=["2001:db8::1"])

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=1)

    # Assert
    assert result == ipaddress.ip_address("2001:db8::1")


def test_find_client_ip_address_returns_none_when_header_is_missing() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: a proxy is trusted, but the request has no header. The
    # connection address is the proxy, so it must not be used.
    scope = _build_scope()

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=1)

    # Assert
    assert result is None


def test_find_client_ip_address_returns_none_when_header_has_too_few_entries() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: two proxies are trusted, but the header has one entry.
    scope = _build_scope(forwarded_for_values=[CLIENT_ADDRESS])

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=2)

    # Assert
    assert result is None


@pytest.mark.parametrize("entry", ["not-an-ip", "", "999.1.1.1"])
def test_find_client_ip_address_returns_none_when_entry_is_not_an_ip_address(
    entry: str,
) -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    scope = _build_scope(forwarded_for_values=[entry])

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=1)

    # Assert
    assert result is None


@pytest.mark.parametrize("entry", ["203.0.113.9:5678", "[2001:db8::1]:443"])
def test_find_client_ip_address_returns_none_when_entry_has_port(entry: str) -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: this test documents today's rule: an entry with a port or with
    # brackets is not an IP address, so the client counts as unknown. Whether
    # Render sends such entries is checked in MEMORY K-54.
    scope = _build_scope(forwarded_for_values=[entry])

    # Act
    result = find_client_ip_address(scope, trusted_proxy_count=1)

    # Assert
    assert result is None


# --- build_client_ip_identifier -----------------------------------------------


def test_build_client_ip_identifier_returns_hmac_hex_when_address_is_given() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    address = ipaddress.ip_address(CLIENT_ADDRESS)
    expected_identifier = hmac.new(
        HASH_KEY, CLIENT_ADDRESS.encode("ascii"), hashlib.sha256
    ).hexdigest()

    # Act
    identifier = build_client_ip_identifier(address, HASH_KEY)

    # Assert
    assert identifier == expected_identifier


def test_build_client_ip_identifier_hides_address_when_identifier_is_built() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    address = ipaddress.ip_address(CLIENT_ADDRESS)

    # Act
    identifier = build_client_ip_identifier(address, HASH_KEY)

    # Assert: Redis must never hold the address.
    assert CLIENT_ADDRESS not in identifier
    assert len(identifier) == 64


def test_build_client_ip_identifier_returns_other_identifier_when_address_differs() -> (
    None
):
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    first_address = ipaddress.ip_address(CLIENT_ADDRESS)
    second_address = ipaddress.ip_address(FORGED_ADDRESS)

    # Act
    first_identifier = build_client_ip_identifier(first_address, HASH_KEY)
    second_identifier = build_client_ip_identifier(second_address, HASH_KEY)
    repeated_identifier = build_client_ip_identifier(first_address, HASH_KEY)

    # Assert: the same client always gets the same identifier.
    assert first_identifier != second_identifier
    assert first_identifier == repeated_identifier


def test_build_client_ip_identifier_returns_other_identifier_when_key_differs() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    address = ipaddress.ip_address(CLIENT_ADDRESS)

    # Act
    identifier = build_client_ip_identifier(address, HASH_KEY)
    other_identifier = build_client_ip_identifier(address, OTHER_HASH_KEY)

    # Assert: without the key, nobody can make or check an identifier.
    assert identifier != other_identifier


def test_build_client_ip_identifier_counts_one_network_when_ipv6_prefix_is_same() -> (
    None
):
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: two addresses of the same /64 network and one of another.
    first_address = ipaddress.ip_address("2001:db8:1:2::1")
    same_network_address = ipaddress.ip_address("2001:db8:1:2:ffff:ffff:ffff:ffff")
    other_network_address = ipaddress.ip_address("2001:db8:1:3::1")

    # Act
    first_identifier = build_client_ip_identifier(first_address, HASH_KEY)
    same_network_identifier = build_client_ip_identifier(same_network_address, HASH_KEY)
    other_network_identifier = build_client_ip_identifier(
        other_network_address, HASH_KEY
    )

    # Assert
    assert first_identifier == same_network_identifier
    assert first_identifier != other_network_identifier


def test_build_client_ip_identifier_counts_ipv4_when_address_is_ipv4_mapped() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: an IPv4 client that reaches us through IPv6.
    mapped_address = ipaddress.ip_address(f"::ffff:{CLIENT_ADDRESS}")
    plain_address = ipaddress.ip_address(CLIENT_ADDRESS)

    # Act
    mapped_identifier = build_client_ip_identifier(mapped_address, HASH_KEY)
    plain_identifier = build_client_ip_identifier(plain_address, HASH_KEY)

    # Assert
    assert mapped_identifier == plain_identifier


def test_build_client_ip_identifier_returns_unknown_when_address_is_missing() -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange and act
    identifier = build_client_ip_identifier(None, HASH_KEY)

    # Assert
    assert identifier == UNKNOWN_CLIENT_IDENTIFIER
    assert identifier == "unknown"


# --- identify_client ----------------------------------------------------------


def test_identify_client_returns_identifier_when_address_is_found(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange
    scope = _build_scope()
    expected_identifier = build_client_ip_identifier(
        ipaddress.ip_address(CONNECTION_ADDRESS), HASH_KEY
    )

    # Act
    with caplog.at_level(logging.WARNING, logger=CLIENT_LOGGER_NAME):
        identifier = identify_client(scope, trusted_proxy_count=0, hash_key=HASH_KEY)

    # Assert: no warning when the address is found.
    assert identifier == expected_identifier
    assert caplog.records == []


def test_identify_client_logs_warning_without_address_when_address_is_missing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(CLIENT_IP_STORY)

    # Arrange: two proxies are trusted, but the header has one entry. The
    # header holds a real-looking address, which must not reach the log.
    scope = _build_scope(forwarded_for_values=[CLIENT_ADDRESS])

    # Act
    with caplog.at_level(logging.WARNING, logger=CLIENT_LOGGER_NAME):
        identifier = identify_client(scope, trusted_proxy_count=2, hash_key=HASH_KEY)

    # Assert: one WARNING line, and no address in it (RULES §8).
    assert identifier == UNKNOWN_CLIENT_IDENTIFIER
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING
    assert CLIENT_ADDRESS not in caplog.text
    assert CONNECTION_ADDRESS not in caplog.text
