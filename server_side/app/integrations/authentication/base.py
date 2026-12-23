"""The interface to the authentication service, with its errors and scopes.

Services never call Supabase Auth directly. They use `AuthenticationAdapter`.
The real adapter (Supabase, T-082) and the fake for tests (`fake.py`) both
have its methods, so a test can pass the fake (ARCHITECTURE §8, RULES §4.1).

No error type of the provider leaves an adapter: every adapter turns its
errors into the errors of this module (RULES §7). Error messages never hold an
email address, a password, a code or a token (RULES §8).

Login, logout, token refresh and TOTP stay in the browser (API_DESIGN §2.1);
this interface has only what the backend does itself.
"""

from enum import StrEnum
from typing import Protocol, runtime_checkable
from uuid import UUID

from pydantic import SecretStr

from app.core.exceptions import TemporaryError


class SessionRevocationScope(StrEnum):
    """Which sessions `revoke_sessions` ends (SECURITY §4.2)."""

    # Only the session of the given access token (T-393: the 30-day limit).
    CURRENT_SESSION = "current_session"
    # Every session of the user except this one (T-391: new password).
    OTHER_SESSIONS = "other_sessions"
    # Every session of the user, this one too (account deletion).
    ALL_SESSIONS = "all_sessions"


class AuthenticationAdapterError(Exception):
    """The base of every error that an authentication adapter raises."""


class AuthenticationServiceUnavailableError(AuthenticationAdapterError, TemporaryError):
    """The authentication service cannot be reached, is too slow or fails.

    It is temporary, so a background task runs its work again (RULES §7).
    """


class VerificationCodeInvalidError(AuthenticationAdapterError):
    """The verification code is wrong, expired or already used.

    There is one error for all three cases, so nobody can learn which case it
    was (API_DESIGN §4.2).
    """


class PasswordRejectedError(AuthenticationAdapterError):
    """The authentication service refuses the password (API_DESIGN §4.2)."""


class EmailAlreadyRegisteredError(AuthenticationAdapterError):
    """A user with this email already exists in the authentication service."""


class AuthenticationUserNotFoundError(AuthenticationAdapterError):
    """No user with this id exists in the authentication service."""


@runtime_checkable
class AuthenticationAdapter(Protocol):
    """What the backend needs from the authentication service.

    Every method can raise `AuthenticationServiceUnavailableError`.
    """

    async def create_unconfirmed_user(self, email: str, password: SecretStr) -> UUID:
        """Create a user with an unconfirmed email and send the signup code.

        The service sends the 6-digit code by email (MEMORY D-173).

        Args:
            email: The login email of the new user.
            password: The password of the new user.

        Returns:
            The id of the new user. The `users` row gets the same id.

        Raises:
            EmailAlreadyRegisteredError: A user with this email exists.
            PasswordRejectedError: The service refuses the password.
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...

    async def verify_signup_code(self, email: str, code: str) -> None:
        """Confirm the email of a new user with the signup code.

        A right code opens a session. The adapter ends that session at once and
        never returns or logs its tokens; the user logs in with the password
        later (MEMORY D-173).

        Args:
            email: The login email of the user.
            code: The 6-digit code from the email.

        Raises:
            VerificationCodeInvalidError: The code is wrong, expired or used.
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...

    async def resend_signup_code(self, email: str) -> None:
        """Send a new signup code. After this, only the new code works.

        Nothing is sent when no unconfirmed user has this email, and the caller
        cannot see the difference (API_DESIGN §4.2).

        Args:
            email: The login email of the user.

        Raises:
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...

    async def send_password_reset_email(self, email: str) -> None:
        """Send the password reset email.

        Nothing is sent when no user has this email, and the caller cannot see
        the difference (SECURITY §4.1).

        Args:
            email: The login email of the user.

        Raises:
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...

    async def set_user_password(self, user_id: UUID, new_password: SecretStr) -> None:
        """Set a new password for a user (MEMORY D-170).

        Args:
            user_id: The id of the user.
            new_password: The new password.

        Raises:
            PasswordRejectedError: The service refuses the password.
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...

    async def disable_user(self, user_id: UUID) -> None:
        """Disable a user, so the user cannot log in (account deletion).

        Args:
            user_id: The id of the user.

        Raises:
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...

    async def enable_user(self, user_id: UUID) -> None:
        """Enable a disabled user again (reactivation, ARCHITECTURE §7.8).

        Args:
            user_id: The id of the user.

        Raises:
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...

    async def revoke_sessions(
        self, access_token: SecretStr, scope: SessionRevocationScope
    ) -> None:
        """End sessions of the user that owns the access token (SECURITY §4.2).

        Args:
            access_token: A valid access token of the user.
            scope: Which sessions end.

        The Supabase adapter counts the answer `403` with `session_not_found`
        or `bad_jwt` as done and returns normally (MEMORY D-183).

        Raises:
            AuthenticationServiceUnavailableError: The service cannot be reached.
        """
        ...
