"""An app whose database pool has one connection (MEMORY D-178).

A request that needs two connections at the same time can stop the whole app when
many users ask at once. With one connection, such a request fails in a test.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.database import create_session_factory

# Long enough for a slow computer, and short for a test that fails.
_POOL_TIMEOUT_SECONDS = 3


@asynccontextmanager
async def use_one_database_connection(
    application: FastAPI, engine: AsyncEngine
) -> AsyncIterator[None]:
    """Let the app work with a pool of one connection.

    Args:
        application: The app under test.
        engine: The engine for the TestDB. It names the database.

    Yields:
        Nothing. Afterwards the app has its old session factory again.
    """
    old_session_factory = application.state.database_session_factory
    small_engine = create_async_engine(
        engine.url, pool_size=1, max_overflow=0, pool_timeout=_POOL_TIMEOUT_SECONDS
    )
    application.state.database_session_factory = create_session_factory(small_engine)
    try:
        yield
    finally:
        application.state.database_session_factory = old_session_factory
        await small_engine.dispose()
