"""Database queries of the invoice lists (T-306, T-328).

No query reads an id of Stripe, so none can get into an answer by mistake.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import UtcPeriod
from app.core.list_period import build_period_conditions
from app.features.billing.constants import InvoiceStatus
from app.features.billing.models import Invoice, Subscription

# The newest first. A draft has no date yet, so it comes before the others. The
# id decides between equal times, so no row is twice or missing on two pages.
_NEWEST_INVOICE_FIRST = (Invoice.issued_at.desc().nulls_first(), Invoice.id.desc())


@dataclass(frozen=True, kw_only=True)
class OwnInvoice:
    """One invoice for the user who has to pay it."""

    id: UUID
    invoice_number: str | None
    amount_cents: int
    currency: str
    invoice_status: str
    invoice_pdf_url: str | None
    hosted_invoice_url: str | None
    issued_at: datetime | None
    paid_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class InvoiceWithPaymentMethod:
    """One invoice of any user, with the payment method of its subscription."""

    user_id: UUID
    invoice_number: str | None
    amount_cents: int
    currency: str
    invoice_status: str
    payment_method_type: str | None
    issued_at: datetime | None
    paid_at: datetime | None


async def count_invoices_of_user(database_session: AsyncSession, user_id: UUID) -> int:
    """Count all invoices of one user.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The number of invoices, in any status.
    """
    result = await database_session.execute(
        select(func.count()).select_from(Invoice).where(Invoice.user_id == user_id)
    )
    return result.scalar_one()


async def find_newest_issue_time_of_user(
    database_session: AsyncSession, user_id: UUID
) -> datetime | None:
    """Read when the newest issued invoice of one user was issued.

    A void or uncollectible invoice counts, because the user got it. A draft
    never counts, also when it has a date already.

    Args:
        database_session: The session to read with.
        user_id: The account.

    Returns:
        The moment, or `None` when no invoice was issued.
    """
    result = await database_session.execute(
        select(func.max(Invoice.issued_at)).where(
            Invoice.user_id == user_id, Invoice.invoice_status != InvoiceStatus.DRAFT
        )
    )
    return result.scalar_one()


async def list_invoices_of_user(
    database_session: AsyncSession, user_id: UUID, *, offset: int, limit: int
) -> list[OwnInvoice]:
    """Read one page of the invoices of one user, the newest first.

    Args:
        database_session: The session to read with.
        user_id: The account.
        offset: How many invoices to skip.
        limit: How many invoices to read at most.

    Returns:
        The invoices of the page. Drafts come first.
    """
    rows = await database_session.execute(
        select(
            Invoice.id,
            Invoice.invoice_number,
            Invoice.amount_cents,
            Invoice.currency,
            Invoice.invoice_status,
            Invoice.invoice_pdf_url,
            Invoice.hosted_invoice_url,
            Invoice.issued_at,
            Invoice.paid_at,
        )
        .where(Invoice.user_id == user_id)
        .order_by(*_NEWEST_INVOICE_FIRST)
        .offset(offset)
        .limit(limit)
    )
    return [OwnInvoice(**row) for row in rows.mappings()]


async def count_all_invoices(
    database_session: AsyncSession,
    *,
    invoice_status: InvoiceStatus | None,
    period: UtcPeriod,
) -> int:
    """Count the invoices of all users that fit the filters.

    Args:
        database_session: The session to read with.
        invoice_status: Only invoices in this status; `None` for all.
        period: Only invoices whose `issued_at` is in this period.

    Returns:
        The number of invoices.
    """
    result = await database_session.execute(
        select(func.count())
        .select_from(Invoice)
        .where(*_build_filters(invoice_status, period))
    )
    return result.scalar_one()


async def list_all_invoices(
    database_session: AsyncSession,
    *,
    invoice_status: InvoiceStatus | None,
    period: UtcPeriod,
    offset: int,
    limit: int,
) -> list[InvoiceWithPaymentMethod]:
    """Read one page of the invoices of all users, the newest first.

    Args:
        database_session: The session to read with.
        invoice_status: Only invoices in this status; `None` for all.
        period: Only invoices whose `issued_at` is in this period.
        offset: How many invoices to skip.
        limit: How many invoices to read at most.

    Returns:
        The invoices of the page. Drafts come first.
    """
    rows = await database_session.execute(
        select(
            Invoice.user_id,
            Invoice.invoice_number,
            Invoice.amount_cents,
            Invoice.currency,
            Invoice.invoice_status,
            Subscription.payment_method_type,
            Invoice.issued_at,
            Invoice.paid_at,
        )
        # Every invoice has a subscription, so this join loses no row.
        .join(Subscription, Subscription.id == Invoice.subscription_id)
        .where(*_build_filters(invoice_status, period))
        .order_by(*_NEWEST_INVOICE_FIRST)
        .offset(offset)
        .limit(limit)
    )
    return [InvoiceWithPaymentMethod(**row) for row in rows.mappings()]


def _build_filters(
    invoice_status: InvoiceStatus | None, period: UtcPeriod
) -> list[ColumnElement[bool]]:
    conditions = build_period_conditions(Invoice.issued_at, period)
    if invoice_status is not None:
        conditions.append(Invoice.invoice_status == invoice_status)
    return conditions
