"""The numbers of all transactions for the admin panel (PRD AD-06, AD-08)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import UtcPeriod
from app.core.pagination import PaginationParameters
from app.features.authorities import service as authorities_service
from app.features.authorities.service import AuthoritySummary
from app.features.transactions import overview_repository
from app.features.transactions.overview_repository import TokenTotals

# Nothing was called, so nothing is missing in the counts.
_NO_TOKENS: Final = TokenTotals(
    input_tokens=0, output_tokens=0, token_counts_complete=True
)


@dataclass(frozen=True, kw_only=True)
class TransactionOverview:
    """One transaction for an admin, without its user and its letter.

    Attributes:
        transaction_number: The number that the user sees too.
        authority: The authority, or `None` when none is known.
        transaction_status: The state of the transaction.
        input_tokens: The tokens that the models read.
        output_tokens: The tokens that the models wrote.
        token_counts_complete: `False` when the count of one call is missing.
            Then the real numbers are higher (MEMORY D-343).
        started_at: When the work started.
        completed_at: When it was completed, or `None`.
    """

    transaction_number: str
    authority: AuthoritySummary | None
    transaction_status: str
    input_tokens: int
    output_tokens: int
    token_counts_complete: bool
    started_at: datetime
    completed_at: datetime | None


async def list_transactions(
    database_session: AsyncSession,
    *,
    authority_id: UUID | None,
    period: UtcPeriod,
    pagination: PaginationParameters,
) -> tuple[Sequence[TransactionOverview], int]:
    """Return one page of the transactions of all users (PRD AD-06).

    Args:
        database_session: The session of the current request.
        authority_id: Only transactions of this authority; `None` for all. An
            unknown authority has none.
        period: Only transactions whose `started_at` is in this period.
        pagination: The page that the admin wants.

    Returns:
        The transactions of the page, the newest first, and the number of all
        transactions that fit the filters.
    """
    total_items = await overview_repository.count_transactions(
        database_session, authority_id=authority_id, period=period
    )
    if pagination.is_beyond_last_page(total_items):
        return [], total_items

    transactions = await overview_repository.list_transactions(
        database_session,
        authority_id=authority_id,
        period=period,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    token_totals = await overview_repository.sum_tokens_by_transaction(
        database_session, [transaction.id for transaction in transactions]
    )
    authorities = await authorities_service.get_authority_summaries(
        database_session,
        {
            transaction.authority_id
            for transaction in transactions
            if transaction.authority_id is not None
        },
    )

    overviews = []
    for transaction in transactions:
        totals = token_totals.get(transaction.id, _NO_TOKENS)
        overviews.append(
            TransactionOverview(
                transaction_number=transaction.transaction_number,
                authority=(
                    None
                    if transaction.authority_id is None
                    else authorities[transaction.authority_id]
                ),
                transaction_status=transaction.transaction_status,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                token_counts_complete=totals.token_counts_complete,
                started_at=transaction.started_at,
                completed_at=transaction.completed_at,
            )
        )
    return overviews, total_items


async def get_transaction_counts(
    database_session: AsyncSession, user_ids: Collection[UUID]
) -> dict[UUID, int]:
    """Count the transactions of several users, with one query for all.

    Args:
        database_session: The session of the current request.
        user_ids: The accounts.

    Returns:
        The number by user id. It counts every status, also `failed`, so it is
        not the number of the monthly limit. A user without one is missing.
    """
    return await overview_repository.count_transactions_by_user(
        database_session, user_ids
    )
