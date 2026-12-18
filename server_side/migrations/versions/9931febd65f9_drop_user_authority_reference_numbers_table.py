"""Drop the table `user_authority_reference_numbers` (DATA_MODEL §3.1, §9).

Reference numbers come from the letter headers now (MEMORY D-250, D-256).
Applied migrations are never edited, so this new migration removes the table
that `ffb515687ccf` created. The downgrade creates it again exactly as
`ffb515687ccf.upgrade()` did.

Revision ID: 9931febd65f9
Revises: d02202277414
Create Date: 2026-12-18 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "9931febd65f9"
down_revision: str | Sequence[str] | None = "d02202277414"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Remove `user_authority_reference_numbers`."""
    # Dropping the table also drops its constraints, index, trigger, row level
    # security and rights.
    op.drop_table("user_authority_reference_numbers")


def downgrade() -> None:
    """Create the table with its checks, index, RLS and trigger."""
    # The table (DATA_MODEL §3.1, MEMORY D-200): one number per user and
    # authority. The rules are fixed text here, so a later code change never
    # changes this migration.
    op.create_table(
        "user_authority_reference_numbers",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("authority_id", sa.Uuid(), nullable=False),
        sa.Column("reference_label", sa.Text(), nullable=False),
        sa.Column("reference_number_encrypted", sa.LargeBinary(), nullable=False),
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
            "char_length(reference_label) BETWEEN 1 AND 50",
            name=op.f("ck_user_authority_reference_numbers_reference_label_length"),
        ),
        sa.CheckConstraint(
            "reference_label = btrim(reference_label)",
            name=op.f("ck_user_authority_reference_numbers_reference_label_trimmed"),
        ),
        sa.ForeignKeyConstraint(
            ["authority_id"],
            ["authorities.id"],
            name=op.f("fk_user_authority_reference_numbers_authority_id_authorities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_authority_reference_numbers_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_authority_reference_numbers")),
        sa.UniqueConstraint(
            "user_id",
            "authority_id",
            name=op.f("uq_user_authority_reference_numbers_user_id_authority_id"),
        ),
    )
    # Deleting an authority checks this table by `authority_id` (`RESTRICT`).
    op.create_index(
        op.f("ix_user_authority_reference_numbers_authority_id"),
        "user_authority_reference_numbers",
        ["authority_id"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058, D-200).
    op.execute(
        "ALTER TABLE public.user_authority_reference_numbers ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.user_authority_reference_numbers "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_user_authority_reference_numbers "
        "BEFORE UPDATE ON public.user_authority_reference_numbers "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )
