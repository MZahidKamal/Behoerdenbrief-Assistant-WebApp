"""Test signing keys, a fake Supabase key server and signed test tokens.

Each test makes its own EC P-256 key pair and signs its own tokens. The fake
key server (`httpx.MockTransport`) answers the key requests, so no real
secret and no network are used (RULES §10.2).
"""

import asyncio
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

# The key id of the test signing key in the fake key set.
TEST_KEY_ID = "test-key-1"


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


def create_test_signing_key() -> ec.EllipticCurvePrivateKey:
    """Make a new EC P-256 private key, only for one test.

    Returns:
        The private key.
    """
    return ec.generate_private_key(ec.SECP256R1())


def build_public_key_entry(
    private_key: ec.EllipticCurvePrivateKey, key_id: str
) -> dict[str, Any]:
    """Build the key set entry of the public part of a test key.

    Args:
        private_key: The test signing key.
        key_id: The `kid` of the entry.

    Returns:
        The entry, as Supabase writes it: with `kid`, `alg` ES256 and `use` sig.
    """
    key_entry = ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    key_entry.update({"kid": key_id, "alg": "ES256", "use": "sig"})
    return key_entry


def build_key_set(*key_entries: object) -> dict[str, Any]:
    """Build a key set answer from key entries.

    Args:
        *key_entries: The entries, in order.

    Returns:
        `{"keys": [...]}`.
    """
    return {"keys": list(key_entries)}


def sign_access_token(
    claims: dict[str, Any],
    private_key: ec.EllipticCurvePrivateKey,
    key_id: str = TEST_KEY_ID,
) -> str:
    """Sign test claims with ES256, as Supabase signs its access tokens.

    Args:
        claims: The token claims.
        private_key: The test signing key.
        key_id: The `kid` in the token header.

    Returns:
        The signed token.
    """
    return jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": key_id})
