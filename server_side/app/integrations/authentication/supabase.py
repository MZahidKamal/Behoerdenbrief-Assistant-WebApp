"""The real authentication adapter: Supabase Auth over HTTP (ARCHITECTURE §8).

Public calls (sign-up, code check, new code, reset email, logout) send the
publishable key. Admin calls (`/auth/v1/admin/...`) send the secret key, only
in the `apikey` header; the T-082 probe showed that this header alone is
enough (MEMORY D-052, D-183).

Every request opens its own `httpx.AsyncClient` with a 10-second timeout and
no retry: a sign-up must never run twice. No httpx or Supabase error type
leaves this module (RULES §7). Log lines hold only the operation name, the
status, the Supabase error code or the error type, never an email address, a
password, a code, a key or a token (RULES §8).
"""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from types import MappingProxyType
from typing import Final
from uuid import UUID

import httpx
from pydantic import SecretStr

from app.integrations.authentication.base import (
    AuthenticationServiceUnavailableError,
    AuthenticationUserNotFoundError,
    EmailAlreadyRegisteredError,
    PasswordRejectedError,
    SessionRevocationScope,
    VerificationCodeInvalidError,
)

logger = logging.getLogger(__name__)

# The paths of Supabase Auth below the Supabase URL.
SIGNUP_PATH: Final = "/auth/v1/signup"
VERIFY_PATH: Final = "/auth/v1/verify"
RESEND_PATH: Final = "/auth/v1/resend"
RECOVER_PATH: Final = "/auth/v1/recover"
LOGOUT_PATH: Final = "/auth/v1/logout"
ADMIN_USERS_PATH: Final = "/auth/v1/admin/users"

# The longest wait for one answer, in seconds. Supabase sends the sign-up
# email during the sign-up call, so this call can be slow (MEMORY D-183).
SUPABASE_AUTHENTICATION_TIMEOUT_SECONDS: Final = 10.0

# A ban of about 100 years disables a user; "none" ends the ban (T-082 probe
# P17, P19, P20).
PERMANENT_BAN_DURATION: Final = "876000h"
NO_BAN_DURATION: Final = "none"

# The `error_code` values of Supabase Auth that the adapter reads (T-082 probe).
EMAIL_ALREADY_REGISTERED_ERROR_CODES: Final = frozenset(
    {"email_exists", "user_already_exists"}
)
WEAK_PASSWORD_ERROR_CODE: Final = "weak_password"  # noqa: S105  (an error code)
VERIFICATION_CODE_INVALID_ERROR_CODE: Final = "otp_expired"
USER_NOT_FOUND_ERROR_CODE: Final = "user_not_found"
# A logout that Supabase refuses with one of these codes has nothing left to
# end: the session is already gone, or the token is refused (probe P07, P08).
SESSION_ALREADY_ENDED_ERROR_CODES: Final = frozenset({"session_not_found", "bad_jwt"})

# The `scope` of `POST /auth/v1/logout` for each revocation scope.
LOGOUT_SCOPES: Final[Mapping[SessionRevocationScope, str]] = MappingProxyType(
    {
        SessionRevocationScope.CURRENT_SESSION: "local",
        SessionRevocationScope.OTHER_SESSIONS: "others",
        SessionRevocationScope.ALL_SESSIONS: "global",
    }
)


def _read_error_code(response: httpx.Response) -> str | None:
    # Supabase answers errors as {"code": ..., "error_code": ..., "msg": ...}.
    try:
        error_code = response.json().get("error_code")
    except ValueError, AttributeError:
        return None
    return error_code if isinstance(error_code, str) else None


def _raise_for_unexpected_status(response: httpx.Response, operation_name: str) -> None:
    if response.is_success:
        return
    # Never the answer text: it can hold an email address.
    logger.warning(
        "Supabase Auth gave an unexpected answer (%s, %s, %s)",
        operation_name,
        response.status_code,
        _read_error_code(response),
    )
    raise AuthenticationServiceUnavailableError(
        "Supabase Auth gave an unexpected answer."
    )


def _email_was_rate_limited(response: httpx.Response, operation_name: str) -> bool:
    if response.status_code != HTTPStatus.TOO_MANY_REQUESTS:
        return False
    # Supabase sends at most one email per address in a short time (probe P13,
    # P15). No new email goes out, and the last code or link still works, so
    # the caller sees no difference (API_DESIGN §4.2, MEMORY D-183).
    logger.info("Supabase Auth sent no new email for now (%s)", operation_name)
    return True


def _read_session_access_token(response: httpx.Response) -> SecretStr:
    try:
        return SecretStr(response.json()["access_token"])
    except (ValueError, KeyError, TypeError) as error:
        raise AuthenticationServiceUnavailableError(
            "Supabase Auth sent an unexpected answer to the code check."
        ) from error


