"""Add `token_counts_complete` to `token_usages` (DATA_MODEL §3.4).

A call can cost money although nobody knows its tokens, for example after a
time limit. Its row has the count 0 and `false` here, so it never looks free.

Every row that exists already has its counts, so it gets `true`.

Revision ID: 6e0b3a92d7c4
Revises: 4d17c6b90fe2
Create Date: 2026-12-27 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "6e0b3a92d7c4"
down_revision: str | Sequence[str] | None = "4d17c6b90fe2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the column, with `true` in the rows that exist already."""
    op.add_column(
        "token_usages",
        sa.Column(
            "token_counts_complete",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    # The default was only for the old rows. From now on, every writer must say
    # it, or the database refuses the row.
    op.alter_column("token_usages", "token_counts_complete", server_default=None)


def downgrade() -> None:
    """Remove the column. The rows and their counts stay."""
    op.drop_column("token_usages", "token_counts_complete")
