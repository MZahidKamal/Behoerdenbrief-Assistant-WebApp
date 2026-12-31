"""Database queries of the `initial_data` feature (DATA_MODEL §12)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.initial_data.models import SeedRecord


async def list_recorded_row_ids(database_session: AsyncSession) -> dict[str, UUID]:
    """Load every record of the seed.

    Args:
        database_session: The session of the seed.

    Returns:
        The id of the row by its seed key. The row itself can be gone.
    """
    seed_records = await database_session.scalars(select(SeedRecord))
    return {seed_record.seed_key: seed_record.row_id for seed_record in seed_records}


async def create_seed_record(
    database_session: AsyncSession, *, seed_key: str, row_id: UUID
) -> None:
    """Remember that this entry of the seed file has its row.

    Args:
        database_session: The session of the seed. The caller commits.
        seed_key: The fixed key of the entry.
        row_id: The id of the inserted or found row.
    """
    database_session.add(SeedRecord(seed_key=seed_key, row_id=row_id))
    await database_session.flush()
