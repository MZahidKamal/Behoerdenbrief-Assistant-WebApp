"""Database access of the `transactions` feature (ARCHITECTURE §4.2).

The functions take the session of the caller and never commit, so a row is
written in the caller's transaction (RULES §4.2, §6). There is no function that
changes or deletes a token usage or a tool call (DATA_MODEL §5).
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, Select, case, cast, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.date_and_time import UtcTimeRange
from app.core.letter_usage_limit import OUTPUT_TOKEN_UNITS
from app.features.transactions.constants import (
    COUNTED_TRANSACTION_KINDS,
    COUNTED_TRANSACTION_STATUSES,
    TokenUsageOperationType,
    ToolCallerType,
    ToolCallOperationType,
    TransactionKind,
    TransactionStatus,
)
from app.features.transactions.models import LlmToolCall, TokenUsage, Transaction
from app.integrations.llm.tools import ToolErrorCode


@dataclass(frozen=True, kw_only=True)
class NewTokenUsage:
    """The values of a new `token_usages` row (DATA_MODEL §3.4).

    It has no field for the text of a prompt or an answer, so such a text can
    never be stored here (SECURITY §15). No field has a default: the caller
    must think about each value, for example whether the fallback answered.

    Attributes:
        operation_type: The step that called the model.
        transaction_id: The transaction of the letter; `None` exactly for
            `knowledge_ingestion` and `mcp_query`.
        knowledge_source_id: The indexed source; only for
            `knowledge_ingestion`.
        mcp_access_token_id: The access token of an MCP search over HTTP; only
            for `mcp_query`, and `None` for the local MCP command.
        provider_name: The provider that answered.
        model_name: The model that answered.
        used_fallback: `True` when the fallback model answered.
        prompt_version: The prompt file, e.g. `explanation_v1`; `None` exactly
            for an embedding call.
        tool_round_number: The round of the tool-calling loop, from 1; `None`
            for a step without tools.
        input_tokens: The tokens that the model read.
        output_tokens: The tokens that the model wrote; `0` for an embedding.
        token_counts_complete: `False` when a count is missing, for example
            after a time limit. Then the call was not free: nobody knows what
            it cost.
    """

    operation_type: TokenUsageOperationType
    transaction_id: UUID | None
    knowledge_source_id: UUID | None
    mcp_access_token_id: UUID | None
    provider_name: str
    model_name: str
    used_fallback: bool
    prompt_version: str | None
    tool_round_number: int | None
    input_tokens: int
    output_tokens: int
    token_counts_complete: bool


async def add_token_usage(
    database_session: AsyncSession, new_token_usage: NewTokenUsage
) -> TokenUsage:
    """Insert one usage row in the caller's transaction, without a commit.

    The flush sends the INSERT at once, so a database error (for example an
    unknown transaction) raises here, and not later at the commit.

    Args:
        database_session: The session of the current request or task.
        new_token_usage: The values of the new row.

    Returns:
        The new row with the values of the database (`id`, `created_at`).
    """
    token_usage = TokenUsage(
        operation_type=new_token_usage.operation_type,
        transaction_id=new_token_usage.transaction_id,
        knowledge_source_id=new_token_usage.knowledge_source_id,
        mcp_access_token_id=new_token_usage.mcp_access_token_id,
        provider_name=new_token_usage.provider_name,
        model_name=new_token_usage.model_name,
        used_fallback=new_token_usage.used_fallback,
        prompt_version=new_token_usage.prompt_version,
        tool_round_number=new_token_usage.tool_round_number,
        input_tokens=new_token_usage.input_tokens,
        output_tokens=new_token_usage.output_tokens,
        token_counts_complete=new_token_usage.token_counts_complete,
    )
    database_session.add(token_usage)
    await database_session.flush()
    return token_usage


async def has_token_usage(database_session: AsyncSession, token_usage_id: UUID) -> bool:
    """Tell whether a usage row is saved.

    Args:
        database_session: The session to read with.
        token_usage_id: The id that an earlier try to save has got.

    Returns:
        False when that try was rolled back.
    """
    found_id = await database_session.scalar(
        select(TokenUsage.id).where(TokenUsage.id == token_usage_id)
    )
    return found_id is not None


async def sum_usage_units_of_transaction(
    database_session: AsyncSession,
    transaction_id: UUID,
    assumed_units_per_unclear_call: int,
    *,
    operation_type: TokenUsageOperationType | None = None,
) -> int:
    """Add up the AI work of one transaction.

    Args:
        database_session: The session to read with.
        transaction_id: The transaction of the letter.
        assumed_units_per_unclear_call: What a model call without complete
            counts has used at least.
        operation_type: Count only the calls of this step; `None` for all steps
            and both chats.

    Returns:
        The units (`core/letter_usage_limit.py`), 0 without any call.
    """
    statement = _select_usage_units(assumed_units_per_unclear_call).where(
        TokenUsage.transaction_id == transaction_id
    )
    if operation_type is not None:
        statement = statement.where(TokenUsage.operation_type == operation_type)
    result = await database_session.execute(statement)
    # Postgres adds up large numbers as `numeric`, which arrives as a `Decimal`.
    return int(result.scalar_one())


async def sum_usage_units_of_letter(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    assumed_units_per_unclear_call: int,
) -> int:
    """Add up the AI work of one letter of a user, with one query.

    Args:
        database_session: The session to read with.
        user_id: The user who must own the letter.
        letter_id: The letter.
        assumed_units_per_unclear_call: What a model call without complete
            counts has used at least.

    Returns:
        The units; 0 also for a letter without a transaction.
    """
    result = await database_session.execute(
        _select_usage_units(assumed_units_per_unclear_call)
        .join(Transaction, Transaction.id == TokenUsage.transaction_id)
        .where(Transaction.letter_id == letter_id, Transaction.user_id == user_id)
    )
    return int(result.scalar_one())


def _select_usage_units(assumed_units_per_unclear_call: int) -> Select[int]:
    # The only place with this rule. `BigInteger`: five times a large count does
    # not fit into the type of the column.
    real_units = (
        cast(TokenUsage.input_tokens, BigInteger)
        + cast(TokenUsage.output_tokens, BigInteger) * OUTPUT_TOKEN_UNITS
    )
    # One search is tiny, so its row never counts with the assumed value.
    counts_as_it_is = or_(
        TokenUsage.token_counts_complete,
        TokenUsage.operation_type == TokenUsageOperationType.RETRIEVAL_QUERY,
    )
    row_units = case(
        (counts_as_it_is, real_units),
        else_=func.greatest(real_units, assumed_units_per_unclear_call),
    )
    return select(func.coalesce(func.sum(row_units), 0)).select_from(TokenUsage)


@dataclass(frozen=True, kw_only=True)
class NewLlmToolCall:
    """The values of a new `llm_tool_calls` row (DATA_MODEL §3.4).

    It has no field for the input, the result or an error text, so such a text
    can never be stored here (SECURITY §10a.1). It also has no field for the
    success, because that follows from `error_code`. No field has a default:
    the caller must think about each value.

    Attributes:
        caller_type: Who ran the tool: our own step or the MCP server.
        transaction_id: The transaction of the letter; `None` exactly for MCP.
        mcp_access_token_id: The access token; set exactly for `mcp_http`.
        operation_type: The step with the tools; `None` exactly for MCP.
        tool_name: The name from our own `ToolDefinition`, never the name that
            the model wrote. `None` means that the step does not know this
            tool; then the error code must be `unknown_tool`.
        round_number: The round of the tool-calling loop, from 1; `None`
            exactly for MCP.
        error_code: Why the tool gave no result; `None` after a success.
        duration_milliseconds: How long the tool ran.
    """

    caller_type: ToolCallerType
    transaction_id: UUID | None
    mcp_access_token_id: UUID | None
    operation_type: ToolCallOperationType | None
    tool_name: str | None
    round_number: int | None
    error_code: ToolErrorCode | None
    duration_milliseconds: int


async def add_llm_tool_call(
    database_session: AsyncSession, new_llm_tool_call: NewLlmToolCall
) -> LlmToolCall:
    """Insert one tool-call row in the caller's transaction, without a commit.

    The flush sends the INSERT at once, so a database error raises here, and
    not later at the commit.

    Args:
        database_session: The session of the current request or task.
        new_llm_tool_call: The values of the new row.

    Returns:
        The new row with the values of the database (`id`, `created_at`).
    """
    # The name of an unknown tool is text of the model, so a fixed word takes
    # its place (MEMORY D-076).
    tool_name = new_llm_tool_call.tool_name
    if tool_name is None:
        tool_name = ToolErrorCode.UNKNOWN_TOOL.value

    llm_tool_call = LlmToolCall(
        caller_type=new_llm_tool_call.caller_type,
        transaction_id=new_llm_tool_call.transaction_id,
        mcp_access_token_id=new_llm_tool_call.mcp_access_token_id,
        operation_type=new_llm_tool_call.operation_type,
        tool_name=tool_name,
        round_number=new_llm_tool_call.round_number,
        succeeded=new_llm_tool_call.error_code is None,
        error_code=new_llm_tool_call.error_code,
        duration_milliseconds=new_llm_tool_call.duration_milliseconds,
    )
    database_session.add(llm_tool_call)
    await database_session.flush()
    return llm_tool_call


async def lock_monthly_limit_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Wait until no other transaction checks a limit of this user, then lock.

    Postgres frees the lock at the end of the caller's transaction. It is an
    advisory lock, not a lock on the `users` row. So it blocks no other work of
    the user: not the update of `last_login_at`, and no new row that refers to
    the user.

    Args:
        database_session: The session that also saves the transaction row.
        user_id: The account whose limit is checked.
    """
    lock_text = f"monthly_transaction_limit:{user_id}"
    await database_session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(lock_text, 0)))
    )


