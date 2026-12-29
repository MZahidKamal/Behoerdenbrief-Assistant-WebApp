"""Read the files that wait for their deletion (MEMORY D-178)."""

from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def read_pending_files(engine: AsyncEngine) -> set[tuple[str, str]]:
    """Read which files wait, straight from the table.

    Args:
        engine: The engine for the TestDB.

    Returns:
        The bucket and the path of each file.
    """
    async with engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT bucket_name, storage_path FROM pending_file_deletions")
        )
        return {(row.bucket_name, row.storage_path) for row in rows}


async def make_pending_files_older(engine: AsyncEngine, age: timedelta) -> None:
    """Move the start of all waiting files into the past.

    The database measures the age with its own clock, so a test clock cannot do
    this.

    Args:
        engine: The engine for the TestDB.
        age: How much older the rows become.
    """
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE pending_file_deletions "
                "SET created_at = created_at - CAST(:age AS interval)"
            ),
            {"age": age},
        )
