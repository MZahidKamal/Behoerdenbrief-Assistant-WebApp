"""A fake authentication adapter whose `revoke_sessions` always fails.

Every other method works like `FakeAuthenticationAdapter`, so a test can set a
new password and then see what happens when the other sessions cannot be
ended (T-391).
"""

from pydantic import SecretStr

from app.integrations.authentication.base import (
    AuthenticationServiceUnavailableError,
    SessionRevocationScope,
)
from app.integrations.authentication.fake import FakeAuthenticationAdapter


class RevokeFailingAuthenticationAdapter(FakeAuthenticationAdapter):
    """The fake adapter, but ending sessions raises as if Supabase were down."""

    async def revoke_sessions(
        self, access_token: SecretStr, scope: SessionRevocationScope
    ) -> None:
        """Raise like the real adapter when Supabase cannot be reached.

        Args:
            access_token: The access token of the user; not used.
            scope: Which sessions end; not used.

        Raises:
            AuthenticationServiceUnavailableError: Always.
        """
        raise AuthenticationServiceUnavailableError(
            "Supabase Auth could not be reached."
        )
