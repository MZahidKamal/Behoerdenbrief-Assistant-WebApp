"""Unit tests: the keys, the tokens and the encryption of Web Push.

The fixed values are the public example of RFC 8291, section 5. All other keys
are made new in the test.
"""

import json
from datetime import timedelta

import allure
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.integrations.web_push.base import PushMessage, PushMessageTooLongError
from app.integrations.web_push.key_encoding import (
    WebPushKeyError,
    decode_authentication_secret,
    decode_public_key,
)
from app.integrations.web_push.message_encryption import (
    build_padded_message,
    encrypt_for_browser,
    encrypt_with_sender_values,
)
from app.integrations.web_push.vapid import (
    VapidKeys,
    create_vapid_key_texts,
    is_vapid_key_pair,
    is_vapid_subject,
    load_vapid_private_key,
)
from tests.support.authenticated_requests import NOW
from tests.support.web_push_browser import (
    BrowserSubscription,
    read_base64url,
    write_base64url,
)

pytestmark = [allure.feature("notifications"), allure.story("MEMORY D-377")]

# RFC 8291, section 5 and appendix A.
RFC_CONTENT = b"When I grow up, I want to be a watermelon"
RFC_SENDER_PRIVATE_VALUE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
RFC_BROWSER_PRIVATE_VALUE = "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"
RFC_BROWSER_PUBLIC_VALUE = (
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6S"
    "RpkNtoIAiw4"
)
RFC_AUTHENTICATION_VALUE = "BTBZMqHH6r4Tts7J_aSIgg"
RFC_SALT = "DGv6ra1nlYgDCS1FRnbzlw"
RFC_BODY = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6"
    "e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZ"
    "wbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
)
MESSAGE = PushMessage(title="চিঠি", body="Deine Frist läuft ab.", url="/letters")


def _load_private_key(text: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(
        int.from_bytes(read_base64url(text), "big"), ec.SECP256R1()
    )


def test_the_example_of_the_standard_gives_the_same_bytes() -> None:
    body = encrypt_with_sender_values(
        RFC_CONTENT,
        browser_public_key=decode_public_key(RFC_BROWSER_PUBLIC_VALUE),
        authentication_secret=decode_authentication_secret(RFC_AUTHENTICATION_VALUE),
        sender_private_key=_load_private_key(RFC_SENDER_PRIVATE_VALUE),
        salt=read_base64url(RFC_SALT),
    )

    assert write_base64url(body) == RFC_BODY


def test_the_browser_side_of_the_tests_reads_the_example_of_the_standard() -> None:
    # So the other tests can trust `BrowserSubscription`.
    browser = BrowserSubscription(
        _load_private_key(RFC_BROWSER_PRIVATE_VALUE),
        read_base64url(RFC_AUTHENTICATION_VALUE),
    )

    assert browser.decrypt(read_base64url(RFC_BODY)) == RFC_CONTENT


def test_the_browser_can_read_a_message() -> None:
    browser = BrowserSubscription()

    body = encrypt_for_browser(build_padded_message(MESSAGE), browser.build_target())

    assert json.loads(browser.decrypt(body)) == {
        "title": "চিঠি",
        "body": "Deine Frist läuft ab.",
        "url": "/letters",
    }


def test_every_message_has_the_same_length_and_fits_all_services() -> None:
    target = BrowserSubscription().build_target()
    messages = [
        PushMessage(title="", body="", url=""),
        MESSAGE,
        PushMessage(title="a" * 200, body="ক" * 500, url="/letters"),
    ]

    lengths = {
        len(encrypt_for_browser(build_padded_message(message), target))
        for message in messages
    }

    assert lengths == {2_151}


def test_a_message_that_is_one_byte_too_long_is_refused() -> None:
    overhead = len(json.dumps({"title": "", "body": "", "url": ""}))
    longest = PushMessage(title="", body="a" * (2_048 - overhead), url="")
    too_long = PushMessage(title="", body="b" * (2_049 - overhead), url="")

    assert len(build_padded_message(longest)) == 2_048
    with pytest.raises(PushMessageTooLongError) as caught:
        build_padded_message(too_long)
    assert "bbb" not in str(caught.value)


def test_two_equal_messages_share_no_salt_and_no_sender_key() -> None:
    target = BrowserSubscription().build_target()

    first, second = (
        encrypt_for_browser(build_padded_message(MESSAGE), target) for _ in range(2)
    )

    assert first[:16] != second[:16]
    assert first[21:86] != second[21:86]


def _build_hybrid_point() -> str:
    # The same length and the same x and y, but another first byte.
    # A fixed point, because its text becomes a part of the test name.
    point = read_base64url(RFC_BROWSER_PUBLIC_VALUE)
    return write_base64url(bytes([6 + point[-1] % 2]) + point[1:])


@pytest.mark.parametrize(
    "public_key",
    [
        "",
        "A",
        RFC_BROWSER_PUBLIC_VALUE + "=",
        RFC_BROWSER_PUBLIC_VALUE[:-1],
        RFC_BROWSER_PUBLIC_VALUE + "A",
        " " + RFC_BROWSER_PUBLIC_VALUE,
        RFC_BROWSER_PUBLIC_VALUE + "\n",
        RFC_BROWSER_PUBLIC_VALUE[:20] + "\n" + RFC_BROWSER_PUBLIC_VALUE[20:],
        # The normal base64 alphabet, and a letter outside ASCII.
        RFC_BROWSER_PUBLIC_VALUE.replace("-", "+").replace("_", "/"),
        RFC_BROWSER_PUBLIC_VALUE[:-1] + "é",
        # The last sign also has bits that belong to no byte.
        RFC_BROWSER_PUBLIC_VALUE[:-1] + "5",
        # The right length, but no point on the curve.
        write_base64url(b"\x04" + b"\x01" * 64),
        write_base64url(b"\x04" + b"\x00" * 64),
        write_base64url(b"\x00" * 65),
        write_base64url(b"\x02" + b"\x01" * 64),
        _build_hybrid_point(),
        # The short form of a real point.
        write_base64url(b"\x03" + read_base64url(RFC_BROWSER_PUBLIC_VALUE)[1:33]),
    ],
)
def test_a_wrong_public_key_is_refused(public_key: str) -> None:
    with pytest.raises(WebPushKeyError) as caught:
        decode_public_key(public_key)

    assert public_key == "" or public_key == "A" or public_key not in str(caught.value)


@pytest.mark.parametrize(
    "secret",
    [
        "",
        RFC_AUTHENTICATION_VALUE + "==",
        RFC_AUTHENTICATION_VALUE[:-1],
        write_base64url(b"\x01" * 15),
        write_base64url(b"\x01" * 17),
        # The same 16 bytes with other last bits.
        RFC_AUTHENTICATION_VALUE[:-1] + "h",
    ],
)
def test_a_wrong_authentication_secret_is_refused(secret: str) -> None:
    with pytest.raises(WebPushKeyError):
        decode_authentication_secret(secret)


def test_right_keys_of_a_browser_give_their_bytes() -> None:
    assert len(decode_public_key(RFC_BROWSER_PUBLIC_VALUE)) == 65
    assert len(decode_authentication_secret(RFC_AUTHENTICATION_VALUE)) == 16


def test_a_token_names_only_its_push_service_and_ends_soon() -> None:
    public_key, private_key = create_vapid_key_texts()
    vapid_keys = VapidKeys(
        public_key,
        load_vapid_private_key(private_key.get_secret_value()),
        "mailto:push@example.com",
    )

    header = vapid_keys.create_authorization_header("https://fcm.googleapis.com", NOW)

    scheme, token_part, key_part = header.replace(",", "").split(" ")
    assert (scheme, token_part[:2], key_part == f"k={public_key}") == (
        "vapid",
        "t=",
        True,
    )
    # The push service checks the token with the public key of the header.
    signing_key = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), read_base64url(key_part[2:])
    )
    token = token_part[2:]
    claims = jwt.decode(
        token,
        signing_key,
        algorithms=["ES256"],
        audience="https://fcm.googleapis.com",
        options={"verify_exp": False},
    )
    assert jwt.get_unverified_header(token) == {"alg": "ES256", "typ": "JWT"}
    assert claims == {
        "aud": "https://fcm.googleapis.com",
        "exp": int((NOW + timedelta(hours=1)).timestamp()),
        "sub": "mailto:push@example.com",
    }


