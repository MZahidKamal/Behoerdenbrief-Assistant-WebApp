"""Business rules of the invoice lists (PRD B-06, AD-09)."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import UtcPeriod
from app.core.pagination import PaginationParameters
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.service import AdminAuditRepository, record_admin_action
from app.features.billing import invoice_repository
from app.features.billing.constants import InvoiceStatus
from app.features.billing.invoice_repository import (
    InvoiceWithPaymentMethod,
    OwnInvoice,
)
from app.features.billing.models import Invoice


async def list_own_invoices(
    database_session: AsyncSession, user_id: UUID, pagination: PaginationParameters
) -> tuple[Sequence[OwnInvoice], int]:
    """Return one page of the invoices of the logged-in user (PRD B-06).

    Args:
        database_session: The session of the current request.
        user_id: The logged-in user. It comes only from the checked token.
        pagination: The page that the user wants.

    Returns:
        The invoices of the page, the newest first, and the number of all
        invoices of this user.
    """
    total_items = await invoice_repository.count_invoices_of_user(
        database_session, user_id
    )
    if pagination.is_beyond_last_page(total_items):
        return [], total_items
    invoices = await invoice_repository.list_invoices_of_user(
        database_session, user_id, offset=pagination.offset, limit=pagination.limit
    )
    return invoices, total_items


async def find_newest_issue_time(
    database_session: AsyncSession, user_id: UUID
) -> datetime | None:
    """Tell when the newest issued invoice of a user was issued.

    The legal period of the identity data starts with it (SECURITY §16.4).

    Args:
        database_session: The session of the caller.
        user_id: The account.

    Returns:
        The moment, or `None` when the user never got an invoice. A draft does
        not count.
    """
    return await invoice_repository.find_newest_issue_time_of_user(
        database_session, user_id
    )


async def view_all_invoices(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    invoice_status: InvoiceStatus | None,
    period: UtcPeriod,
    pagination: PaginationParameters,
) -> tuple[Sequence[InvoiceWithPaymentMethod], int]:
    """Return one page of the invoices of all users, and log the view.

    The audit entry is written first, also for an empty page. When it cannot
    be saved, the admin gets an error and no data (PRD AD-13).

    Args:
        database_session: The session of the current request.
        admin_audit_repository: Writes the audit entry.
        admin_user_id: The admin who looks at the list.
        invoice_status: Only invoices in this status; `None` for all.
        period: Only invoices whose `issued_at` is in this period.
        pagination: The page that the admin wants.

    Returns:
        The invoices of the page, the newest first, and the number of all
        invoices that fit the filters.
    """
    # No filter and no id go into the entry (SECURITY §15).
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.VIEW,
        target_model=Invoice,
    )
    total_items = await invoice_repository.count_all_invoices(
        database_session, invoice_status=invoice_status, period=period
    )
    if pagination.is_beyond_last_page(total_items):
        return [], total_items
    invoices = await invoice_repository.list_all_invoices(
        database_session,
        invoice_status=invoice_status,
        period=period,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return invoices, total_items
