"""Add the table `reactivation_codes` (DATA_MODEL §3.1).

1. Create the table with its checks, the unique user id and the foreign key.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).

Revision ID: 4319e282d8ab
Revises: 5e93c88baaae
Create Date: 2026-12-12 23:19:28.124118
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "4319e282d8ab"
down_revision: str | Sequence[str] | None = "5e93c88baaae"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create `reactivation_codes` with its checks, RLS and trigger."""
    # The table (DATA_MODEL §3.1, MEMORY D-196): one row per user. The rules
    # are fixed text here, so a later code change never changes this migration.
    op.create_table(
        "reactivation_codes",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "failed_attempt_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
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
            "code_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_reactivation_codes_code_hash_format"),
        ),
        sa.CheckConstraint(
            "failed_attempt_count >= 0",
            name=op.f("ck_reactivation_codes_failed_attempt_count_not_negative"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_reactivation_codes_expires_after_created"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_reactivation_codes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reactivation_codes")),
        sa.UniqueConstraint("user_id", name=op.f("uq_reactivation_codes_user_id")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058, D-196).
    op.execute("ALTER TABLE public.reactivation_codes ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.reactivation_codes "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_reactivation_codes "
        "BEFORE UPDATE ON public.reactivation_codes "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove `reactivation_codes`."""
    # Dropping the table also drops its constraints, trigger, row level
    # security and rights.
    op.drop_table("reactivation_codes")
