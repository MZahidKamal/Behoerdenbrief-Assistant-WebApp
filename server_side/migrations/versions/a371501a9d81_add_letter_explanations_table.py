"""Add the table `letter_explanations` (DATA_MODEL §3.5).

1. Create the table with its checks, foreign key and unique rule.
2. Close the table for the Data API roles (DATA_MODEL §8).

It has no trigger. A new encryption key rewrites every encrypted value, so a
row can change (SECURITY §5.3).

Revision ID: a371501a9d81
Revises: 2553c16cba4d
Create Date: 2026-12-25 00:44:05.662726
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers, used by Alembic.
revision: str = "a371501a9d81"
down_revision: str | Sequence[str] | None = "2553c16cba4d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, unique rule and RLS."""
    # The table (DATA_MODEL §3.5). The allowed values are fixed text here, so a
    # later code change never changes this migration.
    op.create_table(
        "letter_explanations",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("summary_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("required_actions_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("uncertainty_note_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("confidence_level", sa.Text(), nullable=False),
        sa.Column("source_references", postgresql.JSONB(), nullable=False),
        sa.Column("reply_needed_reason_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("is_uncertain", sa.Boolean(), nullable=False),
        sa.Column("official_sources_found", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "confidence_level IN ('high', 'medium', 'low')",
            name=op.f("ck_letter_explanations_confidence_level_allowed_values"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(source_references) = 'array'",
            name=op.f("ck_letter_explanations_source_references_is_array"),
        ),
        # A weak explanation always has its warning (RAG §8.2).
        sa.CheckConstraint(
            "is_uncertain OR (confidence_level <> 'low' AND official_sources_found)",
            name=op.f("ck_letter_explanations_uncertain_when_low_or_without_sources"),
        ),
        # A deleted letter takes its explanation with it (DATA_MODEL §4).
        sa.ForeignKeyConstraint(
            ["letter_id"],
            ["letters.id"],
            name=op.f("fk_letter_explanations_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_letter_explanations")),
        # The index of this rule also serves the foreign key.
        sa.UniqueConstraint("letter_id", name=op.f("uq_letter_explanations_letter_id")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.letter_explanations ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.letter_explanations "
        "FROM anon, authenticated, service_role"
    )


def downgrade() -> None:
    """Remove `letter_explanations`."""
    # Dropping the table also drops its constraints, indexes, row level
    # security and rights.
    op.drop_table("letter_explanations")
