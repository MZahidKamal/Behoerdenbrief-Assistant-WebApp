"""Business rules of the `transactions` feature (ARCHITECTURE §4.2, §5).

`record_token_usage` writes the tokens of one model call in the same database
transaction as the result of that call (RULES §6). `record_llm_tool_call`
writes one run of a tool in the same way (RULES §6a). Both never commit: the
caller's commit saves everything, and the caller's rollback removes it.

Both get their repository as a parameter (RULES §4.1). The real caller passes
the module `app.features.transactions.repository`, which matches both protocols
in this file.

The monthly limits are below (PRD B-07, B-08). They use the repository module
directly, and `billing.service` gives them the current plan.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import (
    UtcTimeRange,
    get_berlin_calendar_day,
    get_berlin_calendar_month,
    get_utc_range_of_berlin_month,
)
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.security import AccountReadOnlyError
from app.features.billing import service as billing_service
from app.features.billing.constants import LimitScope
from app.features.transactions import repository
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.exceptions import TransactionLimitReachedError
from app.features.transactions.models import LlmToolCall, TokenUsage
from app.features.transactions.repository import NewLlmToolCall, NewTokenUsage


class TokenUsageRepository(Protocol):
    """The write that recording a token usage needs (RULES §4.1).

    The module `app.features.transactions.repository` matches this protocol
    (PEP 544: a module can implement a protocol).
    """

    async def add_token_usage(
        self, database_session: AsyncSession, new_token_usage: NewTokenUsage
    ) -> TokenUsage:
        """Insert one usage row in the caller's transaction, without a commit."""
        ...


async def record_token_usage(
    database_session: AsyncSession,
    *,
    token_usage_repository: TokenUsageRepository,
    new_token_usage: NewTokenUsage,
) -> TokenUsage:
    """Write the tokens of one model or embedding call (DATA_MODEL §3.4).

    Call it once for every call to a model, also for each round of the
    tool-calling loop. The database checks that the values fit the operation.

    Args:
        database_session: The session that also saves the result of the call.
        token_usage_repository: The write: the module `repository` or a fake.
        new_token_usage: The values of the call, without any text of it.

    Returns:
        The new usage row.
    """
    return await token_usage_repository.add_token_usage(
        database_session, new_token_usage
    )


class LlmToolCallRepository(Protocol):
    """The write that recording a tool call needs (RULES §4.1).

    The module `app.features.transactions.repository` matches this protocol.
    """

    async def add_llm_tool_call(
        self, database_session: AsyncSession, new_llm_tool_call: NewLlmToolCall
    ) -> LlmToolCall:
        """Insert one tool-call row in the caller's transaction, without a commit."""
        ...


async def record_llm_tool_call(
    database_session: AsyncSession,
    *,
    llm_tool_call_repository: LlmToolCallRepository,
    new_llm_tool_call: NewLlmToolCall,
) -> LlmToolCall:
    """Write one run of a tool, also a failed one (DATA_MODEL §3.4).

    Call it once for every tool that ran and for every unknown tool. A tool
    after the fifth of one answer, and a tool that ended with an unexpected
    error or by the time limit, have only a log line (MEMORY D-343). It stores
    what happened, never the input or the result (SECURITY §10a.1).

    Args:
        database_session: The session of the caller.
        llm_tool_call_repository: The write: the module `repository` or a fake.
        new_llm_tool_call: The values of the run, without any text of it.

    Returns:
        The new row.
    """
    return await llm_tool_call_repository.add_llm_tool_call(
        database_session, new_llm_tool_call
    )


@dataclass(frozen=True)
class AuthorityUsage:
    """The letters of this month for one authority."""

    authority_id: UUID
    used_count: int
    remaining_count: int


@dataclass(frozen=True, kw_only=True)
class MonthlyUsage:
    """The numbers of the current month (API_DESIGN §4.8).

    Attributes:
        limit_scope: Whether the limit counts in total or per authority.
        transaction_limit: The limit of the current plan.
        used_count: All letters of this month that count.
        remaining_count: The free places, never below 0; `None` when the limit
            counts per authority.
        per_authority: One entry per authority with a letter this month; `None`
            when the limit counts in total.
        resets_on: The first day of the next month in Berlin.
    """

    limit_scope: LimitScope
    transaction_limit: int
    used_count: int
    remaining_count: int | None
    per_authority: tuple[AuthorityUsage, ...] | None
    resets_on: date


