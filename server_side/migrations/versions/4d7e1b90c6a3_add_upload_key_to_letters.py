"""Add `upload_key` and `files_stored_at` to `letters` (DATA_MODEL §3.5, §5).

1. Add the two columns. They stay empty in the rows that exist already.
2. Allow each key only once per user (§7).

Revision ID: 4d7e1b90c6a3
Revises: 9600fe0359f9
Create Date: 2026-12-26 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "4d7e1b90c6a3"
down_revision: str | Sequence[str] | None = "9600fe0359f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the two columns and the unique index."""
    # Both columns can be empty and have no default, so the rows that exist
    # already are not written again.
    op.add_column("letters", sa.Column("upload_key", sa.Uuid(), nullable=True))
    op.add_column(
        "letters",
        sa.Column("files_stored_at", sa.DateTime(timezone=True), nullable=True),
    )

    # One key gives one letter, also when two requests come at the same moment.
    op.create_index(
        "uq_letters_user_id_upload_key",
        "letters",
        ["user_id", "upload_key"],
        unique=True,
        postgresql_where=sa.text("upload_key IS NOT NULL"),
    )


def downgrade() -> None:
    """Remove the index and the two columns. The letters stay."""
    op.drop_index("uq_letters_user_id_upload_key", table_name="letters")
    op.drop_column("letters", "files_stored_at")
    op.drop_column("letters", "upload_key")
