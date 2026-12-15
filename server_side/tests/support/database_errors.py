"""Run one SQL statement and return its SQLSTATE, for the table tests.

A helper lives here once, never as a private copy in a second test file
(MEMORY D-178).
"""

from sqlalchemy import Executable
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession


async def get_sqlstate_of_statement(
    session: AsyncSession, statement: Executable
) -> str | None:
    """Run a statement in a savepoint and return the error code of Postgres.

    The savepoint is rolled back when the statement fails, so the session can
    run the next statement. A test then fails on its own assert, never on an
    error that it did not expect.

    Args:
        session: The session of the test.
        statement: The statement to run, for example `text("DELETE ...")`.

    Returns:
        The SQLSTATE of the error, for example `P0001`, or `None` when the
        statement worked.
    """
    try:
        async with session.begin_nested():
            await session.execute(statement)
    except DBAPIError as error:
        # An error without a SQLSTATE is raised again: returning `None` here
        # would look like "the statement worked".
        sqlstate = getattr(error.orig, "sqlstate", None)
        if not isinstance(sqlstate, str):
            raise
        return sqlstate
    return None
