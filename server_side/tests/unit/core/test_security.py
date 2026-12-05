"""Unit tests for the Supabase token check in `app/core/security.py`.

Every test makes its own EC P-256 key pair and signs its own test tokens.
A fake key server (`httpx.MockTransport`) answers the key requests, so no
real secret and no network are used. The claims look like the claims of a
real local token from T-071.
"""

import asyncio
import base64
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import allure
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm
from pydantic import HttpUrl

from app.core.security import (
    JSON_WEB_KEY_SET_FETCH_TIMEOUT_SECONDS,
    AuthenticationMethod,
    InvalidTokenError,
    MfaLevel,
    SupabaseAccessTokenVerifier,
    SupabaseJsonWebKeySetCache,
    TokenVerificationUnavailableError,
    build_json_web_key_set_url,
)
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3, MEMORY D-119).
TOKEN_VERIFICATION_STORY = "SECURITY §4.3"  # noqa: S105  (a story name)

# Invented addresses; the fake key server answers every request.
TEST_ISSUER = "https://supabase.example.test/auth/v1"
TEST_JSON_WEB_KEY_SET_URL = (
    "https://supabase.example.test/auth/v1/.well-known/jwks.json"
)
TEST_KEY_ID = "test-key-1"
OTHER_KEY_ID = "test-key-2"

# The test "now". Tokens expire one hour later.
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
NOW_TIMESTAMP = int(NOW.timestamp())
EXPIRES_AT_TIMESTAMP = NOW_TIMESTAMP + 3600
PASSWORD_TIMESTAMP = NOW_TIMESTAMP - 600
TOTP_TIMESTAMP = NOW_TIMESTAMP - 60

TEST_USER_ID = "4f8b1c2e-6d3a-4e5f-9a7b-1c2d3e4f5a6b"
TEST_SESSION_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"

# A timestamp far too large for a Python datetime.
TOO_LARGE_TIMESTAMP = 10**20


class FakeJsonWebKeySetServer:
    """A fake Supabase key endpoint for one test.

    Args:
        json_web_key_set: The JSON answer. Change it later to act like a
            key change in Supabase.
    """

    def __init__(self, json_web_key_set: object) -> None:
        self.json_web_key_set = json_web_key_set
        self.status_code = 200
        self.raw_content: bytes | None = None
        self.error_to_raise: type[httpx.TransportError] | None = None
        self.requests: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self._handle_request)

    async def _handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        # Give other waiting tasks a chance to run, like a real network wait.
        await asyncio.sleep(0)
        if self.error_to_raise is not None:
            raise self.error_to_raise("fake network error", request=request)
        if self.raw_content is not None:
            return httpx.Response(self.status_code, content=self.raw_content)
        return httpx.Response(self.status_code, json=self.json_web_key_set)


def _create_private_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _build_public_key_entry(
    private_key: ec.EllipticCurvePrivateKey, key_id: str
) -> dict[str, Any]:
    key_entry = ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    key_entry.update({"kid": key_id, "alg": "ES256", "use": "sig"})
    return key_entry


def _build_key_set(*key_entries: object) -> dict[str, Any]:
    return {"keys": list(key_entries)}


def _build_claims() -> dict[str, Any]:
    # The claim names of a real local user token (T-071).
    return {
        "aal": "aal1",
        "amr": [{"method": "password", "timestamp": PASSWORD_TIMESTAMP}],
        "app_metadata": {"provider": "email", "providers": ["email"]},
        "aud": "authenticated",
        "email": "user@example.test",
        "exp": EXPIRES_AT_TIMESTAMP,
        "iat": NOW_TIMESTAMP - 60,
        "is_anonymous": False,
        "iss": TEST_ISSUER,
        "phone": "",
        "role": "authenticated",
        "session_id": TEST_SESSION_ID,
        "sub": TEST_USER_ID,
        "user_metadata": {},
    }


def _sign_token(
    claims: dict[str, Any],
    private_key: ec.EllipticCurvePrivateKey,
    key_id: str = TEST_KEY_ID,
) -> str:
    return jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": key_id})