async def count_transactions_by_authority(
    database_session: AsyncSession,
    user_id: UUID,
    time_range: UtcTimeRange,
    *,
    excluded_transaction_id: UUID | None = None,
) -> dict[UUID | None, int]:
    """Count the transactions of a user that count towards the limits.

    This is the only query with this rule, for both kinds of limits.

    Args:
        database_session: The session to read with.
        user_id: The account.
        time_range: The month. `started_at` decides.
        excluded_transaction_id: A transaction to leave out, or `None`.

    Returns:
        The number per authority. The key `None` holds the letters whose
        authority is not known yet. An authority without a letter is missing.
    """
    statement = (
        select(Transaction.authority_id, func.count())
        .where(
            Transaction.user_id == user_id,
            Transaction.started_at >= time_range.start,
            Transaction.started_at < time_range.end,
            Transaction.transaction_status.in_(COUNTED_TRANSACTION_STATUSES),
            Transaction.transaction_kind.in_(COUNTED_TRANSACTION_KINDS),
        )
        .group_by(Transaction.authority_id)
    )
    if excluded_transaction_id is not None:
        statement = statement.where(Transaction.id != excluded_transaction_id)
    rows = await database_session.execute(statement)
    return {authority_id: count for authority_id, count in rows}


async def find_transaction_owner_and_start(
    database_session: AsyncSession, transaction_id: UUID
) -> tuple[UUID, datetime] | None:
    """Read who owns a transaction and when it started.

    Args:
        database_session: The session to read with.
        transaction_id: The transaction.

    Returns:
        The user id and `started_at`, or `None` when no row has this id.
    """
    rows = await database_session.execute(
        select(Transaction.user_id, Transaction.started_at).where(
            Transaction.id == transaction_id
        )
    )
    row = rows.one_or_none()
    return None if row is None else (row.user_id, row.started_at)


