"""The lists of the admin panel that need numbers of several features (AD-08 to AD-10).

Each number comes from the service of the feature that owns its table
(ARCHITECTURE §4.2). Only the admin routes import this module. The other
features import `admin/service.py`, so that file must never import this one:
that would be a circle.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import UtcPeriod
from app.core.encryption import EncryptionKeys
from app.core.pagination import PaginationParameters
from app.features.admin import audit_log_repository
from app.features.admin.audit_log_repository import AuditLogFilters
from app.features.admin.service import AdminAuditRepository
from app.features.billing import invoice_service
from app.features.billing import service as billing_service
from app.features.billing.constants import InvoiceStatus, SubscriptionStatus
from app.features.replies import service as replies_service
from app.features.transactions import overview_service as transactions_overview_service
from app.features.users import overview_service as users_overview_service


@dataclass(frozen=True, kw_only=True)
class UserOverview:
    """One account with its plan and its usage (PRD AD-08)."""

    user_id: UUID
    customer_number: str
    email: str | None
    first_name: str | None
    last_name: str | None
    account_status: str
    subscription_status: SubscriptionStatus | None
    transaction_count: int
    download_count: int
    created_at: datetime


@dataclass(frozen=True, kw_only=True)
class InvoiceOverview:
    """One invoice with the customer number of its user (PRD AD-09)."""

    invoice_number: str | None
    customer_number: str
    amount_cents: int
    currency: str
    invoice_status: str
    payment_method_type: str | None
    issued_at: datetime | None
    paid_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class AuditLogOverview:
    """One entry of the audit log with the number of its admin (PRD AD-10)."""

    id: UUID
    admin_user_id: UUID
    admin_customer_number: str
    action_type: str
    target_table: str
    target_id: str | None
    change_details: dict[str, Any] | None
    created_at: datetime


async def view_users(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    search_text: str | None,
    pagination: PaginationParameters,
    encryption_keys: EncryptionKeys,
    now: datetime,
) -> tuple[Sequence[UserOverview], int]:
    """Return one page of the accounts with their numbers, and log the view.

    The number of queries does not depend on the number of accounts.

    Args:
        database_session: The session of the current request.
        admin_audit_repository: Writes the audit entry.
        admin_user_id: The admin who looks at the list.
        search_text: The checked text in small letters; `None` for all.
        pagination: The page that the admin wants.
        encryption_keys: The keys that decrypt the names.
        now: The current time. It decides which subscription is usable.

    Returns:
        The accounts of the page, the newest first, and the number of all
        accounts that fit the search.
    """
    users, total_items = await users_overview_service.view_users(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        search_text=search_text,
        pagination=pagination,
        encryption_keys=encryption_keys,
    )
    if not users:
        return [], total_items

    user_ids = [user.id for user in users]
    subscription_statuses = await billing_service.get_shown_subscription_statuses(
        database_session, user_ids, now
    )
    transaction_counts = await transactions_overview_service.get_transaction_counts(
        database_session, user_ids
    )
    download_counts = await replies_service.get_locked_version_counts(
        database_session, user_ids
    )
    return [
        UserOverview(
            user_id=user.id,
            customer_number=user.customer_number,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            account_status=user.account_status,
            subscription_status=subscription_statuses[user.id],
            transaction_count=transaction_counts.get(user.id, 0),
            download_count=download_counts.get(user.id, 0),
            created_at=user.created_at,
        )
        for user in users
    ], total_items


async def view_invoices(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    invoice_status: InvoiceStatus | None,
    period: UtcPeriod,
    pagination: PaginationParameters,
) -> tuple[Sequence[InvoiceOverview], int]:
    """Return one page of all invoices, and log the view.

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
    invoices, total_items = await invoice_service.view_all_invoices(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        invoice_status=invoice_status,
        period=period,
        pagination=pagination,
    )
    customer_numbers = await users_overview_service.get_customer_numbers(
        database_session, {invoice.user_id for invoice in invoices}
    )
    return [
        InvoiceOverview(
            invoice_number=invoice.invoice_number,
            customer_number=customer_numbers[invoice.user_id],
            amount_cents=invoice.amount_cents,
            currency=invoice.currency,
            invoice_status=invoice.invoice_status,
            payment_method_type=invoice.payment_method_type,
            issued_at=invoice.issued_at,
            paid_at=invoice.paid_at,
        )
        for invoice in invoices
    ], total_items


async def list_audit_logs(
    database_session: AsyncSession,
    *,
    filters: AuditLogFilters,
    pagination: PaginationParameters,
) -> tuple[Sequence[AuditLogOverview], int]:
    """Return one page of the audit log. Reading it writes no entry.

    Args:
        database_session: The session of the current request.
        filters: What the admin wants to see.
        pagination: The page that the admin wants.

    Returns:
        The entries of the page, the newest first, and the number of all
        entries that fit the filters.
    """
    total_items = await audit_log_repository.count_audit_logs(database_session, filters)
    if pagination.is_beyond_last_page(total_items):
        return [], total_items
    audit_logs = await audit_log_repository.list_audit_logs(
        database_session, filters, offset=pagination.offset, limit=pagination.limit
    )
    customer_numbers = await users_overview_service.get_customer_numbers(
        database_session, {audit_log.admin_user_id for audit_log in audit_logs}
    )
    return [
        AuditLogOverview(
            id=audit_log.id,
            admin_user_id=audit_log.admin_user_id,
            admin_customer_number=customer_numbers[audit_log.admin_user_id],
            action_type=audit_log.action_type,
            target_table=audit_log.target_table,
            target_id=audit_log.target_id,
            change_details=audit_log.change_details,
            created_at=audit_log.created_at,
        )
        for audit_log in audit_logs
    ], total_items
