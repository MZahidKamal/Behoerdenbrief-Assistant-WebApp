"""Business rules of the `admin` feature (ARCHITECTURE §4.2, §5).

`record_admin_action` writes one audit entry for an admin action in the same
database transaction as the action itself (PRD AD-13, DATA_MODEL §5). It never
commits: the caller's commit saves both, and the caller's rollback removes
both.

The service gets its repository as a parameter (RULES §4.1). The real caller
passes the module `app.features.admin.repository`, which matches the
`AdminAuditRepository` protocol.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.models import AdminAuditLog
from app.features.admin.repository import NewAdminAuditLog


class AdminAuditRepository(Protocol):
    """The write that the audit log needs (RULES §4.1).

    The module `app.features.admin.repository` matches this protocol (PEP 544:
    a module can implement a protocol).
    """

    async def add_admin_audit_log(
        self, database_session: AsyncSession, new_admin_audit_log: NewAdminAuditLog
    ) -> AdminAuditLog:
        """Insert one audit row in the caller's transaction, without a commit."""
        ...


@dataclass(frozen=True, kw_only=True)
class FieldChange:
    """The old and the new value of one changed field (DATA_MODEL §3.10).

    Attributes:
        old_value: The value before the change; it must fit into JSON.
        new_value: The value after the change; it must fit into JSON.
    """

    old_value: Any
    new_value: Any


async def record_admin_action(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    action_type: AdminAuditActionType,
    target_model: type[Base],
    target_id: UUID | str | None = None,
    field_changes: Mapping[str, FieldChange] | None = None,
) -> AdminAuditLog:
    """Write one audit entry in the caller's transaction (PRD AD-13).

    Pass only fields of configuration tables in `field_changes`, never
    personal data or letter content (DATA_MODEL §3.10). The helper cannot
    tell which field is personal, so the caller decides.

    Args:
        database_session: The session of the admin change.
        admin_audit_repository: The write: the module `repository` or a fake.
        admin_user_id: The id of the admin who acted.
        action_type: What the admin did.
        target_model: The model of the changed or viewed table. Its
            `__tablename__` is stored, so a typo is not possible.
        target_id: The id of the changed or viewed row; `None` for list views.
        field_changes: The changed fields by name; `None` when nothing
            changed, for example for a view.

    Returns:
        The new audit row.
    """
    change_details = (
        None
        if field_changes is None
        else {
            field_name: {"old": field_change.old_value, "new": field_change.new_value}
            for field_name, field_change in field_changes.items()
        }
    )
    return await admin_audit_repository.add_admin_audit_log(
        database_session,
        NewAdminAuditLog(
            admin_user_id=admin_user_id,
            action_type=action_type,
            target_table=target_model.__tablename__,
            target_id=None if target_id is None else str(target_id),
            change_details=change_details,
        ),
    )
