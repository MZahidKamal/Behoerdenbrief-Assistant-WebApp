"""Save new rows in a test session, for the table tests (MEMORY D-178).

A helper lives here once, never as a private copy in a second test file.
"""

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import Base, create_session_factory
from app.features.users.models import User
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


async def save_and_commit_rows(engine: AsyncEngine, *rows: object) -> None:
    """Save new rows in their own session and commit them, for API tests.

    Args:
        engine: The engine for the TestDB.
        rows: The new model objects to save.
    """
    async with create_session_factory(engine)() as session:
        session.add_all(rows)
        await session.commit()
