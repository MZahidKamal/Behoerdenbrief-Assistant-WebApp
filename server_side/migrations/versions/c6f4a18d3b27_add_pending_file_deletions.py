"""Save the outside work that a deletion leaves behind (DATA_MODEL §3.1, §3.13).

1. Create the table `pending_file_deletions` and close it for the Data API roles
   (DATA_MODEL §8).
2. Add `users.login_disabled_at` with its check and the index of its job.

Revision ID: c6f4a18d3b27
Revises: b8d2f06a93e1
Create Date: 2026-12-29 18:22:47.310562
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "c6f4a18d3b27"
down_revision: str | Sequence[str] | None = "b8d2f06a93e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks and RLS, then add the column."""
    op.create_table(
        "pending_file_deletions",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("bucket_name", sa.Text(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("first_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "bucket_name IN ('letters', 'replies', 'sources', 'exports')",
            name=op.f("ck_pending_file_deletions_bucket_name_allowed_values"),
        ),
        sa.CheckConstraint(
            "storage_path <> ''",
            name=op.f("ck_pending_file_deletions_storage_path_not_empty"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pending_file_deletions")),
        # Two rows never name the same file.
        sa.UniqueConstraint(
            "bucket_name",
            "storage_path",
            name="uq_pending_file_deletions_bucket_name_storage_path",
        ),
    )
    # The hourly job looks for rows that are old enough.
    op.create_index(
        op.f("ix_pending_file_deletions_created_at"),
        "pending_file_deletions",
        ["created_at"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.pending_file_deletions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.pending_file_deletions "
        "FROM anon, authenticated, service_role"
    )

    op.add_column(
        "users",
        sa.Column("login_disabled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_users_login_disabled_only_when_deleted"),
        "users",
        "login_disabled_at IS NULL OR account_status IN ('deleted', 'purged')",
    )
    op.create_index(
        "ix_users_login_not_disabled",
        "users",
        ["deleted_at"],
        postgresql_where=sa.text(
            "account_status = 'deleted' AND login_disabled_at IS NULL"
        ),
    )


def downgrade() -> None:
    """Remove the column and the table.

    Files that still wait are forgotten. Run the job `delete_pending_files`
    until the table is empty before you go back.
    """
    op.drop_index("ix_users_login_not_disabled", table_name="users")
    op.drop_constraint(
        op.f("ck_users_login_disabled_only_when_deleted"), "users", type_="check"
    )
    op.drop_column("users", "login_disabled_at")
    # Dropping a table also drops its constraints, index, row level security
    # and rights.
    op.drop_table("pending_file_deletions")
