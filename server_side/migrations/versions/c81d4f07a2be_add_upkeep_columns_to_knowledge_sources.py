"""Add two columns for the upkeep of `knowledge_sources` (DATA_MODEL §3.3).

1. `embedding_model`: which provider and model made the vectors of the source.
2. `documents_kept_since`: since when a linked PDF lives only from old chunks.

Both stay empty in the rows that exist already.

Revision ID: c81d4f07a2be
Revises: b27c5e90d14f
Create Date: 2026-12-26 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "c81d4f07a2be"
down_revision: str | Sequence[str] | None = "b27c5e90d14f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the two columns with their rules."""
    # The columns can be empty and have no default, so the rows that exist
    # already are not written again.
    op.add_column(
        "knowledge_sources", sa.Column("embedding_model", sa.Text(), nullable=True)
    )
    op.add_column(
        "knowledge_sources",
        sa.Column("documents_kept_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_knowledge_sources_embedding_model_not_empty"),
        "knowledge_sources",
        "embedding_model <> ''",
    )
    op.create_check_constraint(
        op.f("ck_knowledge_sources_documents_kept_since_only_for_url"),
        "knowledge_sources",
        "documents_kept_since IS NULL OR source_type = 'url'",
    )


def downgrade() -> None:
    """Remove the two columns. The sources and chunks stay."""
    # Postgres removes the rules of a column together with the column.
    op.drop_column("knowledge_sources", "documents_kept_since")
    op.drop_column("knowledge_sources", "embedding_model")