def _create_verifier(
    server: FakeJsonWebKeySetServer, clock: ManualClock
) -> SupabaseAccessTokenVerifier:
    json_web_key_set_cache = SupabaseJsonWebKeySetCache(
        TEST_JSON_WEB_KEY_SET_URL, clock, http_transport=server.transport
    )
    return SupabaseAccessTokenVerifier(json_web_key_set_cache, TEST_ISSUER, clock)


@pytest.fixture
def private_key() -> ec.EllipticCurvePrivateKey:
    """Give a new test signing key, made only for this test.

    Returns:
        An EC P-256 private key.
    """
    return _create_private_key()


@pytest.fixture
def server(private_key: ec.EllipticCurvePrivateKey) -> FakeJsonWebKeySetServer:
    """Give a fake key server that knows the public key of `private_key`.

    Args:
        private_key: The test signing key.

    Returns:
        The fake server.
    """
    return FakeJsonWebKeySetServer(
        _build_key_set(_build_public_key_entry(private_key, TEST_KEY_ID))
    )


@pytest.fixture
def clock() -> ManualClock:
    """Give a clock that stands at the test "now".

    Returns:
        The clock.
    """
    return ManualClock(NOW)


async def _expect_invalid_token(
    verifier: SupabaseAccessTokenVerifier, access_token: str
) -> InvalidTokenError:
    with pytest.raises(InvalidTokenError) as error_information:
        await verifier.verify_access_token(access_token)
    # The client only ever gets the generic title; the reason stays inside.
    assert error_information.value.detail == "Invalid or expired token"
    return error_information.value


# --- A valid token ---------------------------------------------------------


async def test_verify_access_token_returns_content_when_token_is_valid(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)

    # Act
    verified_access_token = await verifier.verify_access_token(access_token)

    # Assert
    password_time = datetime.fromtimestamp(PASSWORD_TIMESTAMP, UTC)
    assert verified_access_token.user_id == UUID(TEST_USER_ID)
    assert verified_access_token.session_id == UUID(TEST_SESSION_ID)
    assert verified_access_token.mfa_level is MfaLevel.SINGLE_FACTOR
    assert verified_access_token.authentication_methods == (
        AuthenticationMethod(method="password", authenticated_at=password_time),
    )
    assert verified_access_token.session_started_at == password_time
    assert verified_access_token.password_authenticated_at == password_time
    assert verified_access_token.expires_at == datetime.fromtimestamp(
        EXPIRES_AT_TIMESTAMP, UTC
    )
    # One fetch, to the Supabase key address.
    assert [str(request.url) for request in server.requests] == [
        TEST_JSON_WEB_KEY_SET_URL
    ]


