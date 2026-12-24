"""Add the table `letter_translations` (DATA_MODEL §3.5).

1. Create the table. The id of the letter is its primary key.
2. Close the table for the Data API roles (DATA_MODEL §8).

It has no trigger. A new encryption key rewrites every encrypted value, so a
row can change (SECURITY §5.3).

Revision ID: fb81b5bbd5ca
Revises: a371501a9d81
Create Date: 2026-12-25 00:44:21.746076
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "fb81b5bbd5ca"
down_revision: str | Sequence[str] | None = "a371501a9d81"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its foreign key and RLS."""
    # The table (DATA_MODEL §3.5).
    op.create_table(
        "letter_translations",
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("translation_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # A deleted letter takes its translation with it (DATA_MODEL §4).
        sa.ForeignKeyConstraint(
            ["letter_id"],
            ["letters.id"],
            name=op.f("fk_letter_translations_letter_id_letters"),
            ondelete="CASCADE",
        ),
        # One translation per letter. The index also serves the foreign key.
        sa.PrimaryKeyConstraint("letter_id", name=op.f("pk_letter_translations")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.letter_translations ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.letter_translations "
        "FROM anon, authenticated, service_role"
    )


def downgrade() -> None:
    """Remove `letter_translations`."""
    # Dropping the table also drops its constraints, indexes, row level
    # security and rights.
    op.drop_table("letter_translations")