async def check_total_monthly_limit(
    database_session: AsyncSession, user_id: UUID, now: datetime
) -> None:
    """Refuse a new letter when the total limit of the month is used up (PRD B-07).

    A plan with a limit per authority passes: the authority of an upload is not
    known yet, and `check_authority_monthly_limit` does this check later.

    The caller must insert the transaction row in the same database
    transaction, with `now` as `started_at`. The check locks the limit of this
    user until that transaction ends, so two new letters at once cannot both
    take the last free place. Keep the transaction short: do slow work, for
    example the checks of the files, before this call.

    Args:
        database_session: The session that also saves the new transaction.
        user_id: The user who uploads or writes the letter.
        now: The current time, from the app clock.

    Raises:
        AccountReadOnlyError: The user has no usable plan.
        TransactionLimitReachedError: No place is free.
    """
    plan = await billing_service.get_current_subscription(
        database_session, user_id, now
    )
    if plan is None:
        raise AccountReadOnlyError
    if plan.limit_scope != LimitScope.TOTAL:
        return

    await repository.lock_monthly_limit_of_user(database_session, user_id)
    counts = await repository.count_transactions_by_authority(
        database_session, user_id, _get_month_range(now)
    )
    if sum(counts.values()) >= plan.transaction_limit:
        raise TransactionLimitReachedError


async def check_authority_monthly_limit(
    database_session: AsyncSession,
    transaction_id: UUID,
    authority_id: UUID,
    now: datetime,
) -> None:
    """Refuse a letter when the limit for its authority is used up (PRD B-07).

    A plan with a total limit passes: `check_total_monthly_limit` did it. The
    transaction itself is not counted, and its own `started_at` decides the
    month, also when it is read in the next month.

    The caller must save the authority of the transaction in the same database
    transaction. The check locks the limit of this user until that transaction
    ends, so keep it short: never call a model while it is open.

    Args:
        database_session: The session that also changes the transaction.
        transaction_id: The saved transaction of the letter.
        authority_id: The authority that the letter gets.
        now: The current time, from the app clock. It decides about the plan.

    Raises:
        AccountReadOnlyError: The user has no usable plan.
        TransactionLimitReachedError: No place is free for this authority.
        RuntimeError: The transaction does not exist.
    """
    owner_and_start = await repository.find_transaction_owner_and_start(
        database_session, transaction_id
    )
    if owner_and_start is None:
        raise RuntimeError("The transaction does not exist.")
    user_id, started_at = owner_and_start

    plan = await billing_service.get_current_subscription(
        database_session, user_id, now
    )
    if plan is None:
        raise AccountReadOnlyError
    if plan.limit_scope != LimitScope.PER_AUTHORITY:
        return

    await repository.lock_monthly_limit_of_user(database_session, user_id)
    counts = await repository.count_transactions_by_authority(
        database_session,
        user_id,
        _get_month_range(started_at),
        excluded_transaction_id=transaction_id,
    )
    if counts.get(authority_id, 0) >= plan.transaction_limit:
        raise TransactionLimitReachedError


async def get_transaction_id_of_letter(
    database_session: AsyncSession, letter_id: UUID
) -> UUID:
    """Get the transaction that pays for the work on a letter.

    Every letter is saved together with its transaction. A letter without one is
    an error of our data, never a free letter.

    Args:
        database_session: The session to read with.
        letter_id: The letter.

    Returns:
        The transaction id.

    Raises:
        RuntimeError: The letter has no transaction.
    """
    transaction_id = await repository.find_transaction_id_of_letter(
        database_session, letter_id
    )
    if transaction_id is None:
        raise RuntimeError("The letter has no transaction.")
    return transaction_id


async def is_usage_limit_reached(
    database_session: AsyncSession,
    transaction_id: UUID,
    letter_usage_limit: LetterUsageLimit,
    *,
    operation_type: TokenUsageOperationType | None = None,
) -> bool:
    """Tell whether the AI work of a letter has reached its limit.

    Both chats ask before they start a paid answer, and all steps count. The
    first preview and the German letter never ask, so the user always gets a
    result (MEMORY D-346). Only a new try of a failed preview asks, and there
    only the calls of the preview count (MEMORY D-349).

    Args:
        database_session: The session to read with.
        transaction_id: The transaction of the letter.
        letter_usage_limit: The limit.
        operation_type: Count only the calls of this step; `None` for all steps.

    Returns:
        True exactly at the limit and above it.
    """
    used_units = await repository.sum_usage_units_of_transaction(
        database_session,
        transaction_id,
        letter_usage_limit.assumed_units_per_unclear_call,
        operation_type=operation_type,
    )
    return used_units >= letter_usage_limit.max_units


