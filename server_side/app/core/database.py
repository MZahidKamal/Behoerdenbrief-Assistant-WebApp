"""Create the async database engine, the session factory and the table base class.

The API and the worker talk to Postgres only through these objects
(ARCHITECTURE §4, RULES §4.2). Nothing here connects at import time: an engine
opens its first connection only when code uses it.
"""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta
from enum import StrEnum

import asyncpg  # type: ignore[import-untyped]  # the package has no types
from pydantic import SecretStr
from sqlalchemy import (
    URL,
    Connection,
    MetaData,
    event,
    func,
    make_url,
    select,
    text,
)
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, SessionTransaction

from app.core.exceptions import TemporaryError

# SQLAlchemy chooses the driver from the URL scheme. `.env` holds the normal
# `postgresql://` form, so we add the async driver asyncpg here.
ASYNC_DRIVER_NAME = "postgresql+asyncpg"

# Fixed names for indexes and constraints, for example `pk_users`. Alembic
# needs stable names to find and drop a constraint in a later migration.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# The key in `session.info` (SQLAlchemy's place for our own data per session).
AFTER_COMMIT_CALLBACKS_KEY = "after_commit_callbacks"

# A callback takes no arguments and is async, so it can enqueue a task without
# blocking the event loop (RULES §4.3).
AfterCommitCallback = Callable[[], Awaitable[None]]

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """The parent class of all table models.

    Every model in a feature's `models.py` inherits from it (DATA_MODEL §10),
    so all tables share one `MetaData` with the naming convention above.
    """

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def build_allowed_values_check(column_name: str, allowed_values: type[StrEnum]) -> str:
    """Build the CHECK text that allows only the values of a StrEnum.

    The values come from code constants, never from a user, so they are
    written into the text directly.

    Args:
        column_name: The name of the column to check.
        allowed_values: The StrEnum that holds the allowed values.

    Returns:
        The CHECK text, for example `role IN ('user', 'admin')`.
    """
    quoted_values = ", ".join(f"'{allowed_value}'" for allowed_value in allowed_values)
    return f"{column_name} IN ({quoted_values})"


def build_async_database_url(database_url: SecretStr) -> URL:
    """Turn a `postgresql://` connection string into one for asyncpg.

    Args:
        database_url: The checked connection string from the settings.

    Returns:
        The same address with the driver `postgresql+asyncpg`. A `URL` object
        hides the password when it is printed.
    """
    return make_url(database_url.get_secret_value()).set(drivername=ASYNC_DRIVER_NAME)


