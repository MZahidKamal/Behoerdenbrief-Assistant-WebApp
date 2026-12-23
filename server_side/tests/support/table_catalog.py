"""Read what Postgres knows about one table, for the table tests (DATA_MODEL §9).

Each helper reads one part of the Postgres catalog: indexes, constraints,
triggers or row level security. A helper lives here once, never as a private
copy in a second test file (MEMORY D-178). All tables are in `public`.
"""

import re
from typing import NamedTuple

from sqlalchemy import CheckConstraint, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base


class RowLevelSecurity(NamedTuple):
    """The row level security of one table (DATA_MODEL §8)."""

    is_enabled: bool
    is_forced: bool
    policy_count: int


# Every table of ours: on, not forced, and no policy (deny-all).
DENY_ALL_ROW_LEVEL_SECURITY = RowLevelSecurity(
    is_enabled=True, is_forced=False, policy_count=0
)


async def read_index_definitions(session: AsyncSession, table_name: str) -> list[str]:
    """Read every index of a table as its full `CREATE INDEX` text.

    Args:
        session: The session of the test.
        table_name: The table without its schema.

    Returns:
        The index definitions, sorted.
    """
    result = await session.scalars(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = :table_name"
        ),
        {"table_name": table_name},
    )
    return sorted(str(index_definition) for index_definition in result)


async def read_trigger_definitions(session: AsyncSession, table_name: str) -> list[str]:
    """Read every trigger of a table as its full `CREATE TRIGGER` text.

    Args:
        session: The session of the test.
        table_name: The table without its schema.

    Returns:
        The trigger definitions, sorted. The internal triggers that Postgres
        makes for foreign keys are left out.
    """
    result = await session.scalars(
        text(
            "SELECT pg_get_triggerdef(pg_trigger.oid) FROM pg_trigger "
            "JOIN pg_class ON pg_class.oid = pg_trigger.tgrelid "
            "WHERE pg_class.relnamespace = 'public'::regnamespace "
            "AND pg_class.relname = :table_name AND NOT pg_trigger.tgisinternal"
        ),
        {"table_name": table_name},
    )
    return sorted(str(trigger_definition) for trigger_definition in result)


async def read_constraint_definition(
    session: AsyncSession, constraint_name: str
) -> str | None:
    """Read one constraint as Postgres writes it.

    Args:
        session: The session of the test.
        constraint_name: The full name, e.g. `fk_transactions_user_id_users`.

    Returns:
        The definition, or `None` when no constraint has this name.
    """
    constraint_definition: str | None = await session.scalar(
        text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE connamespace = 'public'::regnamespace "
            "AND conname = :constraint_name"
        ),
        {"constraint_name": constraint_name},
    )
    return constraint_definition


async def read_allowed_values_of_check(
    session: AsyncSession, check_name: str
) -> list[str]:
    """Read the allowed values out of a CHECK such as `role IN ('user', …)`.

    Args:
        session: The session of the test.
        check_name: The full name of the CHECK.

    Returns:
        The values, sorted. Empty when no CHECK has this name.
    """
    check_definition = await read_constraint_definition(session, check_name)
    return sorted(re.findall(r"'([^']*)'::text", str(check_definition)))


async def read_check_names(session: AsyncSession, table_name: str) -> list[str]:
    """Read the names of all CHECK constraints of a table in the database.

    Args:
        session: The session of the test.
        table_name: The table without its schema.

    Returns:
        The names, sorted.
    """
    result = await session.scalars(
        text(
            "SELECT pg_constraint.conname FROM pg_constraint "
            "JOIN pg_class ON pg_class.oid = pg_constraint.conrelid "
            "WHERE pg_class.relnamespace = 'public'::regnamespace "
            "AND pg_class.relname = :table_name AND pg_constraint.contype = 'c'"
        ),
        {"table_name": table_name},
    )
    return sorted(str(check_name) for check_name in result)


def read_model_check_names(table_name: str) -> list[str]:
    """Read the names of all CHECK constraints of a table in our model.

    Alembic does not compare CHECK constraints, so the tests compare the names.

    Args:
        table_name: The table without its schema.

    Returns:
        The names, sorted.
    """
    return sorted(
        str(constraint.name)
        for constraint in Base.metadata.tables[table_name].constraints
        if isinstance(constraint, CheckConstraint)
    )


async def read_row_level_security(
    session: AsyncSession, table_name: str
) -> RowLevelSecurity:
    """Read whether row level security is on, forced, and has policies.

    Args:
        session: The session of the test.
        table_name: The table without its schema.

    Returns:
        The three values. Compare them with `DENY_ALL_ROW_LEVEL_SECURITY`.
    """
    result = await session.execute(
        text(
            "SELECT relrowsecurity, relforcerowsecurity, "
            "(SELECT count(*) FROM pg_policies "
            "WHERE schemaname = 'public' AND tablename = :table_name) "
            "FROM pg_class WHERE relnamespace = 'public'::regnamespace "
            "AND relname = :table_name"
        ),
        {"table_name": table_name},
    )
    is_enabled, is_forced, policy_count = result.one()
    return RowLevelSecurity(
        is_enabled=is_enabled, is_forced=is_forced, policy_count=policy_count
    )
