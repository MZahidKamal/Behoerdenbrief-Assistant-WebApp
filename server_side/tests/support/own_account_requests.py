"""Shared helpers for the `/api/v1/me` API tests (T-091, T-092).

Moved from `tests/api/test_me_own_account.py`, so there is one copy
(MEMORY D-178). Every name, email and address is invented.
"""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.users.constants import AccountStatus, UserRole
from app.features.users.repository import UserIdentity
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    sign_token_with_authentications,
)
from tests.support.encrypted_account_rows import (
    FIRST_ADDRESS,
    FIRST_IDENTITY,
    TEST_ENCRYPTION_KEYS,
    build_user_with_encrypted_values,
)

OWN_ACCOUNT_ROUTE_PATH = "/api/v1/me"
ONE_MINUTE = timedelta(minutes=1)
REMINDER_DAYS_BEFORE_DEADLINE = (7, 3, 1)

# Written out, so a field that the app adds or loses fails the test.
DOCUMENTED_OWN_ACCOUNT_FIELDS = {
    "id",
    "customer_number",
    "email",
    "first_name",
    "last_name",
    "date_of_birth",
    "address",
    "account_status",
    "role",
    "is_profile_complete",
    "is_read_only",
    "notification_settings",
    "created_at",
}


async def save_encrypted_user(
    test_database_engine: AsyncEngine,
    account_status: AccountStatus,
    email: str,
    *,
    with_address: bool,
    identity: UserIdentity = FIRST_IDENTITY,
    identity_hash: str | None = None,
    profile_completed_at: datetime | None = None,
) -> UUID:
    """Save an account whose identity and address are really encrypted.

    Args:
        test_database_engine: The engine of the TestDB.
        account_status: The status of the account.
        email: The login email.
        with_address: `True` saves `FIRST_ADDRESS`; `False` saves none.
        identity: The plain identity to encrypt.
        identity_hash: The hash to store; `None` leaves the row's value unchanged.
        profile_completed_at: The completion time to store; `None` stores none.

    Returns:
        The id of the saved account.
    """
    # Real encrypted values, so the route can decrypt them with the test keys.
    user = build_user_with_encrypted_values(
        identity, FIRST_ADDRESS if with_address else None
    )
    if identity_hash is not None:
        user.identity_hash = identity_hash
    user.account_status = account_status.value
    user.email = email
    user.profile_completed_at = profile_completed_at
    user.role = UserRole.USER.value
    user.reminder_email_enabled = True
    user.reminder_push_enabled = False
    user.reminder_days_before_deadline = list(REMINDER_DAYS_BEFORE_DEADLINE)
    user_id = user.id
    async with create_session_factory(test_database_engine)() as database_session:
        database_session.add(user)
        await database_session.commit()
    return user_id


async def save_encrypted_user_for_application(
    application: FastAPI,
    test_database_engine: AsyncEngine,
    account_status: AccountStatus,
    email_prefix: str,
) -> UUID:
    """Give the app the test keys and save an encrypted account.

    An active account gets `FIRST_ADDRESS`; any other status gets none.

    Args:
        application: The app under test; it gets `TEST_ENCRYPTION_KEYS`.
        test_database_engine: The engine of the TestDB.
        account_status: The status of the account.
        email_prefix: The start of the invented login email.

    Returns:
        The id of the saved account.
    """
    # The app gets the keys that encrypt the rows of these tests.
    application.state.encryption_keys = TEST_ENCRYPTION_KEYS
    return await save_encrypted_user(
        test_database_engine,
        account_status,
        f"{email_prefix}-{uuid4().hex}@example.test",
        with_address=account_status == AccountStatus.ACTIVE,
    )


def build_fresh_login_header(
    signing_key: ec.EllipticCurvePrivateKey, user_id: UUID
) -> dict[str, str]:
    """Build the `Authorization` header of a password login before `NOW`.

    The login is one minute before `NOW`, as in the T-091 tests.

    Args:
        signing_key: Signs the access token.
        user_id: The account of the token.

    Returns:
        The header, ready for an HTTP request.
    """
    access_token = sign_token_with_authentications(
        user_id, signing_key, [("password", NOW - ONE_MINUTE)]
    )
    return build_bearer_header(access_token)


async def request_own_account(
    client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    user_id: UUID,
) -> httpx.Response:
    """Send `GET /api/v1/me` with a fresh password login.

    Args:
        client: The test client.
        signing_key: Signs the access token.
        user_id: The account of the token.

    Returns:
        The response.
    """
    return await client.get(
        OWN_ACCOUNT_ROUTE_PATH, headers=build_fresh_login_header(signing_key, user_id)
    )


async def request_own_account_change(
    client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
    user_id: UUID,
    body: dict[str, object],
) -> httpx.Response:
    """Send `PATCH /api/v1/me` with a fresh password login.

    Args:
        client: The test client.
        signing_key: Signs the access token.
        user_id: The account of the token.
        body: The JSON body.

    Returns:
        The response.
    """
    return await client.patch(
        OWN_ACCOUNT_ROUTE_PATH,
        json=body,
        headers=build_fresh_login_header(signing_key, user_id),
    )
