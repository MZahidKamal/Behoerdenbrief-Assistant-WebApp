"""Table models of the `admin` feature (DATA_MODEL §3.10, §10).

A model describes its table, so Alembic can compare it with the database. The
migration `add_admin_audit_logs_table` creates the table. Row level security,
the revoke, the trigger functions and the triggers exist only there.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, build_allowed_values_check
from app.features.admin.constants import AdminAuditActionType


class AdminAuditLog(Base):
    """One admin action, kept for 2 years (DATA_MODEL §3.10, §5).

    The rows never change: the triggers in the migration reject every UPDATE,
    and every DELETE of a row younger than 2 years. `change_details` never
    holds personal data or letter content.
    """

    __tablename__ = "admin_audit_logs"
    __table_args__ = (
        CheckConstraint(
            build_allowed_values_check("action_type", AdminAuditActionType),
            name="action_type_allowed_values",
        ),
        # Explicit names: the naming convention would name only the first column.
        Index(
            "ix_admin_audit_logs_admin_user_id_created_at",
            "admin_user_id",
            "created_at",
        ),
        Index(
            "ix_admin_audit_logs_target_table_target_id",
            "target_table",
            "target_id",
        ),
    )

    # `eager_defaults`: INSERT reads the database values back at once.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # The `(admin_user_id, created_at)` index also serves this foreign key.
    admin_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    action_type: Mapped[str] = mapped_column(Text)
    target_table: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(Text)
    change_details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
