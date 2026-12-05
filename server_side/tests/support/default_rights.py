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
