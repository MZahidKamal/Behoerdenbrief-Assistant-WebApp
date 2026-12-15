"""Add the table `admin_audit_logs` (DATA_MODEL §3.10).

1. Create the table with its check, the foreign key and two indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Create two shared trigger functions and close them for the Data API roles.
4. Attach the triggers that reject every UPDATE and an early DELETE (§5).

Revision ID: d02202277414
Revises: ffb515687ccf
Create Date: 2026-12-14 22:22:16.719213
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers, used by Alembic.
revision: str = "d02202277414"
down_revision: str | Sequence[str] | None = "ffb515687ccf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its check, indexes, RLS, functions and triggers."""
    # The table (DATA_MODEL §3.10, §5). The allowed values are fixed text here,
    # so a later code change never changes this migration.
    op.create_table(
        "admin_audit_logs",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("admin_user_id", sa.Uuid(), nullable=False),
        sa.Column("action_type", sa.Text(), nullable=False),
        sa.Column("target_table", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Text(), nullable=True),
        sa.Column("change_details", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action_type IN ('create', 'update', 'delete', 'view')",
            name=op.f("ck_admin_audit_logs_action_type_allowed_values"),
        ),
        sa.ForeignKeyConstraint(
            ["admin_user_id"],
            ["users.id"],
            name=op.f("fk_admin_audit_logs_admin_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admin_audit_logs")),
    )
    # Explicit names: the naming convention would name only the first column
    # (DATA_MODEL §7). The first index also serves the foreign key.
    op.create_index(
        op.f("ix_admin_audit_logs_admin_user_id_created_at"),
        "admin_audit_logs",
        ["admin_user_id", "created_at"],
    )
    op.create_index(
        op.f("ix_admin_audit_logs_target_table_target_id"),
        "admin_audit_logs",
        ["target_table", "target_id"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.admin_audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.admin_audit_logs "
        "FROM anon, authenticated, service_role"
    )

    # Shared trigger functions (DATA_MODEL §5). `search_path = ''` and full
    # names: an object with the same name in another schema is never used.
    # The retention period comes as the trigger argument, e.g. '2 years'.
    op.execute(
        """
        CREATE FUNCTION public.reject_delete_before_retention_period()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        BEGIN
            IF OLD.created_at > pg_catalog.now() - TG_ARGV[0]::pg_catalog.interval
            THEN
                RAISE EXCEPTION '% rows are kept for %', TG_TABLE_NAME, TG_ARGV[0];
            END IF;
            RETURN OLD;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION public.reject_update()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        BEGIN
            RAISE EXCEPTION '% rows cannot be changed', TG_TABLE_NAME;
        END;
        $$
        """
    )
    # Postgres gives EXECUTE on a new function to PUBLIC (MEMORY D-175).
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_delete_before_retention_period() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_update() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )

    # Admin audit logs are kept 2 years and never changed (DATA_MODEL §5).
    op.execute(
        "CREATE TRIGGER reject_delete_before_retention_period_on_admin_audit_logs "
        "BEFORE DELETE ON public.admin_audit_logs FOR EACH ROW "
        "EXECUTE FUNCTION public.reject_delete_before_retention_period('2 years')"
    )
    op.execute(
        "CREATE TRIGGER reject_update_on_admin_audit_logs "
        "BEFORE UPDATE ON public.admin_audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )


def downgrade() -> None:
    """Remove `admin_audit_logs` and its two trigger functions."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights; then no trigger uses the functions.
    op.drop_table("admin_audit_logs")
    op.execute("DROP FUNCTION public.reject_update()")
    op.execute("DROP FUNCTION public.reject_delete_before_retention_period()")
