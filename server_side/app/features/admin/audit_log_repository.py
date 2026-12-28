"""Database queries that read the audit log (T-331).

This module only reads. New entries come from `admin/repository.py`, and nothing
in the app changes or deletes one (PRD AD-13).
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import UtcPeriod
from app.core.list_period import build_period_conditions
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.models import AdminAuditLog


@dataclass(frozen=True, kw_only=True)
class AuditLogFilters:
    """What the admin wants to see. All filters together must fit an entry.

    Attributes:
        admin_user_id: Only actions of this admin; `None` for all.
        target_table: Only actions on this table; `None` for all.
        action_type: Only actions of this type; `None` for all.
        period: Only actions whose `created_at` is in this period.
    """

    admin_user_id: UUID | None
    target_table: str | None
    action_type: AdminAuditActionType | None
    period: UtcPeriod


async def count_audit_logs(
    database_session: AsyncSession, filters: AuditLogFilters
) -> int:
    """Count the entries that fit the filters.

    Args:
        database_session: The session to read with.
        filters: What the admin wants to see.

    Returns:
        The number of entries.
    """
    result = await database_session.execute(
        select(func.count())
        .select_from(AdminAuditLog)
        .where(*_build_conditions(filters))
    )
    return result.scalar_one()


async def list_audit_logs(
    database_session: AsyncSession,
    filters: AuditLogFilters,
    *,
    offset: int,
    limit: int,
) -> list[AdminAuditLog]:
    """Read one page of the entries, the newest first.

    Args:
        database_session: The session to read with.
        filters: What the admin wants to see.
        offset: How many entries to skip.
        limit: How many entries to read at most.

    Returns:
        The entries of the page.
    """
    audit_logs = await database_session.scalars(
        select(AdminAuditLog)
        .where(*_build_conditions(filters))
        # The id decides between equal times, so no row is twice or missing on
        # two pages.
        .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(audit_logs)


def _build_conditions(filters: AuditLogFilters) -> list[ColumnElement[bool]]:
    conditions = build_period_conditions(AdminAuditLog.created_at, filters.period)
    if filters.admin_user_id is not None:
        conditions.append(AdminAuditLog.admin_user_id == filters.admin_user_id)
    if filters.target_table is not None:
        conditions.append(AdminAuditLog.target_table == filters.target_table)
    if filters.action_type is not None:
        conditions.append(AdminAuditLog.action_type == filters.action_type)
    return conditions
