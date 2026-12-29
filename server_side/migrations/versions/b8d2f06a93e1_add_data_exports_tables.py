"""Add the tables `data_exports` and `data_export_files` (DATA_MODEL §3.9).

1. Create both tables with their checks, foreign keys and indexes.
2. Close them for the Data API roles (DATA_MODEL §8).
3. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9). The files have
   no such column.

Revision ID: b8d2f06a93e1
Revises: e5a90c37b2d6
Create Date: 2026-12-29 14:05:21.480913
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "b8d2f06a93e1"
down_revision: str | Sequence[str] | None = "e5a90c37b2d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create both tables with their checks, RLS and trigger."""
    op.create_table(
        "data_exports",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("export_status", sa.Text(), nullable=False),
        sa.Column(
            "work_start_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "export_status IN ('queued', 'processing', 'ready', 'failed', 'expired')",
            name=op.f("ck_data_exports_export_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "error_code IN ('internal_error')",
            name=op.f("ck_data_exports_error_code_allowed_values"),
        ),
        sa.CheckConstraint(
            "(error_code IS NOT NULL) = (export_status = 'failed')",
            name=op.f("ck_data_exports_error_code_set_exactly_when_failed"),
        ),
        sa.CheckConstraint(
            "(expires_at IS NOT NULL) = (export_status IN ('ready', 'expired'))",
            name=op.f("ck_data_exports_expires_at_set_exactly_when_ready_or_expired"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_data_exports_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_exports")),
    )
    # The list of a user. It also serves the foreign key.
    op.create_index(
        "ix_data_exports_user_id_created_at", "data_exports", ["user_id", "created_at"]
    )
    # The daily job that deletes the files.
    op.create_index(op.f("ix_data_exports_expires_at"), "data_exports", ["expires_at"])
    # One export at a time for each user, also for two clicks at one moment.
    op.create_index(
        "uq_data_exports_open_export",
        "data_exports",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("export_status IN ('queued', 'processing')"),
    )

    op.create_table(
        "data_export_files",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("data_export_id", sa.Uuid(), nullable=False),
        sa.Column("part_number", sa.Integer(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "part_number >= 1", name=op.f("ck_data_export_files_part_number_from_one")
        ),
        sa.CheckConstraint(
            "size_bytes > 0", name=op.f("ck_data_export_files_size_bytes_above_zero")
        ),
        sa.CheckConstraint(
            "storage_path <> ''",
            name=op.f("ck_data_export_files_storage_path_not_empty"),
        ),
        sa.ForeignKeyConstraint(
            ["data_export_id"],
            ["data_exports.id"],
            name=op.f("fk_data_export_files_data_export_id_data_exports"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_export_files")),
        # Checked at the end of a statement, because one UPDATE turns the
        # numbers round. Its index also serves the foreign key.
        sa.UniqueConstraint(
            "data_export_id",
            "part_number",
            name="uq_data_export_files_data_export_id_part_number",
            deferrable=True,
            initially="IMMEDIATE",
        ),
        # Two rows never share a file.
        sa.UniqueConstraint(
            "storage_path", name=op.f("uq_data_export_files_storage_path")
        ),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    for table_name in ("data_exports", "data_export_files"):
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON TABLE public.{table_name} "
            "FROM anon, authenticated, service_role"
        )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_data_exports "
        "BEFORE UPDATE ON public.data_exports "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove both tables, the files first."""
    # Dropping a table also drops its constraints, indexes, trigger, row level
    # security and rights.
    op.drop_table("data_export_files")
    op.drop_table("data_exports")