async def test_verify_access_token_reads_two_factor_session_when_totp_was_used(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: after the TOTP step, `amr` has a newer `totp` entry first and
    # the older `password` entry second (T-071: the order is not promised).
    claims = _build_claims()
    claims["aal"] = "aal2"
    claims["amr"] = [
        {"method": "totp", "timestamp": TOTP_TIMESTAMP},
        {"method": "password", "timestamp": PASSWORD_TIMESTAMP},
    ]
    verifier = _create_verifier(server, clock)

    # Act
    verified_access_token = await verifier.verify_access_token(
        _sign_token(claims, private_key)
    )

    # Assert: the session start is the smallest time, not the first entry.
    password_time = datetime.fromtimestamp(PASSWORD_TIMESTAMP, UTC)
    assert verified_access_token.mfa_level is MfaLevel.TWO_FACTOR
    assert verified_access_token.session_started_at == password_time
    assert verified_access_token.password_authenticated_at == password_time
    assert [
        authentication_method.method
        for authentication_method in verified_access_token.authentication_methods
    ] == ["totp", "password"]


async def test_verify_access_token_has_no_password_time_when_only_email_code_was_used(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the session from the sign-up email code has only `otp`
    # (MEMORY D-172). An unknown method name is allowed too.
    claims = _build_claims()
    claims["amr"] = [
        {"method": "otp", "timestamp": PASSWORD_TIMESTAMP},
        {"method": "sso/saml", "timestamp": TOTP_TIMESTAMP},
    ]
    verifier = _create_verifier(server, clock)

    # Act
    verified_access_token = await verifier.verify_access_token(
        _sign_token(claims, private_key)
    )

    # Assert
    assert verified_access_token.password_authenticated_at is None
    assert verified_access_token.session_started_at == datetime.fromtimestamp(
        PASSWORD_TIMESTAMP, UTC
    )


# --- Signature and header --------------------------------------------------


async def test_verify_access_token_raises_invalid_token_error_when_key_is_other(
    server: FakeJsonWebKeySetServer, clock: ManualClock
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: signed with another key, but with the known key id.
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), _create_private_key())

    # Act
    error = await _expect_invalid_token(verifier, access_token)

    # Assert: neither the reason nor the client text shows the token.
    assert error.code == "invalid_token"
    assert error.status == 401
    assert access_token not in error.reason
    assert access_token not in error.detail


@pytest.mark.parametrize("algorithm", ["none", "HS256", "RS256"])
async def test_verify_access_token_raises_invalid_token_error_when_algorithm_is_other(
    server: FakeJsonWebKeySetServer, clock: ManualClock, algorithm: str
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: a token that is correctly signed with another algorithm.
    signing_keys: dict[str, Any] = {
        "none": None,
        "HS256": bytes(range(32)),
        "RS256": rsa.generate_private_key(public_exponent=65537, key_size=2048),
    }
    access_token = jwt.encode(
        _build_claims(),
        signing_keys[algorithm],
        algorithm=algorithm,
        headers={"kid": TEST_KEY_ID},
    )
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, access_token)

    # Assert: refused before any key is fetched.
    assert "algorithm" in error.reason
    assert server.requests == []


@pytest.mark.parametrize(
    "headers",
    [{}, {"kid": ""}],
    ids=["missing", "empty"],
)
async def test_verify_access_token_raises_invalid_token_error_when_key_id_is_wrong(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    headers: dict[str, Any],
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    access_token = jwt.encode(
        _build_claims(), private_key, algorithm="ES256", headers=headers
    )
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, access_token)

    # Assert
    assert "key id" in error.reason
    assert server.requests == []


async def test_verify_access_token_raises_invalid_token_error_when_key_id_is_number(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: PyJWT cannot sign a token with a number as key id. So the
    # header part of a signed token is swapped for a header with one.
    signed_token = _sign_token(_build_claims(), private_key)
    _, payload_part, signature_part = signed_token.split(".")
    header = {"alg": "ES256", "kid": 7, "typ": "JWT"}
    header_part = (
        base64.urlsafe_b64encode(json.dumps(header).encode()).rstrip(b"=").decode()
    )
    access_token = f"{header_part}.{payload_part}.{signature_part}"
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, access_token)

    # Assert: PyJWT refuses the header while reading it.
    assert "not a valid JWT" in error.reason
    assert server.requests == []


@pytest.mark.parametrize(
    "access_token", ["", "not-a-token", "a.b.c"], ids=["empty", "one_part", "bad"]
)
async def test_verify_access_token_raises_invalid_token_error_when_text_is_not_jwt(
    server: FakeJsonWebKeySetServer, clock: ManualClock, access_token: str
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, access_token)

    # Assert
    assert "not a valid JWT" in error.reason


# --- Audience and issuer ---------------------------------------------------


@pytest.mark.parametrize(
    ("claim_name", "wrong_value"),
    [
        ("aud", "anon"),
        ("aud", ["other"]),
        ("aud", None),
        ("iss", "https://other.example.test/auth/v1"),
        ("iss", "http://127.0.0.1:54321/auth/v1"),
        ("iss", None),
        ("sub", None),
        ("sub", 123),
    ],
    ids=[
        "wrong_audience",
        "audience_list_without_ours",
        "missing_audience",
        "other_project",
        "local_issuer",
        "missing_issuer",
        "missing_subject",
        "subject_number",
    ],
)
async def test_verify_access_token_raises_invalid_token_error_when_claim_is_wrong(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    claim_name: str,
    wrong_value: object,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: `None` removes the claim.
    claims = _build_claims()
    if wrong_value is None:
        del claims[claim_name]
    else:
        claims[claim_name] = wrong_value
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, _sign_token(claims, private_key))

    # Assert: PyJWT refused it.
    assert error.reason == "The token is not valid."


# --- Expiry ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds_after_expiry", "is_valid"),
    [(-1, True), (0, False), (1, False)],
    ids=["one_second_before", "at_expiry", "one_second_after"],
)
async def test_verify_access_token_checks_expiry_with_injected_clock(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    seconds_after_expiry: int,
    is_valid: bool,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the clock stands near `exp`; the real time does not matter.
    clock = ManualClock(
        datetime.fromtimestamp(EXPIRES_AT_TIMESTAMP + seconds_after_expiry, UTC)
    )
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)

    # Act and assert
    if is_valid:
        verified_access_token = await verifier.verify_access_token(access_token)
        assert verified_access_token.user_id == UUID(TEST_USER_ID)
    else:
        error = await _expect_invalid_token(verifier, access_token)
        assert "expired" in error.reason


