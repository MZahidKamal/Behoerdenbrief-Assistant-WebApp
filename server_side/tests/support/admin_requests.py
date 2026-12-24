"""Shared helpers for API tests of admin routes (MEMORY D-178).

Moved from `tests/api/test_admin_authorities.py`, so there is one copy.
"""

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.features.admin import repository as admin_repository
from app.features.admin.models import AdminAuditLog
from app.features.users.constants import UserRole
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    save_user_and_sign_admin_token,
)

# A session that started 10 minutes before the test "now".
FRESH_SESSION_START = NOW - timedelta(minutes=10)


async def save_account_and_build_header(
    engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    role: UserRole = UserRole.ADMIN,
    mfa_level: str = "aal2",
) -> tuple[UUID, dict[str, str]]:
    """Save an active account and build the header of a fresh session.

    Args:
        engine: The engine of the test database.
        signing_key: The test signing key.
        role: The role of the account.
        mfa_level: `aal2` after the second factor, `aal1` without it.

    Returns:
        The user id and the `Authorization` header.
    """
    user_id, access_token = await save_user_and_sign_admin_token(
        engine, signing_key, role, mfa_level, FRESH_SESSION_START
    )
    return user_id, build_bearer_header(access_token)


async def read_audit_rows(
    engine: AsyncEngine, admin_user_id: UUID
) -> list[dict[str, Any]]:
    """Read the audit rows of one admin, without the row id and the time.

    Args:
        engine: The engine of the test database.
        admin_user_id: The id of the admin who acted.

    Returns:
        One dictionary for each row, the oldest first.
    """
    async with engine.connect() as connection:
        result = await connection.execute(
            select(
                AdminAuditLog.action_type,
                AdminAuditLog.target_table,
                AdminAuditLog.target_id,
                AdminAuditLog.change_details,
            )
            .where(AdminAuditLog.admin_user_id == admin_user_id)
            .order_by(AdminAuditLog.created_at)
        )
        return [dict(row) for row in result.mappings()]


def fail_every_audit_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every audit entry of the app fail with a `RuntimeError`.

    Args:
        monkeypatch: Undoes the change after the test.
    """

    async def fail_to_write(*_arguments: object) -> None:
        raise RuntimeError("The audit entry cannot be written.")

    monkeypatch.setattr(admin_repository, "add_admin_audit_log", fail_to_write)
