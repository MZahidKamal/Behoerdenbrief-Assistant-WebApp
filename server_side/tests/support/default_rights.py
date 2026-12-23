"""Default rights of the Supabase Data API roles, for migration tests.

The base migration closes these rights for new objects (MEMORY D-058). Tests
open them on purpose, so they can prove that a migration closes its own
objects anyway.
"""

from pydantic import SecretStr
from sqlalchemy import text

from app.core.database import create_database_engine

# The roles of the Supabase Data API (MEMORY D-058).
DATA_API_ROLE_NAMES = ("anon", "authenticated", "service_role")

# The default rights that the local development database gives these roles
# before the base migration runs (checked on 2026-11-28).
OPEN_DEFAULT_RIGHTS_STATEMENTS = [
    "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
    f"GRANT ALL ON {object_type} TO anon, authenticated, service_role"
    for object_type in ("TABLES", "SEQUENCES", "FUNCTIONS")
]
CLOSED_DEFAULT_RIGHTS_STATEMENTS = [
    "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public "
    f"REVOKE ALL ON {object_type} FROM anon, authenticated, service_role"
    for object_type in ("TABLES", "SEQUENCES", "FUNCTIONS")
]


async def execute_statements(database_url: SecretStr, statements: list[str]) -> None:
    """Run fixed SQL statements in one transaction and commit them.

    Args:
        database_url: The checked TestDB URL.
        statements: Fixed SQL text from the tests, never user input.
    """
    engine = create_database_engine(database_url)
    try:
        async with engine.begin() as connection:
            for statement in statements:
                await connection.execute(text(statement))
    finally:
        await engine.dispose()


async def _read_rights_by_role(
    database_url: SecretStr, rights_query: str, object_name: str
) -> dict[str, bool]:
    # The query is fixed text of this file, with the two parameters
    # `:role_name` and `:object_name`.
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            rights_by_role: dict[str, bool] = {}
            for role_name in DATA_API_ROLE_NAMES:
                rights_by_role[role_name] = bool(
                    await connection.scalar(
                        text(rights_query),
                        {"role_name": role_name, "object_name": object_name},
                    )
                )
            return rights_by_role
    finally:
        await engine.dispose()


async def read_table_rights(
    database_url: SecretStr, table_name: str
) -> dict[str, bool]:
    """Read whether each Data API role has any right on one table.

    A list of rights is true if the role has any one of them. The check also
    counts rights that the role gets through PUBLIC.

    Args:
        database_url: The checked TestDB URL.
        table_name: The table with its schema, e.g. `public.users`. Fixed text
            from the tests, never user input.

    Returns:
        For each role name, `True` when the role has any right on the table.
    """
    return await _read_rights_by_role(
        database_url,
        "SELECT has_table_privilege(:role_name, :object_name, "
        "'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')",
        table_name,
    )


async def read_sequence_rights(
    database_url: SecretStr, sequence_name: str
) -> dict[str, bool]:
    """Read whether each Data API role has any right on one sequence.

    Args:
        database_url: The checked TestDB URL.
        sequence_name: The sequence with its schema. Fixed text from the
            tests, never user input.

    Returns:
        For each role name, `True` when the role has any right on the sequence.
    """
    return await _read_rights_by_role(
        database_url,
        "SELECT has_sequence_privilege(:role_name, :object_name, "
        "'USAGE, SELECT, UPDATE')",
        sequence_name,
    )


async def read_function_rights(
    database_url: SecretStr, function_signature: str
) -> dict[str, bool]:
    """Read whether each Data API role can execute one function.

    The check also counts the right that a role gets through PUBLIC. Postgres
    gives EXECUTE on a new function to PUBLIC (MEMORY D-175).

    Args:
        database_url: The checked TestDB URL.
        function_signature: The function with its schema and its argument
            types, e.g. `public.reject_delete()`. Fixed text from the tests,
            never user input.

    Returns:
        For each role name, `True` when the role can execute the function.
    """
    return await _read_rights_by_role(
        database_url,
        "SELECT has_function_privilege(:role_name, CAST(:object_name AS text), "
        "'EXECUTE')",
        function_signature,
    )