def create_database_engine(database_url: SecretStr) -> AsyncEngine:
    """Create the async engine with its pool of database connections.

    Args:
        database_url: The connection string, normally `settings.database_url`.
            Tests pass `settings.test_database_url`.

    Returns:
        The engine. It connects only when code uses it.
    """
    # `pool_pre_ping`: test a connection before use, so a connection that the
    # database has closed (restart, idle timeout) is replaced, not used.
    # `hide_parameters`: the text of a failed statement must not show its
    # values, because they can be personal data (SECURITY §15).
    return create_async_engine(
        build_async_database_url(database_url),
        pool_pre_ping=True,
        hide_parameters=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create the factory that gives each request or task its own session.

    Args:
        engine: The engine from `create_database_engine`.

    Returns:
        The session factory. `get_database_session` (T-035) uses it.
    """
    # `expire_on_commit=False`: after a commit, the loaded objects keep their
    # values. Otherwise reading a field would start a hidden database call,
    # and in async code that raises an error.
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def open_read_only_snapshot(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Open a short transaction in which all statements see the same data.

    Normally each statement sees what was committed just before it. Here a
    change of another transaction between two statements stays invisible. The
    transaction can write nothing, and it ends with the block.

    Args:
        session_factory: Gives a session of its own. So the transaction does
            not depend on the session of the caller, and it does not see rows
            that the caller has not committed.

    Yields:
        The session, only for reading.
    """
    async with session_factory() as session:
        # The pool takes both options back when the connection returns.
        await session.connection(
            execution_options={
                "isolation_level": "REPEATABLE READ",
                "postgresql_readonly": True,
            }
        )
        yield session


@asynccontextmanager
async def open_own_transaction(
    session_factory: async_sessionmaker[AsyncSession], *, lock_timeout: timedelta
) -> AsyncIterator[AsyncSession]:
    """Open a short transaction that does not depend on the caller's one.

    It commits at the end of the block, so its rows stay when the caller rolls
    back later. An error in the block rolls it back.

    The caller can hold a lock that this transaction needs. Then both would
    wait for each other, and Postgres cannot see that: it knows only the lock,
    not that our own code waits. So a wait for a lock always has a limit.

    Args:
        session_factory: Gives a session of its own.
        lock_timeout: How long one statement waits for a lock at most.

    Yields:
        The session. Do not commit it, the end of the block does it.
    """
    async with session_factory() as session, session.begin():
        # `True`: only for this transaction. The next user of the connection
        # must not get this limit.
        milliseconds = int(lock_timeout / timedelta(milliseconds=1))
        await session.execute(
            select(func.set_config("lock_timeout", f"{milliseconds}ms", True))
        )
        yield session


@contextmanager
def allow_only_reading(session: AsyncSession) -> Iterator[None]:
    """Make every transaction that this session starts in the block read-only.

    A write then fails in Postgres itself. The block starts no transaction: a
    session that nobody uses holds no connection.

    Args:
        session: A session without an open transaction. After the block, its
            next transaction can write again.

    Yields:
        Nothing.
    """

    def make_read_only(
        _session: Session, _transaction: SessionTransaction, connection: Connection
    ) -> None:
        connection.execute(text("SET TRANSACTION READ ONLY"))

    event.listen(session.sync_session, "after_begin", make_read_only)
    try:
        yield
    finally:
        event.remove(session.sync_session, "after_begin", make_read_only)


class DatabaseUnavailableError(TemporaryError):
    """No connection to the database could be opened."""


async def open_database_connection(session: AsyncSession) -> None:
    """Open the connection of a session now, not at its first statement.

    Background tasks use it. A closed port or a wrong host name gives a plain
    `OSError`, which could also come from other code. Here it is clear that it
    comes from the database, so the task can run again.

    Args:
        session: The session of the current task.

    Raises:
        DatabaseUnavailableError: The database cannot be reached or refuses the
            connection.
    """
    try:
        await session.connection()
    except (OSError, asyncpg.PostgresError, DBAPIError) as error:
        raise DatabaseUnavailableError(
            "The connection to the database could not be opened."
        ) from error


def is_lost_database_connection(error: Exception) -> bool:
    """Tell whether a statement failed because its connection was lost.

    Args:
        error: Any error of the work.

    Returns:
        True when SQLAlchemy has marked the connection as broken. False for
        every other error, for example a value that the database refuses.
    """
    return isinstance(error, DBAPIError) and error.connection_invalidated


def get_broken_constraint_name(error: IntegrityError) -> str | None:
    """Return the name of the constraint or unique index that refused a row.

    Postgres sends the name in a field of its own. Never search for it in the
    text of the error: the text also holds the refused value, so a user could
    type the name of another constraint into it.

    Args:
        error: The error of a failed INSERT, UPDATE or DELETE.

    Returns:
        The name, for example `uq_users_email`, or `None` when there is none.
    """
    # `orig` is the wrapper of SQLAlchemy; its cause is the error of asyncpg.
    driver_error = getattr(error.orig, "__cause__", None)
    constraint_name = getattr(driver_error, "constraint_name", None)
    return constraint_name if isinstance(constraint_name, str) else None


def run_after_commit(session: AsyncSession, callback: AfterCommitCallback) -> None:
    """Run `callback` only after this session's next successful commit.

    Services use it to enqueue Celery tasks, so a worker never reads a row
    that is not committed yet (RULES §4.2, MEMORY D-057). On a rollback the
    callback is thrown away.

    Args:
        session: The session of the current request or task.
        callback: An async function without arguments, for example
            `lambda: enqueue_process_letter(letter_id)`.
    """
    session.info.setdefault(AFTER_COMMIT_CALLBACKS_KEY, []).append(callback)


def discard_after_commit_callbacks(session: AsyncSession) -> None:
    """Throw away all waiting callbacks, because the work was rolled back.

    Args:
        session: The session of the current request or task.
    """
    session.info.pop(AFTER_COMMIT_CALLBACKS_KEY, None)


async def commit_and_run_after_commit_callbacks(session: AsyncSession) -> None:
    """Commit the session, then run its waiting callbacks in order.

    `get_database_session` (API) and `run_async` (worker) commit only through
    this function. A failed callback does not undo the commit:
    the data is saved, so it is logged at error level and the next callbacks
    still run (MEMORY D-057). The job `restart_stuck_background_work` sends the
    task of such a row again (MEMORY D-274).

    Args:
        session: The session of the current request or task.

    Raises:
        Exception: The commit failed. The callbacks are thrown away.
    """
    try:
        await session.commit()
    except Exception:
        # Nothing was saved, so no callback may run.
        discard_after_commit_callbacks(session)
        raise

    callbacks: list[AfterCommitCallback] = session.info.pop(
        AFTER_COMMIT_CALLBACKS_KEY, []
    )
    for callback in callbacks:
        try:
            await callback()
        except Exception:
            # `logger.exception` logs at error level with the traceback, so
            # Sentry will report it later. The message has no personal data.
            logger.exception("An after-commit callback failed after a commit")
