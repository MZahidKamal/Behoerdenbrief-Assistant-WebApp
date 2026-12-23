"""The table `auth.mfa_factors` of Supabase Auth, rebuilt in the TestDB.

The TestDB has no Supabase Auth, so it has no schema `auth`. The app reads
this table to learn whether a user has 2FA (MEMORY D-211). The test setup
creates it after the migrations, with only the columns that the app reads.
"""

from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

# Nothing is dropped here, so a wrong database could never lose its table.
# The status has the same enum type as in Supabase: Postgres does not compare
# an enum with a text parameter, and a test must notice that.
CREATE_MFA_FACTORS_STATEMENTS: Final = (
    "CREATE SCHEMA IF NOT EXISTS auth",
    """
    DO $$
    BEGIN
        CREATE TYPE auth.factor_status AS ENUM ('unverified', 'verified');
    EXCEPTION
        WHEN duplicate_object THEN NULL;
    END
    $$
    """,
    """
    CREATE TABLE IF NOT EXISTS auth.mfa_factors (
        user_id uuid NOT NULL,
        status auth.factor_status NOT NULL
    )
    """,
)


async def empty_mfa_factors(connection: AsyncConnection) -> None:
    """Delete all 2FA factors of the TestDB.

    `empty_application_tables` empties only the schema `public`.

    Args:
        connection: An open connection to the TestDB. The caller commits.
    """
    await connection.execute(text("DELETE FROM auth.mfa_factors"))


async def save_mfa_factor(engine: AsyncEngine, user_id: UUID, status: str) -> None:
    """Save one 2FA factor, as Supabase Auth would.

    Args:
        engine: The engine for the TestDB.
        user_id: The owner of the factor.
        status: `verified` after a good code, `unverified` during the setup.
    """
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO auth.mfa_factors (user_id, status) "
                "VALUES (:user_id, CAST(:status AS auth.factor_status))"
            ),
            {"user_id": user_id, "status": status},
        )
