"""Check Supabase login tokens, the MFA level and the age of an admin session."""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final
from uuid import UUID

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256R1,
    EllipticCurvePublicKey,
)
from pydantic import HttpUrl

from app.core.date_and_time import Clock
from app.core.exceptions import AppException, CommonErrorCode

logger = logging.getLogger(__name__)

# The only signing algorithm of our access tokens: ECDSA with the P-256 curve
# (MEMORY D-053, K-04). Every other algorithm is refused, so a token with
# `none` or `HS256` in its header can never pass.
ACCESS_TOKEN_ALGORITHM: Final = "ES256"  # noqa: S105  (an algorithm name)

# Supabase writes these values into every user access token (T-071).
ACCESS_TOKEN_AUDIENCE: Final = "authenticated"  # noqa: S105  (a claim value)
ACCESS_TOKEN_ROLE: Final = "authenticated"  # noqa: S105  (a claim value)

# The path of the public keys below the Supabase URL (SECURITY §4.3).
JSON_WEB_KEY_SET_PATH: Final = "/auth/v1/.well-known/jwks.json"

# The keys are kept in memory for at most 10 minutes (SECURITY §4.3).
JSON_WEB_KEY_SET_CACHE_LIFETIME: Final = timedelta(minutes=10)

# The smallest time between two fetches that are not caused by the end of the
# cache lifetime: a token with an unknown key id, or a fetch after a failed
# one. So fake key ids or a Supabase outage cannot make us call Supabase on
# every request.
JSON_WEB_KEY_SET_FETCH_MINIMUM_INTERVAL: Final = timedelta(seconds=30)

# The longest wait for the key fetch, in seconds. There is no retry.
JSON_WEB_KEY_SET_FETCH_TIMEOUT_SECONDS: Final = 3.0

# The `amr` method of a password login (MEMORY D-172).
PASSWORD_AUTHENTICATION_METHOD: Final = "password"  # noqa: S105  (a method name)

# The `amr` method of an email code login. The password reset link gives an
# `otp` entry, not a `recovery` entry (T-391 hand test, MEMORY D-172).
EMAIL_OTP_AUTHENTICATION_METHOD: Final = "otp"

# A user session ends 30 days after its start. The start is the smallest `amr`
# time (SECURITY §4.2, MEMORY D-170, D-172). There is no setting for it: the
# value is fixed in the documents (MEMORY D-184).
USER_SESSION_LIFETIME: Final = timedelta(days=30)

# An admin session ends 8 hours after its start. The start is the smallest
# `amr` time, so a token refresh and the TOTP step do not extend it (SECURITY
# §4.2, MEMORY D-172). There is no setting for it: the value is fixed in the
# documents.
ADMIN_SESSION_LIFETIME: Final = timedelta(hours=8)

# A new password needs a login under 5 minutes old (API_DESIGN §2.4).
RECENT_LOGIN_LIFETIME: Final = timedelta(minutes=5)

# The start of Unix time. Timestamps in tokens count seconds from here.
_UNIX_TIME_START: Final = datetime(1970, 1, 1, tzinfo=UTC)

# The login challenge of RFC 6750 on both `401` answers, without extra
# parameters (API_DESIGN §3.3, MEMORY D-177).
BEARER_CHALLENGE_HEADERS: Final[Mapping[str, str]] = MappingProxyType(
    {"WWW-Authenticate": "Bearer"}
)


class AuthenticationRequiredError(AppException):
    """The request has no Bearer token (API_DESIGN §3.3).

    A missing `Authorization` header, another scheme than `Bearer`, or an
    empty token all raise this error (MEMORY D-177).
    """

    code = CommonErrorCode.AUTHENTICATION_REQUIRED
    status = 401
    title = "Authentication required"
    headers = BEARER_CHALLENGE_HEADERS


class InvalidTokenError(AppException):
    """The access token is missing parts, wrongly signed, expired or invalid.

    The client gets only the title as `detail`, so it never learns which
    check failed. The reason is kept in `reason` for the log and is never
    sent. Neither contains the token or a claim value (RULES §7).

    Args:
        reason: Which check failed, as a fixed English text.
    """

    code = CommonErrorCode.INVALID_TOKEN
    status = 401
    title = "Invalid or expired token"
    headers = BEARER_CHALLENGE_HEADERS

    def __init__(self, reason: str) -> None:
        super().__init__()
        self.reason = reason