class SupabaseAuthenticationAdapter:
    """The authentication adapter for Supabase Auth (ARCHITECTURE §8).

    It has every method of `AuthenticationAdapter`.

    Args:
        supabase_url: The Supabase address, for example `http://127.0.0.1:54321`.
        publishable_key: The publishable key for the public calls.
        secret_key: The secret key for the admin calls.
        http_transport: Only for tests: a fake transport, so no network is
            used. `None` uses the real network.
    """

    def __init__(
        self,
        supabase_url: str,
        publishable_key: SecretStr,
        secret_key: SecretStr,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # The settings keep the URL with a final "/"; the paths add their own.
        self._supabase_url = supabase_url.rstrip("/")
        self._publishable_key = publishable_key
        self._secret_key = secret_key
        self._http_transport = http_transport

    async def create_unconfirmed_user(self, email: str, password: SecretStr) -> UUID:
        """Create a user with an unconfirmed email; Supabase sends the code.

        Args:
            email: The login email of the new user.
            password: The password of the new user.

        Returns:
            The id of the new user.

        Raises:
            EmailAlreadyRegisteredError: A user with this email exists.
            PasswordRejectedError: Supabase refuses the password.
            AuthenticationServiceUnavailableError: Supabase cannot be reached,
                limits the emails (`429`) or gives an unexpected answer.
        """
        response = await self._send_request(
            "POST",
            SIGNUP_PATH,
            "create_unconfirmed_user",
            headers=self._public_headers(),
            json={"email": email, "password": password.get_secret_value()},
        )
        error_code = _read_error_code(response)
        if response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY:
            if error_code in EMAIL_ALREADY_REGISTERED_ERROR_CODES:
                raise EmailAlreadyRegisteredError(
                    "A user with this email already exists."
                )
            if error_code == WEAK_PASSWORD_ERROR_CODE:
                raise PasswordRejectedError("Supabase Auth refused the password.")
        _raise_for_unexpected_status(response, "create_unconfirmed_user")
        try:
            user_body = response.json()
            # Supabase can hide an existing confirmed email as a user without
            # identities (supabase-js `signUp` docs). Not seen locally: there
            # it answered `422 user_already_exists` (T-082 probe P09).
            if user_body["identities"] == []:
                raise EmailAlreadyRegisteredError(
                    "A user with this email already exists."
                )
            return UUID(user_body["id"])
        except (ValueError, KeyError, TypeError) as error:
            raise AuthenticationServiceUnavailableError(
                "Supabase Auth sent an unexpected sign-up answer."
            ) from error

    async def verify_signup_code(self, email: str, code: str) -> None:
        """Confirm the email with the signup code and end the returned session.

        The tokens of the returned session never leave this method and are
        never logged (MEMORY D-173).

        Args:
            email: The login email of the user.
            code: The 6-digit code from the email.

        Raises:
            VerificationCodeInvalidError: The code is wrong, expired or used.
            AuthenticationServiceUnavailableError: Supabase cannot be reached
                or gives an unexpected answer to the code check.
        """
        response = await self._send_request(
            "POST",
            VERIFY_PATH,
            "verify_signup_code",
            headers=self._public_headers(),
            json={"type": "signup", "email": email, "token": code},
        )
        if (
            response.status_code == HTTPStatus.FORBIDDEN
            and _read_error_code(response) == VERIFICATION_CODE_INVALID_ERROR_CODE
        ):
            # One message for every case, without the email or the code.
            raise VerificationCodeInvalidError(
                "The verification code is wrong, expired or used."
            )
        _raise_for_unexpected_status(response, "verify_signup_code")
        access_token = _read_session_access_token(response)
        try:
            await self._end_signup_code_session(access_token)
        except AuthenticationServiceUnavailableError as error:
            # The email is already confirmed. An error here would leave our
            # status at `registered` with a used code, and the user would be
            # stuck. The tokens never left this method (MEMORY D-183).
            logger.warning(
                "The session of a signup code check could not be ended (%s)",
                type(error).__name__,
            )

    async def resend_signup_code(self, email: str) -> None:
        """Ask Supabase to send a new signup code.

        Supabase answers the same for a confirmed or unknown email (probe
        P10, P11), so the caller cannot see the difference.

        Args:
            email: The login email of the user.

        Raises:
            AuthenticationServiceUnavailableError: Supabase cannot be reached
                or gives an unexpected answer.
        """
        response = await self._send_request(
            "POST",
            RESEND_PATH,
            "resend_signup_code",
            headers=self._public_headers(),
            json={"type": "signup", "email": email},
        )
        if _email_was_rate_limited(response, "resend_signup_code"):
            return
        _raise_for_unexpected_status(response, "resend_signup_code")

    async def send_password_reset_email(self, email: str) -> None:
        """Ask Supabase to send the password reset email.

        Supabase answers the same for an unknown email (probe P16). The link
        target is Supabase's Site URL; T-102 decides the link.

        Args:
            email: The login email of the user.

        Raises:
            AuthenticationServiceUnavailableError: Supabase cannot be reached
                or gives an unexpected answer.
        """
        response = await self._send_request(
            "POST",
            RECOVER_PATH,
            "send_password_reset_email",
            headers=self._public_headers(),
            json={"email": email},
        )
        if _email_was_rate_limited(response, "send_password_reset_email"):
            return
        _raise_for_unexpected_status(response, "send_password_reset_email")

    async def set_user_password(self, user_id: UUID, new_password: SecretStr) -> None:
        """Set a new password with the admin API (MEMORY D-170).

        Args:
            user_id: The id of the user.
            new_password: The new password.

        Raises:
            PasswordRejectedError: Supabase refuses the password.
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: Supabase cannot be reached
                or gives an unexpected answer.
        """
        response = await self._update_user(
            user_id,
            {"password": new_password.get_secret_value()},
            "set_user_password",
        )
        if (
            response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
            and _read_error_code(response) == WEAK_PASSWORD_ERROR_CODE
        ):
            raise PasswordRejectedError("Supabase Auth refused the new password.")
        _raise_for_unexpected_status(response, "set_user_password")

    async def disable_user(self, user_id: UUID) -> None:
        """Ban the user for about 100 years, so the user cannot log in.

        Args:
            user_id: The id of the user.

        Raises:
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: Supabase cannot be reached
                or gives an unexpected answer.
        """
        response = await self._update_user(
            user_id, {"ban_duration": PERMANENT_BAN_DURATION}, "disable_user"
        )
        _raise_for_unexpected_status(response, "disable_user")

    async def enable_user(self, user_id: UUID) -> None:
        """End the ban of a user.

        Args:
            user_id: The id of the user.

        Raises:
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: Supabase cannot be reached
                or gives an unexpected answer.
        """
        response = await self._update_user(
            user_id, {"ban_duration": NO_BAN_DURATION}, "enable_user"
        )
        _raise_for_unexpected_status(response, "enable_user")

    async def revoke_sessions(
        self, access_token: SecretStr, scope: SessionRevocationScope
    ) -> None:
        """End sessions of the user that owns the access token (SECURITY §4.2).

        A `403` with `session_not_found` or `bad_jwt` counts as done: there is
        no session left to end (probe P07, P08, MEMORY D-183).

        Args:
            access_token: The access token of the user.
            scope: Which sessions end.

        Raises:
            AuthenticationServiceUnavailableError: Supabase cannot be reached
                or gives another unexpected answer.
        """
        response = await self._send_logout(
            access_token, LOGOUT_SCOPES[scope], "revoke_sessions"
        )
        error_code = _read_error_code(response)
        if (
            response.status_code == HTTPStatus.FORBIDDEN
            and error_code in SESSION_ALREADY_ENDED_ERROR_CODES
        ):
            logger.info("There was no session left to end (%s)", error_code)
            return
        _raise_for_unexpected_status(response, "revoke_sessions")

    async def _end_signup_code_session(self, access_token: SecretStr) -> None:
        response = await self._send_logout(
            access_token, "local", "end_signup_code_session"
        )
        _raise_for_unexpected_status(response, "end_signup_code_session")

    async def _send_logout(
        self, access_token: SecretStr, logout_scope: str, operation_name: str
    ) -> httpx.Response:
        return await self._send_request(
            "POST",
            LOGOUT_PATH,
            operation_name,
            headers={
                **self._public_headers(),
                "Authorization": f"Bearer {access_token.get_secret_value()}",
            },
            params={"scope": logout_scope},
        )

    async def _update_user(
        self, user_id: UUID, changes: dict[str, str], operation_name: str
    ) -> httpx.Response:
        response = await self._send_request(
            "PUT",
            f"{ADMIN_USERS_PATH}/{user_id}",
            operation_name,
            headers=self._admin_headers(),
            json=changes,
        )
        if (
            response.status_code == HTTPStatus.NOT_FOUND
            and _read_error_code(response) == USER_NOT_FOUND_ERROR_CODE
        ):
            raise AuthenticationUserNotFoundError("No Supabase Auth user has this id.")
        return response

    def _public_headers(self) -> dict[str, str]:
        return {"apikey": self._publishable_key.get_secret_value()}

    def _admin_headers(self) -> dict[str, str]:
        # Only `apikey`: the probe showed that a Bearer header adds nothing
        # and that Bearer alone is refused (P17, P18, P28).
        return {"apikey": self._secret_key.get_secret_value()}

    async def _send_request(
        self,
        method: str,
        path: str,
        operation_name: str,
        *,
        headers: dict[str, str],
        json: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            async with httpx.AsyncClient(
                base_url=self._supabase_url,
                transport=self._http_transport,
                timeout=SUPABASE_AUTHENTICATION_TIMEOUT_SECONDS,
            ) as http_client:
                return await http_client.request(
                    method, path, headers=headers, json=json, params=params
                )
        except httpx.HTTPError as error:
            # Only the error type: an error text can hold the address.
            logger.warning(
                "Supabase Auth could not be reached (%s, %s)",
                operation_name,
                type(error).__name__,
            )
            raise AuthenticationServiceUnavailableError(
                "Supabase Auth could not be reached."
            ) from error