async def is_usage_limit_of_letter_reached(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    letter_usage_limit: LetterUsageLimit,
) -> bool:
    """Tell the same for the page of a letter, with one query.

    Args:
        database_session: The session to read with.
        user_id: The user who must own the letter.
        letter_id: The letter.
        letter_usage_limit: The limit.

    Returns:
        False also for a letter without a transaction. The page only shows the
        state; a question to such a letter is refused as an error of our data.
    """
    used_units = await repository.sum_usage_units_of_letter(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        assumed_units_per_unclear_call=(
            letter_usage_limit.assumed_units_per_unclear_call
        ),
    )
    return used_units >= letter_usage_limit.max_units


async def get_monthly_usage(
    database_session: AsyncSession, user_id: UUID, now: datetime
) -> MonthlyUsage | None:
    """Get the limit and the used letters of the current month (API_DESIGN §4.8).

    It only reads and takes no lock.

    Args:
        database_session: The session to read with.
        user_id: The account.
        now: The current time, from the app clock.

    Returns:
        The numbers, or `None` when the user has no usable plan.
    """
    plan = await billing_service.get_current_subscription(
        database_session, user_id, now
    )
    if plan is None:
        return None

    month_range = _get_month_range(now)
    counts = await repository.count_transactions_by_authority(
        database_session, user_id, month_range
    )
    used_count = sum(counts.values())
    is_total = plan.limit_scope == LimitScope.TOTAL
    # An admin can lower the limit below the used number (API_DESIGN §5.5).
    return MonthlyUsage(
        limit_scope=LimitScope(plan.limit_scope),
        transaction_limit=plan.transaction_limit,
        used_count=used_count,
        remaining_count=(
            max(plan.transaction_limit - used_count, 0) if is_total else None
        ),
        per_authority=(
            None
            if is_total
            else tuple(
                AuthorityUsage(
                    authority_id=authority_id,
                    used_count=count,
                    remaining_count=max(plan.transaction_limit - count, 0),
                )
                for authority_id, count in counts.items()
                if authority_id is not None
            )
        ),
        # The end of the range is the start of the next month in Berlin.
        resets_on=get_berlin_calendar_day(month_range.end),
    )


async def start_uploaded_letter_transaction(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID, now: datetime
) -> None:
    """Save that the user has uploaded a letter. From now on it counts.

    Call it in the same database transaction as `check_total_monthly_limit`
    and with the same `now`, or the check looks at another month.

    Args:
        database_session: The session that also saves the letter.
        user_id: The user who uploads.
        letter_id: The new letter.
        now: The time of the limit check.
    """
    await repository.add_uploaded_letter_transaction(
        database_session, user_id, letter_id, now
    )


async def start_composed_letter_transaction(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    authority_id: UUID,
    now: datetime,
) -> None:
    """Check both limits and save that the user has started a letter from a case.

    The authority is known at once, so nothing is left to check later. After a
    refusal the caller must roll back: then nothing is saved and nothing counts.

    The lock of the limit is the last lock of the transaction (MEMORY D-228).
    The caller takes no other lock after this call.

    Args:
        database_session: The session that also saves the letter.
        user_id: The user who writes the letter.
        letter_id: The new letter.
        authority_id: The authority of the case.
        now: The current time, from the app clock. It decides the month.

    Raises:
        AccountReadOnlyError: The user has no usable plan.
        TransactionLimitReachedError: No place is free, in total or for this
            authority.
    """
    # The total check counts every saved row, so it comes before the new one.
    # The check for the authority leaves out the row that it gets.
    await check_total_monthly_limit(database_session, user_id, now)
    transaction_id = await repository.add_composed_letter_transaction(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        authority_id=authority_id,
        started_at=now,
    )
    await check_authority_monthly_limit(
        database_session, transaction_id, authority_id, now
    )


async def fail_transaction_of_letter(
    database_session: AsyncSession, letter_id: UUID
) -> None:
    """Take a letter out of the monthly limit, because its work failed.

    Call it before the letter is deleted. Later nothing links the two.

    Args:
        database_session: The session of the caller.
        letter_id: The letter.
    """
    await repository.set_transaction_of_letter_failed(database_session, letter_id)


async def get_transaction_numbers(
    database_session: AsyncSession, letter_ids: Collection[UUID]
) -> dict[UUID, str]:
    """Return the transaction numbers of letters, with one query for all.

    The caller has checked before that the letters belong to the user.

    Args:
        database_session: The session of the current request.
        letter_ids: The letters.

    Returns:
        The number per letter id, for example `TX-2026-000123`.
    """
    return await repository.list_transaction_numbers(database_session, letter_ids)


def _get_month_range(moment: datetime) -> UtcTimeRange:
    return get_utc_range_of_berlin_month(get_berlin_calendar_month(moment))