class SessionExpiredError(AppException):
    """The login session of a user is 30 days old or older (SECURITY §4.2).

    The token itself is valid, but Supabase Free has no session time limit, so
    our backend ends the session (MEMORY D-170). The frontend logs the user out
    and leads to the login page (TASKS T-101). Like the other `401` answers,
    it sends the login challenge (MEMORY D-177).
    """

    code = CommonErrorCode.SESSION_EXPIRED
    status = 401
    title = "Session expired"
    headers = BEARER_CHALLENGE_HEADERS


class RecentLoginRequiredError(AppException):
    """The last login is 5 minutes old or older (API_DESIGN §2.4).

    The token is valid, but the action needs a fresh login: the password typed
    again, or the email code of the reset link. The frontend asks for it.
    """

    code = CommonErrorCode.RECENT_LOGIN_REQUIRED
    status = 403
    title = "Recent login required"


class TokenVerificationUnavailableError(AppException):
    """The public keys of Supabase could not be fetched.

    The token itself may be fine, so this is not `invalid_token`. Like
    `InvalidTokenError`, the client gets only the title as `detail`, and the
    reason stays in `reason`.

    Args:
        reason: Why the keys are not available, as a fixed English text.
    """

    code = CommonErrorCode.SERVICE_UNAVAILABLE
    status = 503
    title = "Service unavailable"

    def __init__(self, reason: str) -> None:
        super().__init__()
        self.reason = reason


class AccountDeletedError(AppException):
    """The account of the token is deleted or purged (API_DESIGN §2.2).

    The frontend logs out and offers reactivation (SCREENS S-07). A `403`
    has no login challenge, so there is no `WWW-Authenticate` header.
    """

    code = CommonErrorCode.ACCOUNT_DELETED
    status = 403
    title = "Account deleted"


class ProfileIncompleteError(AppException):
    """The endpoint needs an active user, but the profile is not complete.

    Only an account with the status `active` has a complete profile
    (API_DESIGN §2.2). A `403` has no login challenge, so there is no
    `WWW-Authenticate` header.
    """

    code = CommonErrorCode.PROFILE_INCOMPLETE
    status = 403
    title = "Profile incomplete"


class AccountReadOnlyError(AppException):
    """The endpoint needs a plan user, but the account is read-only.

    A read-only account has no `trialing` or `active` subscription. It can
    still see its data, but it cannot use the AI (API_DESIGN §2.2, PRD B-09).
    Nothing raises this error yet; the subscription check comes later
    (TASKS T-206). A `403` has no login challenge, so there is no
    `WWW-Authenticate` header.
    """

    code = CommonErrorCode.ACCOUNT_READ_ONLY
    status = 403
    title = "Account is read-only"


class ForbiddenError(AppException):
    """The endpoint is only for admins, and the account is not an admin.

    The role comes from `users.role`, never from the token (SECURITY §4.3).
    A `403` has no login challenge, so there is no `WWW-Authenticate` header.
    """

    code = CommonErrorCode.FORBIDDEN
    status = 403
    title = "Forbidden"


class MfaRequiredError(AppException):
    """The session is not `aal2`, but this request needs the 2FA step.

    Either the user has 2FA and did not enter the code, or the endpoint is
    only for admins (API_DESIGN §2.2). A `403` has no login challenge, so
    there is no `WWW-Authenticate` header.
    """

    code = CommonErrorCode.MFA_REQUIRED
    status = 403
    title = "Two-factor authentication required"


class AdminSessionExpiredError(AppException):
    """The admin session started 8 hours ago or earlier (SECURITY §4.2).

    The admin must log in again with 2FA. The session is not ended, because
    it is still a valid user session. A `403` has no login challenge, so
    there is no `WWW-Authenticate` header.
    """

    code = CommonErrorCode.ADMIN_SESSION_EXPIRED
    status = 403
    title = "Admin session expired"


class MfaLevel(StrEnum):
    """The MFA level of a session, from the `aal` claim (MEMORY D-172)."""

    SINGLE_FACTOR = "aal1"
    TWO_FACTOR = "aal2"


@dataclass(frozen=True)
class AuthenticationMethod:
    """One entry of the `amr` claim: how and when the user logged in.

    Attributes:
        method: The login method, for example `password`, `totp` or `otp`.
        authenticated_at: When this login step happened (UTC).
    """

    method: str
    authenticated_at: datetime


