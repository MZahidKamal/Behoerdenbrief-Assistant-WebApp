"""Add what the change of the encryption key needs (DATA_MODEL §3.5, §3.13).

1. `letter_pages.file_key_version`: the key that encrypted the file.
2. `pending_file_deletions.not_before`: a file that must stay for a while.

Revision ID: e2b7c94f1a58
Revises: c6f4a18d3b27
Create Date: 2026-12-29 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "e2b7c94f1a58"
down_revision: str | Sequence[str] | None = "c6f4a18d3b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the two columns and the rule for the key version."""
    # Both columns can be empty and have no default, so the rows that exist
    # already are not written again. Nobody knows the key of an old file.
    op.add_column(
        "letter_pages", sa.Column("file_key_version", sa.Integer(), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_letter_pages_file_key_version_between_1_and_255"),
        "letter_pages",
        "file_key_version BETWEEN 1 AND 255",
    )
    op.add_column(
        "pending_file_deletions",
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Remove the two columns. The pages and the waiting files stay."""
    op.drop_column("pending_file_deletions", "not_before")
    op.drop_constraint(
        op.f("ck_letter_pages_file_key_version_between_1_and_255"),
        "letter_pages",
        type_="check",
    )
    op.drop_column("letter_pages", "file_key_version")
