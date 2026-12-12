"""Test accounts: a fake login and its `users` row.

The tests share it, so a test account is stored in one place only
(MEMORY D-178).
"""

from uuid import UUID

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from tests.factories.users import build_user

LOGIN_PASSWORD = SecretStr("an-invented-long-passphrase-2026")


async def create_login_and_account_row(
    fake_authentication_adapter: FakeAuthenticationAdapter,
    test_database_engine: AsyncEngine,
    email: str,
    account_status: AccountStatus,
) -> UUID:
    """Create an unconfirmed login and a `users` row with the same id.

    The login first, as at registration; its id becomes the row id, as in
    production (ARCHITECTURE §7.8). The encrypted columns hold invented
    bytes: the resend and the password reset never decrypt them.

    Args:
        fake_authentication_adapter: The fake that gets the login.
        test_database_engine: The engine for the TestDB.
        email: The lowercase login email of the account.
        account_status: The status of the stored row.

    Returns:
        The id of the login and of the row.
    """
    user_id = await fake_authentication_adapter.create_unconfirmed_user(
        email, LOGIN_PASSWORD
    )
    user = build_user(id=user_id, email=email, account_status=account_status.value)
    async with create_session_factory(test_database_engine)() as database_session:
        database_session.add(user)
        await database_session.commit()
    return user_id
