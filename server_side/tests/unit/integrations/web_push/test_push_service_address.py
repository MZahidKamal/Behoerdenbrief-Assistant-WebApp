"""Unit tests: which push addresses our server may open (SECURITY §12).

Every address is invented. Nothing is opened.
"""

import random
from urllib.parse import urlsplit

import allure
import httpx
import pytest

from app.integrations.web_push.push_service_address import (
    PushServiceAddressError,
    get_push_service_origin,
)

pytestmark = [allure.feature("notifications"), allure.story("MEMORY D-377")]

GOOGLE = "https://fcm.googleapis.com"
MOZILLA = "https://updates.push.services.mozilla.com"


@pytest.mark.parametrize(
    ("address", "expected_origin"),
    [
        (f"{GOOGLE}/fcm/send/invented:APA91b-x_Y", GOOGLE),
        (f"{GOOGLE}/wp/invented~token.1", GOOGLE),
        (f"{MOZILLA}/wpush/v2/gAAAAinvented==", MOZILLA),
        ("https://web.push.apple.com/QInvented-1", "https://web.push.apple.com"),
        ("https://a.b.push.apple.com/x", "https://a.b.push.apple.com"),
        (
            "https://wns2-par02p.notify.windows.com/w/?token=BQ%2bInvented%3d%3d",
            "https://wns2-par02p.notify.windows.com",
        ),
        # The longest allowed address.
        (f"{GOOGLE}/".ljust(2_000, "a"), GOOGLE),
        # The longest allowed part of a host name.
        (f"https://{'a' * 63}.push.apple.com/x", f"https://{'a' * 63}.push.apple.com"),
    ],
)
def test_address_of_a_known_push_service_is_allowed(
    address: str, expected_origin: str
) -> None:
    assert get_push_service_origin(address) == expected_origin


