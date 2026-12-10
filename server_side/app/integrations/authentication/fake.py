"""A fake authentication service in memory, for tests (ARCHITECTURE §8).

It calls no real service. It keeps users, codes and sent emails in plain
dictionaries and lists, so a test can read them. A test can also make it act
like a service that is down (`is_unavailable`) or refuse some passwords
(`rejected_passwords`).
"""

from dataclasses import dataclass
from uuid import UUID, uuid4

from pydantic import SecretStr

from app.integrations.authentication.base import (
    AuthenticationServiceUnavailableError,
    AuthenticationUserNotFoundError,
    EmailAlreadyRegisteredError,
    PasswordRejectedError,
    SessionRevocationScope,
    VerificationCodeInvalidError,
)


@dataclass
class FakeAuthenticationUser:
    """One user of the fake authentication service.

    Attributes:
        email: The login email.
        password: The current password.
        is_email_confirmed: `True` after the right signup code was entered.
        is_enabled: `False` while the user is disabled.
    """

    email: str
    password: SecretStr
    is_email_confirmed: bool
    is_enabled: bool


class FakeAuthenticationAdapter:
    """The fake authentication adapter. It has every method of the interface.

    Codes count up: the first code is `000001`, the next `000002`, and so on.
    So every resend gives a new code, and the old code stops working.

    Attributes:
        users: Every user by id.
        sent_signup_codes: The one valid signup code of each email. A used or
            expired code is removed.
        ended_signup_code_sessions: The email of every right code check. Each
            entry means: the session of that code check was ended (MEMORY
            D-173).
        sent_password_reset_emails: The email of every sent reset email.
        revoked_sessions: Every call of `revoke_sessions` as
            `(access token, scope)`, in order.
        rejected_passwords: Passwords that the fake refuses.
        is_unavailable: When `True`, every method raises
            `AuthenticationServiceUnavailableError`.
    """

    def __init__(self) -> None:
        self.users: dict[UUID, FakeAuthenticationUser] = {}
        self.sent_signup_codes: dict[str, str] = {}
        self.ended_signup_code_sessions: list[str] = []
        self.sent_password_reset_emails: list[str] = []
        self.revoked_sessions: list[tuple[str, SessionRevocationScope]] = []
        self.rejected_passwords: set[str] = set()
        self.is_unavailable = False
        self._next_code_number = 1

    async def create_unconfirmed_user(self, email: str, password: SecretStr) -> UUID:
        """Store a new unconfirmed user and send a signup code.

        Args:
            email: The login email of the new user.
            password: The password of the new user.

        Returns:
            The id of the new user.

        Raises:
            EmailAlreadyRegisteredError: A user with this email exists.
            PasswordRejectedError: The password is in `rejected_passwords`.
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        existing_user = self._find_user_by_email(email)
        if existing_user is not None:
            raise EmailAlreadyRegisteredError("A user with this email already exists.")
        if password.get_secret_value() in self.rejected_passwords:
            raise PasswordRejectedError("The password is rejected.")
        user_id = uuid4()
        self.users[user_id] = FakeAuthenticationUser(
            email=email,
            password=password,
            is_email_confirmed=False,
            is_enabled=True,
        )
        self._issue_signup_code(email)
        return user_id

    async def verify_signup_code(self, email: str, code: str) -> None:
        """Confirm the email when the code is the valid code of this email.

        A right code is used up, and the session of the code check is ended at
        once; the fake records this in `ended_signup_code_sessions`.

        Args:
            email: The login email of the user.
            code: The code from the email.

        Raises:
            VerificationCodeInvalidError: The code is wrong, expired or used.
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        if self.sent_signup_codes.get(email) != code:
            # One message for every case, without the email or the code.
            raise VerificationCodeInvalidError(
                "The verification code is wrong, expired or used."
            )
        del self.sent_signup_codes[email]
        # A valid code always belongs to a stored user.
        user = next(user for user in self.users.values() if user.email == email)
        user.is_email_confirmed = True
        self.ended_signup_code_sessions.append(email)

    async def resend_signup_code(self, email: str) -> None:
        """Send a new code to an unconfirmed user; otherwise do nothing.

        Args:
            email: The login email of the user.

        Raises:
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        user = self._find_user_by_email(email)
        if user is not None and not user.is_email_confirmed:
            self._issue_signup_code(email)

    async def send_password_reset_email(self, email: str) -> None:
        """Record a reset email when a user has this email; otherwise do nothing.

        Args:
            email: The login email of the user.

        Raises:
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        if self._find_user_by_email(email) is not None:
            self.sent_password_reset_emails.append(email)

    async def set_user_password(self, user_id: UUID, new_password: SecretStr) -> None:
        """Replace the password of a user.

        Args:
            user_id: The id of the user.
            new_password: The new password.

        Raises:
            PasswordRejectedError: The password is in `rejected_passwords`.
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        user = self._get_user_by_id(user_id)
        if new_password.get_secret_value() in self.rejected_passwords:
            raise PasswordRejectedError("The password is rejected.")
        user.password = new_password

    async def disable_user(self, user_id: UUID) -> None:
        """Mark a user as disabled.

        Args:
            user_id: The id of the user.

        Raises:
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        user = self._get_user_by_id(user_id)
        user.is_enabled = False

    async def enable_user(self, user_id: UUID) -> None:
        """Mark a user as enabled.

        Args:
            user_id: The id of the user.

        Raises:
            AuthenticationUserNotFoundError: No user has this id.
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        user = self._get_user_by_id(user_id)
        user.is_enabled = True

    async def revoke_sessions(
        self, access_token: SecretStr, scope: SessionRevocationScope
    ) -> None:
        """Record which sessions would end.

        Args:
            access_token: The access token of the user.
            scope: Which sessions end.

        Raises:
            AuthenticationServiceUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        self.revoked_sessions.append((access_token.get_secret_value(), scope))

    def expire_signup_code(self, email: str) -> None:
        """Make the valid signup code of an email expire. Only for tests.

        Args:
            email: The login email whose code expires.
        """
        self.sent_signup_codes.pop(email)

    def _raise_when_unavailable(self) -> None:
        # Every method starts here, so `is_unavailable` stops all of them.
        if self.is_unavailable:
            raise AuthenticationServiceUnavailableError(
                "The fake authentication service is unavailable."
            )

    def _issue_signup_code(self, email: str) -> None:
        # The new code replaces the old one, so only the newest code works.
        self.sent_signup_codes[email] = f"{self._next_code_number:06d}"
        self._next_code_number += 1

    def _find_user_by_email(self, email: str) -> FakeAuthenticationUser | None:
        for user in self.users.values():
            if user.email == email:
                return user
        return None

    def _get_user_by_id(self, user_id: UUID) -> FakeAuthenticationUser:
        user = self.users.get(user_id)
        if user is None:
            raise AuthenticationUserNotFoundError("No user has this id.")
        return user