async def find_transaction_id_of_letter(
    database_session: AsyncSession, letter_id: UUID
) -> UUID | None:
    """Find the transaction that pays for the work on a letter.

    Args:
        database_session: The session to read with.
        letter_id: The letter.

    Returns:
        The transaction id, or `None` when the letter has none.
    """
    return await database_session.scalar(
        select(Transaction.id).where(Transaction.letter_id == letter_id)
    )


async def add_uploaded_letter_transaction(
    database_session: AsyncSession, user_id: UUID, letter_id: UUID, started_at: datetime
) -> None:
    """Insert the running transaction of a new uploaded letter.

    Args:
        database_session: The session that also saves the letter.
        user_id: The user who uploads.
        letter_id: The new letter.
        started_at: The time of the upload. It decides the month of the limit.
    """
    database_session.add(
        Transaction(
            transaction_kind=TransactionKind.UPLOADED_LETTER,
            user_id=user_id,
            letter_id=letter_id,
            transaction_status=TransactionStatus.STARTED,
            started_at=started_at,
        )
    )
    await database_session.flush()


async def add_composed_letter_transaction(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    authority_id: UUID,
    started_at: datetime,
) -> UUID:
    """Insert the running transaction of a new letter from a case.

    Args:
        database_session: The session that also saves the letter.
        user_id: The user who writes the letter.
        letter_id: The new letter.
        authority_id: The authority of the case. It is known from the start.
        started_at: The current time. It decides the month of the limit.

    Returns:
        The id of the new transaction.
    """
    transaction = Transaction(
        transaction_kind=TransactionKind.COMPOSED_LETTER,
        user_id=user_id,
        letter_id=letter_id,
        authority_id=authority_id,
        transaction_status=TransactionStatus.STARTED,
        started_at=started_at,
    )
    database_session.add(transaction)
    await database_session.flush()
    return transaction.id


async def set_transaction_of_letter_failed(
    database_session: AsyncSession, letter_id: UUID
) -> None:
    """Set the transaction of a letter to `failed`, so it no longer counts.

    Args:
        database_session: The session of the caller.
        letter_id: The letter. It must still exist, because a deleted letter
            has no link to its transaction any more.
    """
    await database_session.execute(
        update(Transaction)
        .where(Transaction.letter_id == letter_id)
        .values(transaction_status=TransactionStatus.FAILED)
    )


async def list_transaction_numbers(
    database_session: AsyncSession, letter_ids: Collection[UUID]
) -> dict[UUID, str]:
    """Read the transaction numbers of letters with one query.

    Args:
        database_session: The session to read with.
        letter_ids: The letters.

    Returns:
        The number per letter id.
    """
    rows = await database_session.execute(
        select(Transaction.letter_id, Transaction.transaction_number).where(
            Transaction.letter_id.in_(letter_ids)
        )
    )
    return {
        letter_id: transaction_number
        for letter_id, transaction_number in rows
        if letter_id is not None
    }
