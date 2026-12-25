"""Add the table `letter_pages` (DATA_MODEL §3.5).

1. Create the table with its checks, foreign key and unique rules.
2. Close the table for the Data API roles (DATA_MODEL §8).

It has no trigger. The background work replaces an image by its cleaned copy,
so a row can change (DATA_MODEL §1).

Revision ID: 2553c16cba4d
Revises: 9c5951e0c135
Create Date: 2026-12-25 00:37:23.110068
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "2553c16cba4d"
down_revision: str | Sequence[str] | None = "9c5951e0c135"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, unique rules and RLS."""
    # The table (DATA_MODEL §3.5). The allowed values and limits are fixed text
    # here, so a later code change never changes this migration.
    op.create_table(
        "letter_pages",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "page_number BETWEEN 1 AND 10",
            name=op.f("ck_letter_pages_page_number_between_1_and_10"),
        ),
        sa.CheckConstraint(
            "content_type IN ('image/jpeg', 'image/png', 'image/heic', "
            "'application/pdf')",
            name=op.f("ck_letter_pages_content_type_allowed_values"),
        ),
        sa.CheckConstraint(
            "storage_path <> ''", name=op.f("ck_letter_pages_storage_path_not_empty")
        ),
        # A deleted letter takes its pages with it (DATA_MODEL §4).
        sa.ForeignKeyConstraint(
            ["letter_id"],
            ["letters.id"],
            name=op.f("fk_letter_pages_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_letter_pages")),
        # The index of this rule also serves the foreign key (DATA_MODEL §7).
        sa.UniqueConstraint(
            "letter_id",
            "page_number",
            name=op.f("uq_letter_pages_letter_id_page_number"),
        ),
        # Two rows never share one file, or deleting one letter would take a
        # page from another.
        sa.UniqueConstraint("storage_path", name=op.f("uq_letter_pages_storage_path")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.letter_pages ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.letter_pages FROM anon, authenticated, service_role"
    )


def downgrade() -> None:
    """Remove `letter_pages`."""
    # Dropping the table also drops its constraints, indexes, row level
    # security and rights.
    op.drop_table("letter_pages")