@dataclass(frozen=True)
class VerifiedAccessToken:
    """The checked content of a Supabase access token.

    Attributes:
        user_id: The Supabase user id (`sub`).
        session_id: The Supabase session id (`session_id`).
        mfa_level: The MFA level (`aal`).
        authentication_methods: All entries of `amr`, in token order.
        session_started_at: The smallest `amr` time: the session start, for
            the 30-day user limit and the 8-hour admin limit (MEMORY D-172).
        password_authenticated_at: The time of the `password` entry, for the
            5-minute recent login, or `None` when there is no such entry
            (MEMORY D-172).
        expires_at: When the token expires (`exp`, UTC).
    """

    user_id: UUID
    session_id: UUID
    mfa_level: MfaLevel
    authentication_methods: tuple[AuthenticationMethod, ...]
    session_started_at: datetime
    password_authenticated_at: datetime | None
    expires_at: datetime


def build_json_web_key_set_url(supabase_url: HttpUrl) -> str:
    """Build the address of the Supabase public keys (SECURITY §4.3).

    Args:
        supabase_url: The Supabase project URL, without a path.

    Returns:
        For example `http://127.0.0.1:54321/auth/v1/.well-known/jwks.json`.
    """
    return str(supabase_url).rstrip("/") + JSON_WEB_KEY_SET_PATH