@pytest.mark.parametrize(
    "address",
    [
        # Another scheme.
        "http://fcm.googleapis.com/x",
        "ftp://fcm.googleapis.com/x",
        "//fcm.googleapis.com/x",
        "fcm.googleapis.com/x",
        "https:fcm.googleapis.com/x",
        "https:/fcm.googleapis.com/x",
        "https:///fcm.googleapis.com/x",
        # A host that only looks like a push service.
        "https://fcm.googleapis.com.example.org/x",
        "https://example.org/fcm.googleapis.com/x",
        "https://example.org?https://fcm.googleapis.com/x",
        "https://evilfcm.googleapis.com/x",
        "https://evil.fcm.googleapis.com/x",
        "https://googleapis.com/x",
        "https://storage.googleapis.com/x",
        "https://fcm-googleapis.com/x",
        "https://evil.updates.push.services.mozilla.com/x",
        "https://evilpush.apple.com/x",
        "https://push.apple.com/x",
        "https://www.apple.com/x",
        "https://web.push.apple.com.example.org/x",
        "https://evilnotify.windows.com/x",
        "https://notify.windows.com/x",
        "https://a.notify.windows.com.example.org/x",
        "https://wns.windows.com/x",
        "https://localhost/x",
        "https://redis/x",
        # Another spelling: capital letters, a dot at the end, empty parts.
        "HTTPS://fcm.googleapis.com/x",
        "https://FCM.googleapis.com/x",
        "https://web.push.apple.COM/x",
        "https://fcm.googleapis.com./x",
        "https://fcm..googleapis.com/x",
        "https://.push.apple.com/x",
        "https://-.push.apple.com/x",
        "https://a-.push.apple.com/x",
        f"https://{'a' * 64}.push.apple.com/x",
        # User names and ports, also the normal port written out.
        "https://user@fcm.googleapis.com/x",
        "https://user:word@fcm.googleapis.com/x",
        "https://fcm.googleapis.com@example.org/x",
        "https://fcm.googleapis.com:word@example.org/x",
        "https://@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:443/x",
        "https://fcm.googleapis.com:8443/x",
        "https://fcm.googleapis.com:80/x",
        "https://fcm.googleapis.com:/x",
        # IP addresses.
        "https://127.0.0.1/x",
        "https://10.0.0.1/x",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/x",
        "https://[::ffff:127.0.0.1]/x",
        "https://2130706433/x",
        "https://0x7f.0.0.1/x",
        # International names and letters that only look the same.
        "https://fcm.googleаpis.com/x",
        "https://ｆｃｍ.googleapis.com/x",
        "https://fcm。googleapis。com/x",
        "https://münchen.push.apple.com/x",
        # The coded form of international names. The HTTP client cannot read the
        # first two and raises an error.
        "https://xn--a.push.apple.com/x",
        "https://xn--99999999.notify.windows.com/x",
        "https://a.xn--a.push.apple.com/x",
        "https://xn--mnchen-3ya.push.apple.com/x",
        # Encoded characters in the host.
        "https://fcm%2egoogleapis.com/x",
        "https://example.org%2f.push.apple.com/x",
        "https://example.org%23.push.apple.com/x",
        "https://example.org%00.push.apple.com/x",
        # Signs that programs read in different ways.
        "https://example.org\\.push.apple.com/x",
        "https://example.org#.push.apple.com/x",
        "https://example.org?.push.apple.com/x",
        "https://example.org/.push.apple.com/x",
        "https:\\\\fcm.googleapis.com\\x",
        # Spaces and line breaks.
        " https://fcm.googleapis.com/x",
        "https://fcm.googleapis.com/x ",
        "https://fcm.googleapis.com/x\n",
        "https://fcm.googleapis.com/x\r\nX-Header: 1",
        "https://fcm.googleapis.com /x",
        "https://fcm.\ngoogleapis.com/x",
        "https://fcm.googleapis.com\t/x",
        "https://fcm.googleapis.com/a b",
        "https://fcm.googleapis.com/x\x00",
        "https://fcm.googleapis.com/x\u2028",
        # A path with more than one spelling, or with nothing in it.
        "https://fcm.googleapis.com/a/../b",
        "https://fcm.googleapis.com/a/./b",
        "https://fcm.googleapis.com/%zz",
        "https://fcm.googleapis.com/%",
        "https://fcm.googleapis.com/x#part",
        "https://fcm.googleapis.com/é",
        'https://fcm.googleapis.com/"',
        "https://fcm.googleapis.com/",
        "https://fcm.googleapis.com",
        "https://fcm.googleapis.com?x",
        f"{GOOGLE}/".ljust(2_001, "a"),
        "https://",
        "",
    ],
)
def test_every_other_address_is_refused_without_showing_it(address: str) -> None:
    with pytest.raises(PushServiceAddressError) as caught:
        get_push_service_origin(address)

    # The address is as good as a password.
    assert address == "" or address not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_a_random_address_is_refused_or_read_the_same_by_the_client() -> None:
    generator = random.Random(319)  # noqa: S311  (test data, no secret)
    parts = [
        *("https://", "fcm.googleapis.com", ".push.apple.com", ".notify.windows.com"),
        *("/", "//", "..", ".", ":", "@", "?", "#", "\\", "%2f", "%", "a", "Z", "0"),
        *("xn--", "-", " ", "\n", "é", "[::1]", "127.0.0.1", "example.org", ":443"),
    ]
    allowed_count = 0
    for _ in range(20_000):
        # The first part is mostly right, or nearly nothing would be allowed.
        start = generator.choice(["", "https://", "https://a", GOOGLE, f"{GOOGLE}/"])
        address = start + "".join(
            generator.choice(parts) for _ in range(generator.randrange(6))
        )
        try:
            origin = get_push_service_origin(address)
        except PushServiceAddressError:
            continue
        allowed_count += 1
        _assert_every_reader_sees_the_same_host(address, origin)
    assert allowed_count > 500


def test_every_allowed_random_host_can_be_read_by_the_client() -> None:
    generator = random.Random(320)  # noqa: S311  (test data, no secret)
    allowed_count = coded_count = 0
    for _ in range(20_000):
        labels = [
            generator.choice(["", "", "xn--"])
            + "".join(generator.choices("abnx019-", k=generator.randint(1, 8)))
            for _ in range(generator.randint(1, 3))
        ]
        ending = generator.choice([".push.apple.com", ".notify.windows.com"])
        address = f"https://{'.'.join(labels)}{ending}/x"
        coded_count += any(label.startswith("xn--") for label in labels)
        try:
            origin = get_push_service_origin(address)
        except PushServiceAddressError:
            continue
        allowed_count += 1
        _assert_every_reader_sees_the_same_host(address, origin)
    # Both kinds must really be there, or the test would prove nothing.
    assert min(allowed_count, coded_count) > 3_000


def _assert_every_reader_sees_the_same_host(address: str, origin: str) -> None:
    url, parts = httpx.URL(address), urlsplit(address)
    try:
        client_host = url.host
    except UnicodeError:
        client_host = "not readable"
    assert client_host == parts.hostname, address
    assert origin == f"https://{client_host}", address
    assert client_host == "fcm.googleapis.com" or client_host.endswith(
        (".push.apple.com", ".notify.windows.com")
    ), address
    assert (url.scheme, url.port, url.userinfo) == ("https", None, b""), address
    assert (parts.port, parts.username, parts.password) == (None, None, None), address
