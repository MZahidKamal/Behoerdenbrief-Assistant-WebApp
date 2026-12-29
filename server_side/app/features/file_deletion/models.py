"""Table model of the `file_deletion` feature (DATA_MODEL §3.13).

Row level security and the revoke exist only in the migration.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, build_allowed_values_check
from app.integrations.storage.base import StorageBucket


class PendingFileDeletion(Base):
    """One stored file that must be deleted.

    The row is saved in the same transaction that deletes the last row that
    knew the file. It has no foreign key, because its letter is already gone.
    The path holds the id of the user: never log it and never show it.
    """

    __tablename__ = "pending_file_deletions"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("bucket_name", StorageBucket),
            name="bucket_name_allowed_values",
        ),
        CheckConstraint("storage_path <> ''", name="storage_path_not_empty"),
        # An explicit name: the naming convention names only the first column.
        UniqueConstraint(
            "bucket_name",
            "storage_path",
            name="uq_pending_file_deletions_bucket_name_storage_path",
        ),
    )

    # `eager_defaults`: INSERT and UPDATE read the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    bucket_name: Mapped[str] = mapped_column(Text)
    storage_path: Mapped[str] = mapped_column(Text)
    # When the file was deleted for the first time; empty until then.
    first_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The file must stay until then, because somebody can still read it. Empty
    # means that it can go at once.
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), index=True
    )
