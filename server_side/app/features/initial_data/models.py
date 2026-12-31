"""Table model of the `initial_data` feature (DATA_MODEL §12).

Row level security, the revoke and the trigger exist only in the migration.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.features.initial_data.constants import (
    AUTHORITY_SEED_KEY_PATTERN,
    SEED_KEY_MAX_CHARACTERS,
    SOURCE_SEED_KEY_PATTERN,
)


class SeedRecord(Base):
    """One entry of the seed file that was inserted or found once.

    A recorded key is never inserted again. So a row that an admin renamed,
    changed or deleted does not come back with the next deployment. The row id
    has no foreign key: the record must outlive its row.
    """

    __tablename__ = "seed_records"
    __table_args__ = (
        CheckConstraint(
            f"seed_key ~ '{AUTHORITY_SEED_KEY_PATTERN}' "
            f"OR seed_key ~ '{SOURCE_SEED_KEY_PATTERN}'",
            name="seed_key_form",
        ),
        CheckConstraint(
            f"char_length(seed_key) <= {SEED_KEY_MAX_CHARACTERS}",
            name="seed_key_at_most_100_characters",
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    seed_key: Mapped[str] = mapped_column(Text, primary_key=True)
    row_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