async def test_verify_access_token_raises_invalid_token_error_when_expiry_is_missing(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    claims = _build_claims()
    del claims["exp"]
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, _sign_token(claims, private_key))

    # Assert: refused as a missing required claim.
    assert error.reason == "The token is not valid."
    assert isinstance(error.__cause__, jwt.MissingRequiredClaimError)


@pytest.mark.parametrize(
    "wrong_expiry",
    [str(EXPIRES_AT_TIMESTAMP), True, EXPIRES_AT_TIMESTAMP + 0.5],
    ids=["text", "boolean", "decimal"],
)
async def test_verify_access_token_raises_invalid_token_error_when_expiry_is_not_number(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    wrong_expiry: object,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the value would be in the future if it were read as a number.
    claims = _build_claims()
    claims["exp"] = wrong_expiry
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, _sign_token(claims, private_key))

    # Assert
    assert "not a whole number" in error.reason


# --- Role, anonymous, MFA level and ids --------------------------------------


@pytest.mark.parametrize(
    ("claim_name", "wrong_value", "expected_reason"),
    [
        ("role", "anon", "role"),
        ("role", "service_role", "role"),
        ("role", None, "role"),
        ("is_anonymous", True, "Anonymous"),
        ("is_anonymous", "false", "Anonymous"),
        ("is_anonymous", None, "Anonymous"),
        ("aal", "aal3", "MFA level"),
        ("aal", "AAL1", "MFA level"),
        ("aal", 1, "MFA level"),
        ("aal", None, "MFA level"),
        ("sub", "not-a-uuid", "not a UUID"),
        ("sub", TEST_USER_ID.upper(), "not a UUID"),
        ("sub", "{" + TEST_USER_ID + "}", "not a UUID"),
        ("session_id", "not-a-uuid", "not a UUID"),
        ("session_id", TEST_SESSION_ID.replace("-", ""), "not a UUID"),
        ("session_id", None, "not a UUID"),
        ("session_id", 123, "not a UUID"),
    ],
    ids=[
        "role_anon",
        "role_service_role",
        "role_missing",
        "anonymous_true",
        "anonymous_text",
        "anonymous_missing",
        "mfa_level_unknown",
        "mfa_level_upper_case",
        "mfa_level_number",
        "mfa_level_missing",
        "user_id_not_uuid",
        "user_id_upper_case",
        "user_id_braces",
        "session_id_not_uuid",
        "session_id_without_hyphens",
        "session_id_missing",
        "session_id_number",
    ],
)
async def test_verify_access_token_raises_invalid_token_error_when_user_claim_is_wrong(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    claim_name: str,
    wrong_value: object,
    expected_reason: str,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: `None` removes the claim.
    claims = _build_claims()
    if wrong_value is None:
        del claims[claim_name]
    else:
        claims[claim_name] = wrong_value
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, _sign_token(claims, private_key))

    # Assert
    assert expected_reason in error.reason


# --- Login methods (`amr`) -------------------------------------------------


