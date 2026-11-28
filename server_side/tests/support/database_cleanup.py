"""Empty the application tables of the TestDB between tests (ARCHITECTURE §9.2)."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

# Alembic's own table. It must keep its row, or the TestDB would forget that
# it is at `head`.
ALEMBIC_VERSION_TABLE_NAME = "alembic_version"


async def empty_application_tables(connection: AsyncConnection) -> list[str]:
    """Delete all rows of every table in `public`, except `alembic_version`.

    One `TRUNCATE` for all tables is fast and needs no order of tables.
    `RESTART IDENTITY` starts the column counters again, and `CASCADE` also
    empties tables whose foreign keys point to an emptied table.

    Args:
        connection: An open connection to the TestDB. The caller commits.

    Returns:
        The names of the emptied tables, sorted. Empty when there are none.
    """
    # Find the tables now, so a new table from a later migration is emptied
    # too, without a list to keep up to date.
    result = await connection.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename <> :version_table_name "
            "ORDER BY tablename"
        ),
        {"version_table_name": ALEMBIC_VERSION_TABLE_NAME},
    )
    table_names = [str(table_name) for table_name in result.scalars()]
    if not table_names:
        return []

    # A table name cannot be a bound parameter, so each name is quoted as an
    # identifier. The names come from Postgres itself, not from a user.
    identifier_preparer = connection.dialect.identifier_preparer
    quoted_table_names = ", ".join(
        f"public.{identifier_preparer.quote_identifier(table_name)}"
        for table_name in table_names
    )
    await connection.execute(
        text(f"TRUNCATE {quoted_table_names} RESTART IDENTITY CASCADE")
    )
    return table_names
