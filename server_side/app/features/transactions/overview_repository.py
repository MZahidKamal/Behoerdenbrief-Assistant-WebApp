"""Database queries of the overviews for admins (T-325, T-327).

No query reads the user or the letter of a listed transaction, so neither can get
into an answer by mistake (PRD AD-06).
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import UtcPeriod
from app.core.list_period import build_period_conditions
from app.features.transactions.models import TokenUsage, Transaction


@dataclass(frozen=True, kw_only=True)
class ListedTransaction:
    """One transaction without its user and its letter."""

    id: UUID
    transaction_number: str
    authority_id: UUID | None
    transaction_status: str
    started_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True, kw_only=True)
class TokenTotals:
    """The tokens of all model calls of one transaction.

    Attributes:
        input_tokens: The tokens that the models read.
        output_tokens: The tokens that the models wrote.
        token_counts_complete: `False` when the count of one call is missing.
    """

    input_tokens: int
    output_tokens: int
    token_counts_complete: bool


async def count_transactions(
    database_session: AsyncSession, *, authority_id: UUID | None, period: UtcPeriod
) -> int:
    """Count the transactions of all users that fit the filters.

    Args:
        database_session: The session to read with.
        authority_id: Only transactions of this authority; `None` for all.
        period: Only transactions whose `started_at` is in this period.

    Returns:
        The number of transactions.
    """
    result = await database_session.execute(
        select(func.count())
        .select_from(Transaction)
        .where(*_build_filters(authority_id, period))
    )
    return result.scalar_one()


async def list_transactions(
    database_session: AsyncSession,
    *,
    authority_id: UUID | None,
    period: UtcPeriod,
    offset: int,
    limit: int,
) -> list[ListedTransaction]:
    """Read one page of the transactions of all users, the newest first.

    Args:
        database_session: The session to read with.
        authority_id: Only transactions of this authority; `None` for all.
        period: Only transactions whose `started_at` is in this period.
        offset: How many transactions to skip.
        limit: How many transactions to read at most.

    Returns:
        The transactions of the page.
    """
    rows = await database_session.execute(
        select(
            Transaction.id,
            Transaction.transaction_number,
            Transaction.authority_id,
            Transaction.transaction_status,
            Transaction.started_at,
            Transaction.completed_at,
        )
        .where(*_build_filters(authority_id, period))
        # The id decides between equal times, so no row is twice or missing on
        # two pages.
        .order_by(Transaction.started_at.desc(), Transaction.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return [ListedTransaction(**row) for row in rows.mappings()]


async def sum_tokens_by_transaction(
    database_session: AsyncSession, transaction_ids: Collection[UUID]
) -> dict[UUID, TokenTotals]:
    """Add up the tokens of several transactions with one query.

    Args:
        database_session: The session to read with.
        transaction_ids: The transactions.

    Returns:
        The totals by transaction id. A transaction without a model call is
        missing.
    """
    rows = await database_session.execute(
        select(
            TokenUsage.transaction_id,
            func.sum(TokenUsage.input_tokens),
            func.sum(TokenUsage.output_tokens),
            func.bool_and(TokenUsage.token_counts_complete),
        )
        .where(TokenUsage.transaction_id.in_(transaction_ids))
        .group_by(TokenUsage.transaction_id)
    )
    return {
        transaction_id: TokenTotals(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            token_counts_complete=is_complete,
        )
        for transaction_id, input_tokens, output_tokens, is_complete in rows
        if transaction_id is not None
    }


async def count_transactions_by_user(
    database_session: AsyncSession, user_ids: Collection[UUID]
) -> dict[UUID, int]:
    """Count all transactions of several users with one query.

    Args:
        database_session: The session to read with.
        user_ids: The accounts.

    Returns:
        The number by user id, in any status. A user without a transaction is
        missing.
    """
    rows = await database_session.execute(
        select(Transaction.user_id, func.count())
        .where(Transaction.user_id.in_(user_ids))
        .group_by(Transaction.user_id)
    )
    return {user_id: transaction_count for user_id, transaction_count in rows}


def _build_filters(
    authority_id: UUID | None, period: UtcPeriod
) -> list[ColumnElement[bool]]:
    conditions = build_period_conditions(Transaction.started_at, period)
    if authority_id is not None:
        conditions.append(Transaction.authority_id == authority_id)
    return conditions
