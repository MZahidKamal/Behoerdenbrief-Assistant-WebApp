"""The lists of the admin panel (API_DESIGN §5.6 to §5.8).

The app includes this router with the prefix `/api/v1/admin` (API_DESIGN §5).
Every route needs an admin with the second factor. `admin_user` is the first
parameter of each route, so a stranger never gets an answer about a filter.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.date_and_time import Clock, UtcPeriod
from app.core.dependencies import (
    AdminUser,
    DatabaseSession,
    get_clock,
    get_encryption_keys,
)
from app.core.encryption import EncryptionKeys
from app.core.list_period import get_list_period
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.features.admin import overview_service, repository
from app.features.admin.audit_log_repository import AuditLogFilters
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.schemas import (
    AdminAuditLogResponse,
    AdminInvoiceResponse,
    AdminTransactionResponse,
    AdminUserResponse,
    SearchText,
    TableName,
)
from app.features.billing.constants import InvoiceStatus
from app.features.transactions import overview_service as transactions_overview_service

router = APIRouter(tags=["admin"])

ListPeriod = Annotated[UtcPeriod, Depends(get_list_period)]
Pagination = Annotated[PaginationParameters, Depends(get_pagination_parameters)]


@router.get("/transactions", operation_id="list_transactions")
async def list_transactions(
    admin_user: AdminUser,
    database_session: DatabaseSession,
    period: ListPeriod,
    pagination: Pagination,
    authority_id: UUID | None = None,
) -> PaginatedResponse[AdminTransactionResponse]:
    """List the transactions of all users, the newest first (API_DESIGN §5.6).

    Access: Admin. `from` and `to` are days in Berlin and count `started_at`. An
    unknown authority gives an empty list. The answer has no user and no letter,
    so this view writes no audit entry.

    Args:
        admin_user: The admin account; only the access check needs it.
        database_session: The session of the request.
        period: The days that the admin wants.
        pagination: The page that the admin wants.
        authority_id: Only transactions of this authority.

    Returns:
        One page of the transactions.
    """
    transactions, total_items = await transactions_overview_service.list_transactions(
        database_session,
        authority_id=authority_id,
        period=period,
        pagination=pagination,
    )
    return PaginatedResponse[AdminTransactionResponse].create(
        items=[
            AdminTransactionResponse.model_validate(transaction, from_attributes=True)
            for transaction in transactions
        ],
        total_items=total_items,
        pagination=pagination,
    )


@router.get("/users", operation_id="list_users")
async def list_users(
    admin_user: AdminUser,
    database_session: DatabaseSession,
    pagination: Pagination,
    clock: Annotated[Clock, Depends(get_clock)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    search: SearchText | None = None,
) -> PaginatedResponse[AdminUserResponse]:
    """List the accounts, the newest first, and log the view (API_DESIGN §5.7).

    Access: Admin. `search` finds a customer number or an email address by its
    beginning, with 2 to 254 characters. Large and small letters are the same,
    and an empty text is no search. Every page writes one audit entry without
    the search text.

    Args:
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        pagination: The page that the admin wants.
        clock: Decides whether a trial has ended.
        encryption_keys: The keys that decrypt the names.
        search: The beginning of a customer number or an email address.

    Returns:
        One page of the accounts.
    """
    users, total_items = await overview_service.view_users(
        database_session,
        admin_audit_repository=repository,
        admin_user_id=admin_user.user.id,
        search_text=search,
        pagination=pagination,
        encryption_keys=encryption_keys,
        now=clock.now(),
    )
    return PaginatedResponse[AdminUserResponse].create(
        items=[
            AdminUserResponse.model_validate(user, from_attributes=True)
            for user in users
        ],
        total_items=total_items,
        pagination=pagination,
    )


@router.get("/invoices", operation_id="list_all_invoices")
async def list_all_invoices(
    admin_user: AdminUser,
    database_session: DatabaseSession,
    period: ListPeriod,
    pagination: Pagination,
    invoice_status: InvoiceStatus | None = None,
) -> PaginatedResponse[AdminInvoiceResponse]:
    """List the invoices of all users and log the view (API_DESIGN §5.7).

    Access: Admin. Drafts come first, then the newest invoice. `from` and `to`
    are days in Berlin and count `issued_at`, so a draft without this date is
    not in a list with a period. Every page writes one audit entry.

    Args:
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        period: The days that the admin wants.
        pagination: The page that the admin wants.
        invoice_status: Only invoices in this status.

    Returns:
        One page of the invoices.
    """
    invoices, total_items = await overview_service.view_invoices(
        database_session,
        admin_audit_repository=repository,
        admin_user_id=admin_user.user.id,
        invoice_status=invoice_status,
        period=period,
        pagination=pagination,
    )
    return PaginatedResponse[AdminInvoiceResponse].create(
        items=[
            AdminInvoiceResponse.model_validate(invoice, from_attributes=True)
            for invoice in invoices
        ],
        total_items=total_items,
        pagination=pagination,
    )


@router.get("/audit-logs", operation_id="list_audit_logs")
async def list_audit_logs(
    admin_user: AdminUser,
    database_session: DatabaseSession,
    period: ListPeriod,
    pagination: Pagination,
    admin_user_id: UUID | None = None,
    target_table: TableName | None = None,
    action_type: AdminAuditActionType | None = None,
) -> PaginatedResponse[AdminAuditLogResponse]:
    """List the actions of all admins, the newest first (API_DESIGN §5.8).

    Access: Admin. All filters together must fit an entry. `from` and `to` are
    days in Berlin and count `created_at`. An unknown admin or table gives an
    empty list. Reading the audit log writes no entry.

    Args:
        admin_user: The admin account; only the access check needs it.
        database_session: The session of the request.
        period: The days that the admin wants.
        pagination: The page that the admin wants.
        admin_user_id: Only actions of this admin.
        target_table: Only actions on this table, at most 63 characters.
        action_type: Only actions of this type.

    Returns:
        One page of the entries.
    """
    audit_logs, total_items = await overview_service.list_audit_logs(
        database_session,
        filters=AuditLogFilters(
            admin_user_id=admin_user_id,
            target_table=target_table,
            action_type=action_type,
            period=period,
        ),
        pagination=pagination,
    )
    return PaginatedResponse[AdminAuditLogResponse].create(
        items=[
            AdminAuditLogResponse.model_validate(audit_log, from_attributes=True)
            for audit_log in audit_logs
        ],
        total_items=total_items,
        pagination=pagination,
    )
