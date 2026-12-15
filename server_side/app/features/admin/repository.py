"""Database access of the `admin` feature (ARCHITECTURE §4.2).

The functions take the session of the caller and never commit, so a row is
written in the caller's transaction (PRD AD-13, DATA_MODEL §5).
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.admin.constants import AdminAuditActionType
from app.features.admin.models import AdminAuditLog


@dataclass(frozen=True, kw_only=True)
class NewAdminAuditLog:
    """The values of a new `admin_audit_logs` row (DATA_MODEL §3.10).

    Attributes:
        admin_user_id: The id of the admin who acted.
        action_type: What the admin did.
        target_table: The name of the changed or viewed table.
        target_id: The id of the changed or viewed row; `None` for list views.
        change_details: Changed field names with old and new values; never
            personal data or letter content.
    """

    admin_user_id: UUID
    action_type: AdminAuditActionType
    target_table: str
    target_id: str | None
    change_details: dict[str, Any] | None


async def add_admin_audit_log(
    database_session: AsyncSession, new_admin_audit_log: NewAdminAuditLog
) -> AdminAuditLog:
    """Insert one audit row in the caller's transaction, without a commit.

    The flush sends the INSERT at once, so a database error (for example an
    unknown admin) raises here, inside the admin change, and the caller's
    rollback undoes both.

    Args:
        database_session: The session of the current request.
        new_admin_audit_log: The values of the new row.

    Returns:
        The new row with the values of the database (`id`, `created_at`).
    """
    admin_audit_log = AdminAuditLog(
        admin_user_id=new_admin_audit_log.admin_user_id,
        action_type=new_admin_audit_log.action_type,
        target_table=new_admin_audit_log.target_table,
        target_id=new_admin_audit_log.target_id,
        change_details=new_admin_audit_log.change_details,
    )
    database_session.add(admin_audit_log)
    await database_session.flush()
    return admin_audit_log
