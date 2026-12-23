"""Record the SQL statements of a request (MEMORY D-178).

Moved from `tests/api/test_last_activity.py`, so there is one copy.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine


@contextmanager
def record_sql_statements(
    engine: AsyncEngine, statement_part: str
) -> Iterator[list[str]]:
    """Collect every statement with this text while the block runs.

    So a test can prove that a request sends, or does not send, a query. A
    rollback cannot hide a statement here.

    Args:
        engine: The engine of the app under test.
        statement_part: The text to look for, in any letter case, for example
            `UPDATE users`.

    Yields:
        The statements so far, in order.
    """
    recorded_statements: list[str] = []

    def remember_statement(
        connection: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        if statement_part.lower() in statement.lower():
            recorded_statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", remember_statement)
    try:
        yield recorded_statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", remember_statement)
