"""Business rules of the `transactions` feature (ARCHITECTURE §4.2, §5).

`record_token_usage` writes the tokens of one model call in the same database
transaction as the result of that call (RULES §6). It never commits: the
caller's commit saves both, and the caller's rollback removes both.

The service gets its repository as a parameter (RULES §4.1). The real caller
passes the module `app.features.transactions.repository`, which matches the
`TokenUsageRepository` protocol.
"""

from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.features.transactions.models import TokenUsage
from app.features.transactions.repository import NewTokenUsage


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
