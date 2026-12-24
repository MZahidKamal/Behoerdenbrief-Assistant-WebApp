"""Unit tests for the form of a web address in `app/core/public_web_address.py`."""

import re

import allure
import pytest

from app.core.public_web_address import (
    PublicWebAddressFormatError,
    PublicWebAddressTooLongError,
    normalize_public_web_address,
)

pytestmark = [allure.feature("server")]

ADDRESS_STORY = "API_DESIGN §5.3"

# The CHECK constraint of `knowledge_sources.source_url` (DATA_MODEL §3.3).
DATABASE_FORMAT = re.compile(r"https://[!-~]+")

ACCEPTED_ADDRESSES = {
    "nothing to change": (
        "https://www.tk.de/techniker/krankengeld-2002568",
        "https://www.tk.de/techniker/krankengeld-2002568",
    ),
    "empty path": ("https://www.tk.de", "https://www.tk.de/"),
    "empty path before a query": ("https://www.tk.de?a=1", "https://www.tk.de/?a=1"),
    "capital letters in scheme and host": (
        "HTTPS://WWW.TK.De/Pfad",
        "https://www.tk.de/Pfad",
    ),
    "fragment": ("https://www.tk.de/seite#absatz-2", "https://www.tk.de/seite"),
    "empty fragment": ("https://www.tk.de/seite#", "https://www.tk.de/seite"),
    "umlaut in the host": ("https://Bücher.de/", "https://xn--bcher-kva.de/"),
    "umlaut of two characters in the host": (
        "https://bu\u0308cher.de/",
        "https://xn--bcher-kva.de/",
    ),
    "host in IDNA form already": (
        "https://XN--bcher-kva.de/",
        "https://xn--bcher-kva.de/",
    ),
    "sharp s in the host": ("https://straße.de/", "https://xn--strae-oqa.de/"),
    "ideographic full stop in the host": (
        "https://www\u3002tk\u3002de/",
        "https://www.tk.de/",
    ),
    "umlaut in the path": (
        "https://amt.de/Übersicht",
        "https://amt.de/%C3%9Cbersicht",
    ),
    "umlaut of two characters in the path": (
        "https://amt.de/U\u0308bersicht",
        "https://amt.de/%C3%9Cbersicht",
    ),
    "sharp s in the path": ("https://amt.de/straße", "https://amt.de/stra%C3%9Fe"),
    "Bengali path": (
        "https://amt.de/বাংলা",
        "https://amt.de/%E0%A6%AC%E0%A6%BE%E0%A6%82%E0%A6%B2%E0%A6%BE",
    ),
    "small percent codes": (
        "https://amt.de/stra%c3%9fe?q=%c3%bc",
        "https://amt.de/stra%C3%9Fe?q=%C3%BC",
    ),
    "capital percent codes": (
        "https://amt.de/stra%C3%9Fe",
        "https://amt.de/stra%C3%9Fe",
    ),
    "umlaut in the query": ("https://amt.de/?q=für", "https://amt.de/?q=f%C3%BCr"),
    "space in the path": ("https://amt.de/a b", "https://amt.de/a%20b"),
    "percent sign without a code": (
        "https://amt.de/100%?a=5%zz",
        "https://amt.de/100%25?a=5%25zz",
    ),
    "percent sign before a code": ("https://amt.de/%%41", "https://amt.de/%25%41"),
    "port 443": ("https://amt.de:443/seite", "https://amt.de/seite"),
    "port 443 and a scheme in capital letters": (
        "HTTPS://amt.de:443/seite",
        "https://amt.de/seite",
    ),
    "empty port": ("https://amt.de:/seite", "https://amt.de/seite"),
    "dots in the path": ("https://amt.de/a/../b/./c", "https://amt.de/b/c"),
    "at sign in the path": ("https://amt.de/@name", "https://amt.de/@name"),
    "digits in the host": ("https://115.de/", "https://115.de/"),
}