@pytest.mark.parametrize(
    ("wrong_login_methods", "expected_reason"),
    [
        (None, "login methods"),
        ([], "login methods"),
        ("password", "login methods"),
        (["password"], "login methods"),
        ([{"timestamp": PASSWORD_TIMESTAMP}], "login methods"),
        ([{"method": "", "timestamp": PASSWORD_TIMESTAMP}], "login methods"),
        ([{"method": 5, "timestamp": PASSWORD_TIMESTAMP}], "login methods"),
        ([{"method": "password"}], "not a whole number"),
        ([{"method": "password", "timestamp": True}], "not a whole number"),
        (
            [{"method": "password", "timestamp": str(PASSWORD_TIMESTAMP)}],
            "not a whole number",
        ),
    ],
    ids=[
        "missing",
        "empty_list",
        "text",
        "entry_not_object",
        "method_missing",
        "method_empty",
        "method_not_text",
        "time_missing",
        "time_boolean",
        "time_text",
    ],
)
async def test_verify_access_token_raises_invalid_token_error_when_login_methods_wrong(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    wrong_login_methods: object,
    expected_reason: str,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: `None` removes the claim.
    claims = _build_claims()
    if wrong_login_methods is None:
        del claims["amr"]
    else:
        claims["amr"] = wrong_login_methods
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, _sign_token(claims, private_key))

    # Assert
    assert expected_reason in error.reason


async def test_verify_access_token_raises_invalid_token_error_when_two_password_entries(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    claims = _build_claims()
    claims["amr"] = [
        {"method": "password", "timestamp": PASSWORD_TIMESTAMP},
        {"method": "password", "timestamp": TOTP_TIMESTAMP},
    ]
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, _sign_token(claims, private_key))

    # Assert
    assert "more than one password entry" in error.reason