class SupabaseJsonWebKeySetCache:
    """Fetch the Supabase public keys and keep them for at most 10 minutes.

    The keys are fetched with an async HTTP client, so the event loop is never
    blocked (RULES §4.3). One lock makes many requests at the same moment
    cause only one fetch.

    Args:
        json_web_key_set_url: The address of the public keys.
        clock: Tells the current time (RULES §10.2).
        http_transport: Only for tests: a fake transport, so no network is
            used. `None` uses the real network.
    """

    def __init__(
        self,
        json_web_key_set_url: str,
        clock: Clock,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._json_web_key_set_url = json_web_key_set_url
        self._clock = clock
        self._http_transport = http_transport
        self._lock = asyncio.Lock()
        self._keys_by_key_id: dict[str, jwt.PyJWK] = {}
        self._fetched_at: datetime | None = None
        self._last_fetch_started_at: datetime | None = None

    async def get_signing_key(self, key_id: str) -> jwt.PyJWK:
        """Return the public key with this key id.

        Args:
            key_id: The `kid` from the token header.

        Returns:
            The public key.

        Raises:
            InvalidTokenError: No public key has this key id, also after a new
                fetch.
            TokenVerificationUnavailableError: The keys could not be fetched.
        """
        async with self._lock:
            now = self._clock.now()
            if not self._keys_are_fresh(now):
                # Old keys are never used after their 10 minutes: this branch
                # always ends with new keys or with `503`, also when the next
                # fetch fails (SECURITY §4.3).
                if self._fetch_started_recently(now):
                    raise TokenVerificationUnavailableError(
                        "The public keys for the token check are not available."
                    )
                await self._fetch_keys(now)
            elif key_id not in self._keys_by_key_id and not (
                self._fetch_started_recently(now)
            ):
                # Supabase may have a new key: fetch once more.
                await self._fetch_keys(now)
            signing_key = self._keys_by_key_id.get(key_id)

        if signing_key is None:
            raise InvalidTokenError("The token was signed with an unknown key.")
        return signing_key

    def _keys_are_fresh(self, now: datetime) -> bool:
        return (
            self._fetched_at is not None
            and now < self._fetched_at + JSON_WEB_KEY_SET_CACHE_LIFETIME
        )

    def _fetch_started_recently(self, now: datetime) -> bool:
        return (
            self._last_fetch_started_at is not None
            and now
            < self._last_fetch_started_at + JSON_WEB_KEY_SET_FETCH_MINIMUM_INTERVAL
        )

    async def _fetch_keys(self, now: datetime) -> None:
        self._last_fetch_started_at = now
        try:
            async with httpx.AsyncClient(
                transport=self._http_transport,
                timeout=JSON_WEB_KEY_SET_FETCH_TIMEOUT_SECONDS,
            ) as http_client:
                response = await http_client.get(self._json_web_key_set_url)
            response.raise_for_status()
            json_web_key_set = response.json()
        except (httpx.HTTPError, ValueError) as error:
            # Only the error type is logged: no address, no answer.
            logger.warning(
                "The Supabase public keys could not be fetched (%s)",
                type(error).__name__,
            )
            raise TokenVerificationUnavailableError(
                "The public keys for the token check could not be fetched."
            ) from error

        keys_by_key_id = _read_usable_signing_keys(json_web_key_set)
        if not keys_by_key_id:
            logger.warning("The Supabase key set has no usable public key")
            raise TokenVerificationUnavailableError(
                "The public keys for the token check could not be fetched."
            )

        self._keys_by_key_id = keys_by_key_id
        self._fetched_at = now


class SupabaseAccessTokenVerifier:
    """Check a Supabase access token and read its claims (SECURITY §4.3).

    Checks: the signature with the Supabase public keys (ES256 only), the
    audience, the issuer, the expiry with the injected clock, and the claims
    `role`, `is_anonymous`, `aal`, `sub`, `session_id` and `amr` (MEMORY
    D-172).

    Args:
        json_web_key_set_cache: Gives the public keys.
        issuer: The exact expected `iss` value (`SUPABASE_JWT_ISSUER`).
        clock: Tells the current time for the expiry check (RULES §10.2).
    """

    def __init__(
        self,
        json_web_key_set_cache: SupabaseJsonWebKeySetCache,
        issuer: str,
        clock: Clock,
    ) -> None:
        self._json_web_key_set_cache = json_web_key_set_cache
        self._issuer = issuer
        self._clock = clock

    async def verify_access_token(self, access_token: str) -> VerifiedAccessToken:
        """Check an access token and return its content.

        Args:
            access_token: The token from the `Authorization: Bearer` header.

        Returns:
            The checked content.

        Raises:
            InvalidTokenError: The token is invalid or expired.
            TokenVerificationUnavailableError: The public keys could not be
                fetched.
        """
        try:
            return await self._verify_access_token(access_token)
        except InvalidTokenError as error:
            # Only the fixed reason text is logged, never the token or a
            # claim value (RULES §8).
            logger.info("The access token was refused (%s)", error.reason)
            raise

    async def _verify_access_token(self, access_token: str) -> VerifiedAccessToken:
        # The header is read before the signature check, only to choose the
        # key. Nothing in it is trusted until the signature is checked.
        try:
            header = jwt.get_unverified_header(access_token)
        except jwt.PyJWTError as error:
            raise InvalidTokenError("The token is not a valid JWT.") from error

        if header.get("alg") != ACCESS_TOKEN_ALGORITHM:
            raise InvalidTokenError("The token uses an algorithm that is not allowed.")
        key_id = header.get("kid")
        if not isinstance(key_id, str) or not key_id:
            raise InvalidTokenError("The token header has no key id.")

        signing_key = await self._json_web_key_set_cache.get_signing_key(key_id)

        # PyJWT checks the signature, the audience and the issuer. Its own
        # time checks are off, because they use the system time and not the
        # injected clock; the expiry is checked below.
        try:
            claims = jwt.decode(
                access_token,
                key=signing_key,
                algorithms=[ACCESS_TOKEN_ALGORITHM],
                audience=ACCESS_TOKEN_AUDIENCE,
                issuer=self._issuer,
                options={
                    "verify_signature": True,
                    "verify_aud": True,
                    "verify_iss": True,
                    "verify_exp": False,
                    "verify_iat": False,
                    "verify_nbf": False,
                    "require": ["exp", "sub", "aud", "iss"],
                },
            )
        except jwt.PyJWTError as error:
            raise InvalidTokenError("The token is not valid.") from error

        return self._read_checked_claims(claims)

    def _read_checked_claims(self, claims: Mapping[str, Any]) -> VerifiedAccessToken:
        # 0 seconds leeway: the token is expired from the second `exp` on.
        expires_at = _convert_timestamp(claims.get("exp"))
        if self._clock.now() >= expires_at:
            raise InvalidTokenError("The token has expired.")

        # Other Supabase roles (for example `anon` or `service_role`) are not
        # user logins. The app role comes from `users.role` (SECURITY §4.3).
        if claims.get("role") != ACCESS_TOKEN_ROLE:
            raise InvalidTokenError("The token role is not allowed.")

        # Anonymous Supabase users also have the role `authenticated`.
        if claims.get("is_anonymous") is not False:
            raise InvalidTokenError("Anonymous tokens are not allowed.")

        mfa_level = _read_mfa_level(claims.get("aal"))
        user_id = _read_uuid(claims.get("sub"))
        session_id = _read_uuid(claims.get("session_id"))
        authentication_methods = _read_authentication_methods(claims.get("amr"))

        # The session start is the smallest `amr` time (MEMORY D-172).
        session_started_at = min(
            authentication_method.authenticated_at
            for authentication_method in authentication_methods
        )

        # The recent login uses only the `password` entry (MEMORY D-172). Two
        # `password` entries are refused, so no time has to be guessed.
        password_times = [
            authentication_method.authenticated_at
            for authentication_method in authentication_methods
            if authentication_method.method == PASSWORD_AUTHENTICATION_METHOD
        ]
        if len(password_times) > 1:
            raise InvalidTokenError("The token has more than one password entry.")
        password_authenticated_at = password_times[0] if password_times else None

        return VerifiedAccessToken(
            user_id=user_id,
            session_id=session_id,
            mfa_level=mfa_level,
            authentication_methods=authentication_methods,
            session_started_at=session_started_at,
            password_authenticated_at=password_authenticated_at,
            expires_at=expires_at,
        )


def _read_usable_signing_keys(json_web_key_set: object) -> dict[str, jwt.PyJWK]:
    # Keep only public P-256 keys for ES256 signatures. Every other entry is
    # skipped, so it can never check a token.
    if not isinstance(json_web_key_set, dict):
        return {}
    key_entries = json_web_key_set.get("keys")
    if not isinstance(key_entries, list):
        return {}

    keys_by_key_id: dict[str, jwt.PyJWK] = {}
    for key_entry in key_entries:
        if not isinstance(key_entry, dict):
            continue
        key_id = key_entry.get("kid")
        if not isinstance(key_id, str) or not key_id:
            continue
        if key_entry.get("kty") != "EC" or key_entry.get("crv") != "P-256":
            continue
        # `alg` and `use` are optional in a key; when they are there, they
        # must fit.
        if key_entry.get("alg", ACCESS_TOKEN_ALGORITHM) != ACCESS_TOKEN_ALGORITHM:
            continue
        if key_entry.get("use", "sig") != "sig":
            continue
        try:
            signing_key = jwt.PyJWK(key_entry, algorithm=ACCESS_TOKEN_ALGORITHM)
        except jwt.PyJWTError, ValueError:
            continue
        # A private key or another curve must never be used.
        public_key = signing_key.key
        if not isinstance(public_key, EllipticCurvePublicKey) or not isinstance(
            public_key.curve, SECP256R1
        ):
            continue
        keys_by_key_id[key_id] = signing_key
    return keys_by_key_id


def _convert_timestamp(value: object) -> datetime:
    # A timestamp must be a whole number. `True` and `False` are numbers in
    # Python, so they are refused on their own.
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidTokenError("A token time is not a whole number.")
    try:
        return _UNIX_TIME_START + timedelta(seconds=value)
    except OverflowError as error:
        raise InvalidTokenError("A token time is out of range.") from error


def _read_mfa_level(value: object) -> MfaLevel:
    if not isinstance(value, str):
        raise InvalidTokenError("The token MFA level is not valid.")
    try:
        return MfaLevel(value)
    except ValueError as error:
        raise InvalidTokenError("The token MFA level is not valid.") from error


def _read_uuid(value: object) -> UUID:
    # Only the normal lower-case form with hyphens, as Supabase writes it.
    if not isinstance(value, str):
        raise InvalidTokenError("A token id is not a UUID.")
    try:
        parsed_uuid = UUID(value)
    except ValueError as error:
        raise InvalidTokenError("A token id is not a UUID.") from error
    if str(parsed_uuid) != value:
        raise InvalidTokenError("A token id is not a UUID.")
    return parsed_uuid


def _read_authentication_methods(
    value: object,
) -> tuple[AuthenticationMethod, ...]:
    # `amr` is a list of `{method, timestamp}` entries (MEMORY K-04). Unknown
    # method names are allowed, because Supabase can add methods.
    if not isinstance(value, list) or not value:
        raise InvalidTokenError("The token login methods are not valid.")

    authentication_methods: list[AuthenticationMethod] = []
    for entry in value:
        if not isinstance(entry, dict):
            raise InvalidTokenError("The token login methods are not valid.")
        method = entry.get("method")
        if not isinstance(method, str) or not method:
            raise InvalidTokenError("The token login methods are not valid.")
        authentication_methods.append(
            AuthenticationMethod(
                method=method,
                authenticated_at=_convert_timestamp(entry.get("timestamp")),
            )
        )
    return tuple(authentication_methods)
