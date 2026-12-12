"""Helpers for migration tests: Alembic configuration, rights and snapshots."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text

from app.core.database import create_database_engine
from tests.support.default_rights import (
    CLOSED_DEFAULT_RIGHTS_STATEMENTS,
    OPEN_DEFAULT_RIGHTS_STATEMENTS,
    execute_statements,
)

# `server_side/alembic.ini`: two folders up from `tests/support/`.
ALEMBIC_CONFIGURATION_FILE = Path(__file__).resolve().parents[2] / "alembic.ini"

# One query per kind of database object. Each query gives one text line per
# object, sorted. The line holds everything a migration can change about the
# object, so two equal snapshots mean two equal schemas. Alembic's own table
# `alembic_version` is left out: it stays at `base` and holds the revision.
SCHEMA_SNAPSHOT_QUERIES = {
    # Tables, views and sequences, with row level security and rights.
    "relations": """
        SELECT format(
            '%s kind=%s row_level_security=%s forced=%s rights=%s',
            c.relname, c.relkind, c.relrowsecurity, c.relforcerowsecurity,
            coalesce(c.relacl::text, '')
        )
        FROM pg_class c
        WHERE c.relnamespace = 'public'::regnamespace
          AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
          AND c.relname <> 'alembic_version'
        ORDER BY 1
    """,
    # Columns with type, NOT NULL, default value and generated expression.
    "columns": """
        SELECT format(
            '%s.%s %s not_null=%s generated=%s default=%s',
            c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
            a.attnotnull, a.attgenerated,
            coalesce(pg_get_expr(d.adbin, d.adrelid), '')
        )
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE c.relnamespace = 'public'::regnamespace
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
          AND c.relname <> 'alembic_version'
          AND a.attnum > 0
          AND NOT a.attisdropped
        ORDER BY 1
    """,
    # Primary keys, foreign keys, unique and check constraints.
    "constraints": """
        SELECT format(
            '%s %s %s', conrelid::regclass, conname, pg_get_constraintdef(oid)
        )
        FROM pg_constraint
        WHERE connamespace = 'public'::regnamespace
          AND conrelid::regclass::text <> 'alembic_version'
        ORDER BY 1
    """,
    # Indexes, as the full `CREATE INDEX` statement.
    "indexes": """
        SELECT indexdef
        FROM pg_indexes
        WHERE schemaname = 'public' AND tablename <> 'alembic_version'
        ORDER BY 1
    """,
    # Functions and procedures, as the full `CREATE FUNCTION` statement.
    "functions": """
        SELECT format(
            '%s rights=%s', pg_get_functiondef(p.oid), coalesce(p.proacl::text, '')
        )
        FROM pg_proc p
        WHERE p.pronamespace = 'public'::regnamespace
          AND p.prokind IN ('f', 'p')
        ORDER BY 1
    """,
    # Triggers that we create; Postgres's own internal triggers are left out.
    "triggers": """
        SELECT pg_get_triggerdef(t.oid)
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        WHERE c.relnamespace = 'public'::regnamespace
          AND NOT t.tgisinternal
        ORDER BY 1
    """,
    # Row level security policies (DATA_MODEL §8).
    "policies": """
        SELECT format(
            '%s %s %s %s roles=%s using=%s check=%s',
            tablename, policyname, permissive, cmd, roles,
            coalesce(qual, ''), coalesce(with_check, '')
        )
        FROM pg_policies
        WHERE schemaname = 'public'
        ORDER BY 1
    """,
    # Extensions in every schema, e.g. pgvector in `extensions`.
    "extensions": """
        SELECT format(
            '%s schema=%s version=%s',
            extname, extnamespace::regnamespace, extversion
        )
        FROM pg_extension
        ORDER BY 1
    """,
    # Default rights for new objects (MEMORY D-058).
    "default_rights": """
        SELECT format(
            '%s schema=%s type=%s rights=%s',
            defaclrole::regrole, defaclnamespace::regnamespace, defaclobjtype,
            defaclacl
        )
        FROM pg_default_acl
        ORDER BY 1
    """,
}


def build_alembic_configuration_for_test_database(
    test_database_url: SecretStr,
    version_locations: Path | None = None,
) -> Config:
    """Build an Alembic configuration from our real `alembic.ini` for the TestDB.

    Args:
        test_database_url: The checked TestDB URL. `env.py` reads it from
            `config.attributes`, so no URL is written anywhere.
        version_locations: Another folder with migration files, for tests
            that use their own migrations. `None` means the real
            `migrations/versions/`.

    Returns:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = Config(ALEMBIC_CONFIGURATION_FILE)
    if version_locations is not None:
        alembic_configuration.set_main_option(
            "version_locations", str(version_locations)
        )

    # Keep the logging of the tests instead of the log setup of `alembic.ini`.
    alembic_configuration.attributes["database_url"] = test_database_url
    alembic_configuration.attributes["configure_logging"] = False
    return alembic_configuration


async def read_schema_snapshot(database_url: SecretStr) -> dict[str, list[str]]:
    """Read a snapshot of the schema: every object a migration can create.

    Compare two snapshots with `==`. When they differ, pytest shows exactly
    which lines differ, so a failed test names the left-over object.

    Args:
        database_url: The checked TestDB URL.

    Returns:
        For each kind of object (see `SCHEMA_SNAPSHOT_QUERIES`), its sorted
        text lines.
    """
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            # The queries are fixed text in this file, with no user input.
            schema_snapshot: dict[str, list[str]] = {}
            for object_kind, query in SCHEMA_SNAPSHOT_QUERIES.items():
                result = await connection.scalars(text(query))
                schema_snapshot[object_kind] = [str(line) for line in result]
            return schema_snapshot
    finally:
        await engine.dispose()


@contextmanager
def open_default_rights_at_revision(
    migrated_test_database_url: SecretStr, revision: str
) -> Iterator[Config]:
    """Bring the TestDB to a revision and open the default rights there.

    The base migration has closed the default rights. Without opening them
    again, a test of the revoke in the next migration would pass even if that
    revoke did nothing. Afterwards the rights are closed again and the TestDB
    goes back to `head`, the state between two tests (ARCHITECTURE §9.2).

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.
        revision: The revision just before the migration under test.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )
    command.downgrade(alembic_configuration, revision)
    asyncio.run(
        execute_statements(migrated_test_database_url, OPEN_DEFAULT_RIGHTS_STATEMENTS)
    )

    # Always close the rights again and go back to `head`.
    try:
        yield alembic_configuration
    finally:
        asyncio.run(
            execute_statements(
                migrated_test_database_url, CLOSED_DEFAULT_RIGHTS_STATEMENTS
            )
        )
        command.upgrade(alembic_configuration, "head")


async def read_relation_exists(database_url: SecretStr, relation_name: str) -> bool:
    """Read whether a table, view or sequence exists in the TestDB.

    Args:
        database_url: The checked TestDB URL.
        relation_name: The name with its schema, e.g. `public.users`. Fixed
            text from the tests, never user input.

    Returns:
        `True` when the relation exists.
    """
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            return bool(
                await connection.scalar(
                    text("SELECT to_regclass(:relation_name) IS NOT NULL"),
                    {"relation_name": relation_name},
                )
            )
    finally:
        await engine.dispose()