REFUSED_ADDRESSES = {
    "http": "http://amt.de/",
    "ftp": "ftp://amt.de/",
    "javascript": "javascript:alert(1)",
    "no scheme": "amt.de/seite",
    "no scheme, two slashes": "//amt.de/seite",
    "no host": "https:///seite",
    "one slash": "https:/amt.de/seite",
    "empty text": "",
    "user name": "https://user@amt.de/",
    "user name and password": "https://user:secret@amt.de/",
    "user name that looks like a host": "https://www.tk.de@evil.example/",
    "backslash before the at sign": "https://www.tk.de\\@evil.example/",
    "backslash in the host": "https://www.tk.de\\evil.example/",
    "other port": "https://amt.de:8443/",
    "port 80": "https://amt.de:80/",
    "port with letters": "https://amt.de:https/",
    "IPv4 address": "https://127.0.0.1/",
    "public IPv4 address": "https://8.8.8.8/",
    "IPv4 address with ideographic full stops": "https://127\u30020\u30020\u30021/",
    "IPv4 address with wide digits": "https://１２７.0.0.1/",
    "short IPv4 address": "https://127.1/",
    "hexadecimal IPv4 address": "https://0x7f.0.0.0x1/",
    "octal IPv4 address": "https://0177.0.0.01/",
    "IPv4 address that is too large": "https://256.0.0.1/",
    "plain number": "https://2130706433/",
    "plain hexadecimal number": "https://0x7f000001/",
    "IPv6 address": "https://[::1]/",
    "IPv4 address inside IPv6": "https://[::ffff:127.0.0.1]/",
    "host without a dot": "https://redis/",
    "localhost": "https://localhost/",
    "host below localhost": "https://amt.localhost/",
    "host ends with a dot": "https://amt.de./",
    "localhost ends with a dot": "https://localhost./",
    "local": "https://drucker.local/",
    "local in capital letters": "https://drucker.LOCAL/",
    "internal": "https://host.docker.internal/",
    "empty label": "https://amt..de/",
    "percent code in the host": "https://%6cocalhost.de/",
    "space in the host": "https://amt .de/",
    "label starts with a hyphen": "https://-amt.de/",
    "label is too long": f"https://{'a' * 64}.de/",
    "host is too long": f"https://{'a.' * 130}de/",
    "broken IDNA host": "https://xn--a.de/",
    "sign that IDNA forbids": "https://a☃b.de/",
    "line break in the path": "https://amt.de/a\nb",
    "tab in the host": "https://amt\t.de/",
    "NUL character": "https://amt.de/a\x00b",
    "control character outside ASCII": "https://amt.de/a\x85b",
}


@pytest.mark.parametrize(
    ("address", "expected_address"),
    ACCEPTED_ADDRESSES.values(),
    ids=ACCEPTED_ADDRESSES.keys(),
)
def test_normalize_address_returns_one_form_for_each_address(
    address: str, expected_address: str
) -> None:
    allure.dynamic.story(ADDRESS_STORY)

    # Act
    normalized_address = normalize_public_web_address(address)

    # Assert: the database accepts it, and a second run changes nothing.
    assert normalized_address == expected_address
    assert DATABASE_FORMAT.fullmatch(normalized_address)
    assert normalize_public_web_address(normalized_address) == normalized_address


@pytest.mark.parametrize(
    "address", REFUSED_ADDRESSES.values(), ids=REFUSED_ADDRESSES.keys()
)
def test_normalize_address_refuses_address_that_we_never_open(address: str) -> None:
    allure.dynamic.story(ADDRESS_STORY)

    # Act and assert
    with pytest.raises(PublicWebAddressFormatError):
        normalize_public_web_address(address)


def test_normalize_address_refuses_half_of_a_surrogate_pair() -> None:
    allure.dynamic.story(ADDRESS_STORY)

    # Arrange: not a parameter, because Allure writes every parameter into its
    # report, and this character cannot be saved as UTF-8.
    address = "https://amt.de/a\ud800b"

    # Act and assert
    with pytest.raises(PublicWebAddressFormatError):
        normalize_public_web_address(address)


def test_normalize_address_counts_2000_characters_at_the_end() -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange: `ü` is one character before the change and six after it. The
    # fragment is long, but it is removed before the count.
    path = "ü" * 300
    encoded_length = len("https://amt.de/") + 6 * 300
    longest_address = f"https://amt.de/{path}{'a' * (2000 - encoded_length)}"

    # Act
    normalized_address = normalize_public_web_address(longest_address + "#" + "b" * 500)

    # Assert
    assert len(normalized_address) == 2000
    with pytest.raises(PublicWebAddressTooLongError):
        normalize_public_web_address(longest_address + "a")


def test_normalize_address_says_too_long_for_a_huge_address() -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Act and assert: `httpx` itself refuses more than 65,536 characters.
    with pytest.raises(PublicWebAddressTooLongError):
        normalize_public_web_address("https://amt.de/" + "a" * 70_000)


def test_normalize_address_never_repeats_the_address_in_the_error() -> None:
    allure.dynamic.story("SECURITY §15")

    # Act
    with pytest.raises(PublicWebAddressFormatError) as error_info:
        normalize_public_web_address("https://user:secret@amt.de/")

    # Assert: the text of the error reaches the answer and maybe a log.
    assert "secret" not in str(error_info.value)
