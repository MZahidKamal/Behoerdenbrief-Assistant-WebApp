"""Save new rows in a test session, for the table tests (MEMORY D-178).

A helper lives here once, never as a private copy in a second test file.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import Base, create_session_factory
from app.features.mcp_access.models import McpAccessToken
from app.features.transactions.models import Transaction
from app.features.users.models import User
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.factories.transactions import build_transaction
from tests.factories.users import build_user


async def add_and_flush(session: AsyncSession, row: Base) -> None:
    """Add one new row to the session and send it to the database.

    Args:
        session: The session of the test.
        row: The new model object to save.
    """
    session.add(row)
    await session.flush()


async def add_new_user(session: AsyncSession) -> User:
    """Save a new user with invented data.

    Args:
        session: The session of the test.

    Returns:
        The saved user, with the values that the database set.
    """
    user = build_user()
    await add_and_flush(session, user)
    return user


async def add_new_transaction(session: AsyncSession) -> Transaction:
    """Save a new transaction of a new user with invented data.

    Args:
        session: The session of the test.

    Returns:
        The saved transaction, with the values that the database set.
    """
    user = await add_new_user(session)
    transaction = build_transaction(user.id)
    await add_and_flush(session, transaction)
    return transaction


async def add_new_mcp_access_token(session: AsyncSession) -> McpAccessToken:
    """Save a new MCP access token of a new admin with invented data.

    Args:
        session: The session of the test.

    Returns:
        The saved access token, with the values that the database set.
    """
    admin_user = await add_new_user(session)
    mcp_access_token = build_mcp_access_token(admin_user.id)
    await add_and_flush(session, mcp_access_token)
    return mcp_access_token


async def count_rows(session: AsyncSession, model: type[Base]) -> int:
    """Count all rows of one table, as the session of the test sees them.

    Args:
        session: The session of the test.
        model: The model of the table.

    Returns:
        The number of rows.
    """
    count_result = await session.execute(select(func.count()).select_from(model))
    return count_result.scalar_one()


async def save_and_commit_rows(engine: AsyncEngine, *rows: object) -> None:
    """Save new rows in their own session and commit them, for API tests.

    Args:
        engine: The engine for the TestDB.
        rows: The new model objects to save.
    """
    async with create_session_factory(engine)() as session:
        session.add_all(rows)
        await session.commit()