def test_printed_keys_show_neither_the_private_key_nor_the_contact() -> None:
    public_key, private_key = create_vapid_key_texts()
    vapid_keys = VapidKeys(
        public_key,
        load_vapid_private_key(private_key.get_secret_value()),
        "mailto:push@example.com",
    )
    target = BrowserSubscription().build_target()

    # Only yes or no, so a failed test shows no key.
    is_private_key_hidden = private_key.get_secret_value() not in repr(vapid_keys)
    assert is_private_key_hidden
    assert "push@example.com" not in repr(vapid_keys)
    assert repr(target) == "PushSubscriptionTarget()"
    assert repr(MESSAGE) == "PushMessage()"


def test_a_new_key_pair_fits_and_is_never_the_same() -> None:
    pairs = [create_vapid_key_texts() for _ in range(20)]

    fits = [
        is_vapid_key_pair(public_key, private_key.get_secret_value())
        for public_key, private_key in pairs
    ]
    lengths = {
        (len(read_base64url(public)), len(read_base64url(private.get_secret_value())))
        for public, private in pairs
    }
    other_pair_fits = is_vapid_key_pair(pairs[0][0], pairs[1][1].get_secret_value())
    assert fits == [True] * 20
    assert lengths == {(65, 32)}
    assert other_pair_fits is False
    assert len({public_key for public_key, _ in pairs}) == 20


@pytest.mark.parametrize(
    "value", [b"\x00" * 32, b"\xff" * 32, b"\x01" * 31, b"\x01" * 33]
)
def test_a_wrong_private_key_is_refused(value: bytes) -> None:
    with pytest.raises(WebPushKeyError):
        load_vapid_private_key(write_base64url(value))


@pytest.mark.parametrize(
    ("subject", "is_allowed"),
    [
        ("mailto:push@example.com", True),
        ("https://example.com", True),
        ("https://example.com/contact", True),
        ("push@example.com", False),
        ("mailto:", False),
        ("mailto:push@localhost", False),
        ("mailto: push@example.com", False),
        ("mailto:<push@example.com>", False),
        ("mailto:push@example.com\n", False),
        ("http://example.com", False),
        ("https://localhost", False),
        ("https://user@example.com", False),
        ("", False),
    ],
)
def test_the_contact_must_have_a_form_that_all_services_take(
    subject: str, *, is_allowed: bool
) -> None:
    assert is_vapid_subject(subject) is is_allowed
