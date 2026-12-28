"""Shared helpers for the API tests of the lists for admins (MEMORY D-178).

Every name, email and address is invented.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.users.constants import AccountStatus, UserRole
from app.features.users.repository import UserIdentity
from tests.factories.users import build_user
from tests.support.admin_requests import FRESH_SESSION_START
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    sign_admin_token,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.encrypted_account_rows import (
    FIRST_ADDRESS,
    FIRST_IDENTITY,
    build_user_with_encrypted_values,
)

TRANSACTIONS_PATH = "/api/v1/admin/transactions"
USERS_PATH = "/api/v1/admin/users"
INVOICES_PATH = "/api/v1/admin/invoices"
AUDIT_LOGS_PATH = "/api/v1/admin/audit-logs"


@dataclass(frozen=True, kw_only=True)
class AdminListTest:
    """The app, its database and a logged-in admin for one test.

    Attributes:
        engine: The engine of the TestDB.
        client: A client that gets a `500` answer instead of the app error.
        admin_user_id: The admin, who has real encrypted names.
        header: The `Authorization` header of the admin.
    """

    engine: AsyncEngine
    client: httpx.AsyncClient
    admin_user_id: UUID
    header: dict[str, str]

    async def get(
        self, path: str, parameters: Mapping[str, str | int] | None = None
    ) -> httpx.Response:
        """Ask for a list as the admin.

        Args:
            path: The path of the list.
            parameters: The query parameters.

        Returns:
            The answer.
        """
        return await self.client.get(path, params=parameters, headers=self.header)


async def save_listed_account(
    engine: AsyncEngine,
    identity: UserIdentity = FIRST_IDENTITY,
    **column_values: object,
) -> UUID:
    """Save an active account with real encrypted names and an address.

    Args:
        engine: The engine of the TestDB.
        identity: The plain identity to encrypt.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the account.
    """
    user = build_user_with_encrypted_values(identity, FIRST_ADDRESS)
    user.account_status = AccountStatus.ACTIVE.value
    for column_name, value in column_values.items():
        setattr(user, column_name, value)
    user_id = user.id
    await save_and_commit_rows(engine, user)
    return user_id


async def save_purged_account(engine: AsyncEngine, **column_values: object) -> UUID:
    """Save a purged account: its identity data is gone (DATA_MODEL §5).

    Args:
        engine: The engine of the TestDB.
        **column_values: Columns to set instead of the invented values.

    Returns:
        The id of the account.
    """
    purged_values: dict[str, object] = {
        "account_status": AccountStatus.PURGED.value,
        "email": None,
        "first_name_encrypted": None,
        "last_name_encrypted": None,
        "date_of_birth_encrypted": None,
    }
    user = build_user(**(purged_values | column_values))
    user_id = user.id
    await save_and_commit_rows(engine, user)
    return user_id


async def save_listed_admin(
    engine: AsyncEngine, signing_key: ec.EllipticCurvePrivateKey
) -> tuple[UUID, dict[str, str]]:
    """Save an admin whose names can be decrypted, and build the login header.

    The last activity is fresh, so a request writes nothing for it.

    Args:
        engine: The engine of the TestDB.
        signing_key: Signs the access token.

    Returns:
        The id of the admin and the `Authorization` header.
    """
    admin_user_id = await save_listed_account(
        engine, role=UserRole.ADMIN.value, last_login_at=NOW
    )
    access_token = sign_admin_token(
        admin_user_id, signing_key, "aal2", FRESH_SESSION_START
    )
    return admin_user_id, build_bearer_header(access_token)