@pytest.mark.parametrize(
    "change_claims",
    [
        lambda claims: claims.update(exp=TOO_LARGE_TIMESTAMP),
        lambda claims: claims.update(
            amr=[{"method": "password", "timestamp": TOO_LARGE_TIMESTAMP}]
        ),
    ],
    ids=["expiry", "login_time"],
)
async def test_verify_access_token_raises_invalid_token_error_when_time_is_too_large(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    change_claims: Callable[[dict[str, Any]], None],
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    claims = _build_claims()
    change_claims(claims)
    verifier = _create_verifier(server, clock)

    # Act
    error = await _expect_invalid_token(verifier, _sign_token(claims, private_key))

    # Assert
    assert "out of range" in error.reason


# --- Key cache ---------------------------------------------------------------


async def test_cache_keeps_keys_for_ten_minutes_and_then_fetches_again(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)
    await verifier.verify_access_token(access_token)

    # Act and assert: still the first fetch at 9:59.
    clock.move_forward(timedelta(minutes=9, seconds=59))
    await verifier.verify_access_token(access_token)
    assert len(server.requests) == 1

    # Act and assert: a new fetch at exactly 10:00.
    clock.move_forward(timedelta(seconds=1))
    await verifier.verify_access_token(access_token)
    assert len(server.requests) == 2


async def test_cache_fetches_again_when_key_id_is_new(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the keys are loaded; then Supabase adds a new key.
    verifier = _create_verifier(server, clock)
    await verifier.verify_access_token(_sign_token(_build_claims(), private_key))
    new_private_key = _create_private_key()
    server.json_web_key_set = _build_key_set(
        _build_public_key_entry(private_key, TEST_KEY_ID),
        _build_public_key_entry(new_private_key, OTHER_KEY_ID),
    )
    clock.move_forward(timedelta(seconds=30))

    # Act: a token with the new key, long before the 10 minutes are over.
    verified_access_token = await verifier.verify_access_token(
        _sign_token(_build_claims(), new_private_key, key_id=OTHER_KEY_ID)
    )

    # Assert
    assert verified_access_token.user_id == UUID(TEST_USER_ID)
    assert len(server.requests) == 2


async def test_cache_fetches_for_unknown_key_id_at_most_every_thirty_seconds(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the keys are loaded 30 seconds before.
    verifier = _create_verifier(server, clock)
    await verifier.verify_access_token(_sign_token(_build_claims(), private_key))
    clock.move_forward(timedelta(seconds=30))
    unknown_key_token = _sign_token(
        _build_claims(), _create_private_key(), key_id=OTHER_KEY_ID
    )

    # Act and assert: the first unknown key id causes one new fetch.
    error = await _expect_invalid_token(verifier, unknown_key_token)
    assert "unknown key" in error.reason
    assert len(server.requests) == 2

    # Act and assert: 29 seconds later, no new fetch.
    clock.move_forward(timedelta(seconds=29))
    await _expect_invalid_token(verifier, unknown_key_token)
    assert len(server.requests) == 2

    # Act and assert: 30 seconds later, one new fetch again.
    clock.move_forward(timedelta(seconds=1))
    await _expect_invalid_token(verifier, unknown_key_token)
    assert len(server.requests) == 3


def _set_server_status_500(server: FakeJsonWebKeySetServer) -> None:
    server.status_code = 500


def _set_server_bad_json(server: FakeJsonWebKeySetServer) -> None:
    server.raw_content = b"not json"


def _set_server_timeout(server: FakeJsonWebKeySetServer) -> None:
    server.error_to_raise = httpx.ReadTimeout


def _set_server_connection_error(server: FakeJsonWebKeySetServer) -> None:
    server.error_to_raise = httpx.ConnectError


def _set_server_list_answer(server: FakeJsonWebKeySetServer) -> None:
    server.json_web_key_set = []


def _set_server_answer_without_keys(server: FakeJsonWebKeySetServer) -> None:
    server.json_web_key_set = {"other": []}


@pytest.mark.parametrize(
    "break_server",
    [
        _set_server_status_500,
        _set_server_bad_json,
        _set_server_timeout,
        _set_server_connection_error,
        _set_server_list_answer,
        _set_server_answer_without_keys,
    ],
    ids=[
        "status_500",
        "bad_json",
        "timeout",
        "connection_error",
        "list_answer",
        "no_keys_member",
    ],
)
async def test_verify_access_token_raises_unavailable_error_when_key_fetch_fails(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    break_server: Callable[[FakeJsonWebKeySetServer], None],
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    break_server(server)
    verifier = _create_verifier(server, clock)

    # Act
    with pytest.raises(TokenVerificationUnavailableError) as error_information:
        await verifier.verify_access_token(_sign_token(_build_claims(), private_key))

    # Assert: the client gets only the title; the reason stays inside.
    assert error_information.value.code == "service_unavailable"
    assert error_information.value.status == 503
    assert error_information.value.detail == "Service unavailable"
    assert error_information.value.reason == (
        "The public keys for the token check could not be fetched."
    )


def _change_key_curve(key_entry: dict[str, Any]) -> None:
    other_curve_key = ec.generate_private_key(ec.SECP384R1())
    key_entry.update(ECAlgorithm.to_jwk(other_curve_key.public_key(), as_dict=True))


def _remove_key_id(key_entry: dict[str, Any]) -> None:
    del key_entry["kid"]


def _set_other_algorithm(key_entry: dict[str, Any]) -> None:
    key_entry["alg"] = "ES384"


def _set_encryption_use(key_entry: dict[str, Any]) -> None:
    key_entry["use"] = "enc"


def _set_other_key_type(key_entry: dict[str, Any]) -> None:
    key_entry["kty"] = "RSA"


def _break_key_point(key_entry: dict[str, Any]) -> None:
    key_entry["x"] = "AAAA"


def _add_private_part(key_entry: dict[str, Any]) -> None:
    private_key_entry = ECAlgorithm.to_jwk(_create_private_key(), as_dict=True)
    key_entry.update(private_key_entry)


@pytest.mark.parametrize(
    "spoil_key_entry",
    [
        _change_key_curve,
        _remove_key_id,
        _set_other_algorithm,
        _set_encryption_use,
        _set_other_key_type,
        _break_key_point,
        _add_private_part,
    ],
    ids=[
        "curve_p384",
        "no_key_id",
        "algorithm_es384",
        "use_encryption",
        "key_type_rsa",
        "broken_point",
        "private_key",
    ],
)
async def test_cache_ignores_key_when_key_is_not_public_p256_signing_key(
    private_key: ec.EllipticCurvePrivateKey,
    clock: ManualClock,
    spoil_key_entry: Callable[[dict[str, Any]], None],
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the only key in the set is not usable.
    key_entry = _build_public_key_entry(private_key, TEST_KEY_ID)
    spoil_key_entry(key_entry)
    server = FakeJsonWebKeySetServer(_build_key_set(key_entry))
    verifier = _create_verifier(server, clock)

    # Act and assert: no usable key is like a failed fetch.
    with pytest.raises(TokenVerificationUnavailableError):
        await verifier.verify_access_token(_sign_token(_build_claims(), private_key))


async def test_cache_uses_good_key_when_set_also_has_unusable_keys(
    private_key: ec.EllipticCurvePrivateKey, clock: ManualClock
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: a key of another curve first, then the good key.
    other_curve_entry = _build_public_key_entry(private_key, OTHER_KEY_ID)
    _change_key_curve(other_curve_entry)
    server = FakeJsonWebKeySetServer(
        _build_key_set(
            other_curve_entry,
            "not an object",
            _build_public_key_entry(private_key, TEST_KEY_ID),
        )
    )
    verifier = _create_verifier(server, clock)

    # Act
    verified_access_token = await verifier.verify_access_token(
        _sign_token(_build_claims(), private_key)
    )

    # Assert
    assert verified_access_token.user_id == UUID(TEST_USER_ID)


async def test_cache_never_uses_old_keys_when_fetch_after_ten_minutes_fails(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the keys are loaded; 10 minutes later Supabase fails.
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)
    await verifier.verify_access_token(access_token)
    server.status_code = 500
    clock.move_forward(timedelta(minutes=10))

    # Act and assert: the old keys are not used.
    with pytest.raises(TokenVerificationUnavailableError):
        await verifier.verify_access_token(access_token)
    assert len(server.requests) == 2


async def test_cache_keeps_fresh_keys_when_fetch_for_unknown_key_id_fails(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the keys are loaded and still fresh; 30 seconds later
    # Supabase fails.
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)
    await verifier.verify_access_token(access_token)
    server.status_code = 500
    clock.move_forward(timedelta(seconds=30))
    unknown_key_token = _sign_token(
        _build_claims(), _create_private_key(), key_id=OTHER_KEY_ID
    )

    # Act and assert: the unknown key id causes a new fetch, which fails.
    with pytest.raises(TokenVerificationUnavailableError):
        await verifier.verify_access_token(unknown_key_token)
    assert len(server.requests) == 2

    # Act: a token with the known key id, right after the failed fetch.
    try:
        verified_access_token = await verifier.verify_access_token(access_token)
    except (InvalidTokenError, TokenVerificationUnavailableError) as error:
        pytest.fail(f"The fresh old keys were not used ({error.reason}).")

    # Assert: the fresh old keys were used, with no further fetch.
    assert verified_access_token.user_id == UUID(TEST_USER_ID)
    assert len(server.requests) == 2


async def test_cache_waits_thirty_seconds_before_next_fetch_when_fetch_failed(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: the first fetch fails.
    server.status_code = 500
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)
    with pytest.raises(TokenVerificationUnavailableError):
        await verifier.verify_access_token(access_token)

    # Act and assert: 29 seconds later, `503` again without a new fetch.
    server.status_code = 200
    clock.move_forward(timedelta(seconds=29))
    with pytest.raises(TokenVerificationUnavailableError) as error_information:
        await verifier.verify_access_token(access_token)
    assert len(server.requests) == 1
    assert error_information.value.detail == "Service unavailable"
    assert error_information.value.reason == (
        "The public keys for the token check are not available."
    )

    # Act and assert: 30 seconds later, a new fetch, and the token is valid.
    clock.move_forward(timedelta(seconds=1))
    verified_access_token = await verifier.verify_access_token(access_token)
    assert verified_access_token.user_id == UUID(TEST_USER_ID)
    assert len(server.requests) == 2


async def test_cache_fetches_with_three_second_timeout(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    verifier = _create_verifier(server, clock)

    # Act
    await verifier.verify_access_token(_sign_token(_build_claims(), private_key))

    # Assert: httpx gives the timeout to the transport with each request.
    assert JSON_WEB_KEY_SET_FETCH_TIMEOUT_SECONDS == 3.0
    assert server.requests[0].extensions["timeout"] == {
        "connect": 3.0,
        "read": 3.0,
        "write": 3.0,
        "pool": 3.0,
    }


async def test_cache_fetches_once_when_two_requests_come_at_same_time(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)

    # Act: both requests start before the first fetch is done.
    first_result, second_result = await asyncio.gather(
        verifier.verify_access_token(access_token),
        verifier.verify_access_token(access_token),
        return_exceptions=True,
    )

    # Assert: both requests got the same checked token; an error would be a
    # result here, so it fails this check instead of stopping the test.
    assert first_result == second_result
    assert len(server.requests) == 1


# --- Helpers and errors ------------------------------------------------------


@pytest.mark.parametrize(
    ("supabase_url", "expected_json_web_key_set_url"),
    [
        (
            "http://127.0.0.1:54321",
            "http://127.0.0.1:54321/auth/v1/.well-known/jwks.json",
        ),
        (
            "https://supabase.example.test/",
            "https://supabase.example.test/auth/v1/.well-known/jwks.json",
        ),
    ],
    ids=["local_without_slash", "with_slash"],
)
def test_build_json_web_key_set_url_adds_key_path_when_url_is_given(
    supabase_url: str, expected_json_web_key_set_url: str
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Act
    json_web_key_set_url = build_json_web_key_set_url(HttpUrl(supabase_url))

    # Assert: exactly one "/" before the path.
    assert json_web_key_set_url == expected_json_web_key_set_url


def test_errors_have_documented_codes_when_raised() -> None:
    allure.dynamic.story("API_DESIGN §3.3")

    # Act
    invalid_token_error = InvalidTokenError("A test reason.")
    unavailable_error = TokenVerificationUnavailableError("Another test reason.")

    # Assert
    assert (invalid_token_error.code, invalid_token_error.status) == (
        "invalid_token",
        401,
    )
    assert (unavailable_error.code, unavailable_error.status) == (
        "service_unavailable",
        503,
    )


def test_errors_keep_reason_out_of_client_text_when_raised() -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Act
    invalid_token_error = InvalidTokenError("A test reason.")
    unavailable_error = TokenVerificationUnavailableError("Another test reason.")

    # Assert: `detail` (sent to the client) and the error text are only the
    # title; the reason is kept apart.
    assert invalid_token_error.detail == "Invalid or expired token"
    assert str(invalid_token_error) == "Invalid or expired token"
    assert invalid_token_error.reason == "A test reason."
    assert unavailable_error.detail == "Service unavailable"
    assert str(unavailable_error) == "Service unavailable"
    assert unavailable_error.reason == "Another test reason."


async def test_verify_access_token_logs_reason_without_token_when_token_is_refused(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange: an expired token.
    clock.move_forward(timedelta(hours=2))
    verifier = _create_verifier(server, clock)
    access_token = _sign_token(_build_claims(), private_key)
    caplog.set_level(logging.INFO, logger="app.core.security")

    # Act
    await _expect_invalid_token(verifier, access_token)

    # Assert: exactly one INFO line with the reason, without the token.
    refused_records = [
        record for record in caplog.records if record.name == "app.core.security"
    ]
    assert [(record.levelno, record.getMessage()) for record in refused_records] == [
        (logging.INFO, "The access token was refused (The token has expired.)")
    ]
    assert access_token not in caplog.text


async def test_verify_access_token_logs_nothing_when_token_is_valid(
    private_key: ec.EllipticCurvePrivateKey,
    server: FakeJsonWebKeySetServer,
    clock: ManualClock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(TOKEN_VERIFICATION_STORY)

    # Arrange
    verifier = _create_verifier(server, clock)
    caplog.set_level(logging.INFO, logger="app.core.security")

    # Act
    await verifier.verify_access_token(_sign_token(_build_claims(), private_key))

    # Assert
    assert [
        record for record in caplog.records if record.name == "app.core.security"
    ] == []
