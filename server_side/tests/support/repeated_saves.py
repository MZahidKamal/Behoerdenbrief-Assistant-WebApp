"""Problems of the database while the worker saves a paid result (MEMORY D-346)."""

from collections.abc import AsyncIterator, Collection
from contextlib import asynccontextmanager
from datetime import timedelta
from types import ModuleType

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import repeated_save
from app.core.database import open_own_transaction


def cut_connection_in_save_tries(
    monkeypatch: pytest.MonkeyPatch,
    module: ModuleType,
    save_function_name: str,
    *,
    broken_tries: int,
) -> list[int]:
    """Let the database really end the connection in the first tries of a save.

    Args:
        monkeypatch: The fixture of the test.
        module: The module that saves.
        save_function_name: Its function that writes the rows. The session of the
            save is the first argument.
        broken_tries: How many tries lose their connection.

    Returns:
        A list that gets the number of each try.
    """
    save_rows = getattr(module, save_function_name)
    tries: list[int] = []

    async def save_or_lose_connection(
        save_session: AsyncSession, *arguments: object, **options: object
    ) -> object:
        tries.append(len(tries) + 1)
        if len(tries) <= broken_tries:
            await save_session.execute(
                text("SELECT pg_terminate_backend(pg_backend_pid())")
            )
        result: object = await save_rows(save_session, *arguments, **options)
        return result

    monkeypatch.setattr(module, save_function_name, save_or_lose_connection)
    return tries


def lose_commit_confirmations(
    monkeypatch: pytest.MonkeyPatch, lost_commits: Collection[int]
) -> list[int]:
    """Commit a save, but tell the app that the connection was lost.

    Args:
        monkeypatch: The fixture of the test.
        lost_commits: The numbers of the commits without a confirmation, from 1.

    Returns:
        A list that gets the number of each commit.
    """
    commits: list[int] = []

    @asynccontextmanager
    async def open_transaction(
        session_factory: async_sessionmaker[AsyncSession], *, lock_timeout: timedelta
    ) -> AsyncIterator[AsyncSession]:
        async with open_own_transaction(
            session_factory, lock_timeout=lock_timeout
        ) as session:
            yield session
        commits.append(len(commits) + 1)
        if commits[-1] in lost_commits:
            raise ConnectionResetError("Invented loss of the confirmation")

    monkeypatch.setattr(repeated_save, "open_own_transaction", open_transaction)
    return commits
