"""Add the vector table `knowledge_chunks` (DATA_MODEL §3.3, §6).

1. Create the table with its checks, foreign key and generated column.
2. Create the indexes for the vector search and the full-text search (§7).
3. Close the table for the Data API roles (DATA_MODEL §8).
4. Attach the trigger that rejects every UPDATE (DATA_MODEL §5, §9).

Revision ID: df32b4ffde89
Revises: 514daad62230
Create Date: 2026-12-24 10:23:24.154358
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers, used by Alembic.
revision: str = "df32b4ffde89"
down_revision: str | Sequence[str] | None = "514daad62230"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class EmbeddingColumnType(sa.types.UserDefinedType[object]):
    """The pgvector type with 768 numbers, with its full name.

    pgvector is in the schema `extensions` (`add_base_database_setup`). With
    the schema in the name, this migration works with every `search_path`.
    """

    cache_ok = True

    def get_col_spec(self, **_: object) -> str:
        """Return the type as SQL text."""
        return "extensions.vector(768)"


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and trigger."""
    # The table (DATA_MODEL §3.3). There is no `updated_at`, because a chunk
    # never changes: indexing deletes the old chunks and writes new ones.
    op.create_table(
        "knowledge_chunks",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("knowledge_source_id", sa.Uuid(), nullable=False),
        sa.Column("authority_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_position", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", EmbeddingColumnType(), nullable=False),
        # Postgres fills this column itself. The configuration has its full
        # name, so the words are always cut to their German stems.
        sa.Column(
            "content_search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('pg_catalog.german'::regconfig, content)", persisted=True
            ),
            nullable=False,
        ),
        sa.Column("document_url", sa.Text(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("section_title", sa.Text(), nullable=True),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "chunk_position >= 0",
            name=op.f("ck_knowledge_chunks_chunk_position_not_negative"),
        ),
        sa.CheckConstraint(
            "page_number >= 1",
            name=op.f("ck_knowledge_chunks_page_number_at_least_one"),
        ),
        sa.CheckConstraint(
            "token_count >= 1",
            name=op.f("ck_knowledge_chunks_token_count_at_least_one"),
        ),
        sa.CheckConstraint(
            "content <> ''", name=op.f("ck_knowledge_chunks_content_not_empty")
        ),
        # The search filters only by the authority of the chunk. A wrong value
        # would show the rules of another authority, so the pair must exist in
        # `knowledge_sources` (MEMORY D-218).
        sa.ForeignKeyConstraint(
            ["knowledge_source_id", "authority_id"],
            ["knowledge_sources.id", "knowledge_sources.authority_id"],
            name=op.f("fk_knowledge_chunks_knowledge_source_id_knowledge_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_chunks")),
        # Its index also serves the foreign key.
        sa.UniqueConstraint(
            "knowledge_source_id",
            "chunk_position",
            name=op.f("uq_knowledge_chunks_knowledge_source_id_chunk_position"),
        ),
    )

    # The filter, the vector search and the full-text search (DATA_MODEL §6,
    # §7). The operator class also has its full name.
    op.create_index(
        op.f("ix_knowledge_chunks_authority_id"), "knowledge_chunks", ["authority_id"]
    )
    op.create_index(
        op.f("ix_knowledge_chunks_embedding"),
        "knowledge_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "extensions.vector_cosine_ops"},
    )
    op.create_index(
        op.f("ix_knowledge_chunks_content_search_vector"),
        "knowledge_chunks",
        ["content_search_vector"],
        postgresql_using="gin",
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.knowledge_chunks ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.knowledge_chunks "
        "FROM anon, authenticated, service_role"
    )

    # `add_admin_audit_logs_table` created the function.
    op.execute(
        "CREATE TRIGGER reject_update_on_knowledge_chunks "
        "BEFORE UPDATE ON public.knowledge_chunks "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )


def downgrade() -> None:
    """Remove `knowledge_chunks` with its indexes and trigger."""
    # Dropping the table also drops its constraints, indexes, trigger, row
    # level security and rights. The trigger function and pgvector stay,
    # because other migrations created them.
    op.drop_table("knowledge_chunks")
