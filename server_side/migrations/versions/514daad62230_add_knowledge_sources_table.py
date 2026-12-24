"""Add the table `knowledge_sources` (DATA_MODEL §3.3).

1. Create the table with its checks, foreign key and indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).
4. Connect `token_usages.knowledge_source_id` to the new table (DATA_MODEL §4).

Revision ID: 514daad62230
Revises: 8a57fd44357e
Create Date: 2026-12-24 10:15:29.059640
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "514daad62230"
down_revision: str | Sequence[str] | None = "8a57fd44357e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and trigger."""
    # The table (DATA_MODEL §3.3). The allowed values and limits are fixed text
    # here, so a later code change never changes this migration.
    op.create_table(
        "knowledge_sources",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("authority_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("storage_path", sa.Text(), nullable=True),
        sa.Column("text_content", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.Text(), nullable=True),
        sa.Column("indexing_status", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "work_start_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("last_indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_crawl_at", sa.DateTime(timezone=True), nullable=True),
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
            "source_type IN ('pdf', 'text', 'url')",
            name=op.f("ck_knowledge_sources_source_type_allowed_values"),
        ),
        sa.CheckConstraint(
            "indexing_status IN ('pending', 'processing', 'indexed', 'failed')",
            name=op.f("ck_knowledge_sources_indexing_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "error_code IN ('robots_disallowed', 'fetch_failed', 'no_text_layer', "
            "'empty_content', 'embedding_failed', 'internal_error')",
            name=op.f("ck_knowledge_sources_error_code_allowed_values"),
        ),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 1 AND 300",
            name=op.f("ck_knowledge_sources_title_length"),
        ),
        sa.CheckConstraint(
            "title = btrim(title)", name=op.f("ck_knowledge_sources_title_trimmed")
        ),
        # Each type has exactly its own kind of content.
        sa.CheckConstraint(
            "(source_url IS NOT NULL) = (source_type = 'url')",
            name=op.f("ck_knowledge_sources_source_url_set_exactly_for_url"),
        ),
        sa.CheckConstraint(
            "(storage_path IS NOT NULL) = (source_type = 'pdf')",
            name=op.f("ck_knowledge_sources_storage_path_set_exactly_for_pdf"),
        ),
        sa.CheckConstraint(
            "(text_content IS NOT NULL) = (source_type = 'text')",
            name=op.f("ck_knowledge_sources_text_content_set_exactly_for_text"),
        ),
        # `!` to `~` are the printable ASCII characters without the space. So a
        # character is always one byte, and the address always fits into the
        # unique index. An umlaut in a second spelling is refused too, or the
        # same page could be saved twice (MEMORY D-218).
        sa.CheckConstraint(
            "source_url ~ '^https://[!-~]+$'",
            name=op.f("ck_knowledge_sources_source_url_format"),
        ),
        sa.CheckConstraint(
            "char_length(source_url) <= 2000",
            name=op.f("ck_knowledge_sources_source_url_at_most_2000_characters"),
        ),
        sa.CheckConstraint(
            "storage_path <> ''",
            name=op.f("ck_knowledge_sources_storage_path_not_empty"),
        ),
        sa.CheckConstraint(
            "text_content <> ''",
            name=op.f("ck_knowledge_sources_text_content_not_empty"),
        ),
        sa.CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_knowledge_sources_content_hash_format"),
        ),
        sa.CheckConstraint(
            "(error_code IS NOT NULL) = (indexing_status = 'failed')",
            name=op.f("ck_knowledge_sources_error_code_set_exactly_when_failed"),
        ),
        sa.CheckConstraint(
            "next_crawl_at IS NULL OR source_type = 'url'",
            name=op.f("ck_knowledge_sources_next_crawl_at_only_for_url"),
        ),
        sa.CheckConstraint(
            "indexing_status <> 'indexed' "
            "OR (last_indexed_at IS NOT NULL AND content_hash IS NOT NULL)",
            name=op.f("ck_knowledge_sources_indexed_has_time_and_content_hash"),
        ),
        sa.ForeignKeyConstraint(
            ["authority_id"],
            ["authorities.id"],
            name=op.f("fk_knowledge_sources_authority_id_authorities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_sources")),
        # `knowledge_chunks` refers to both columns together, so a chunk always
        # has the authority of its source (DATA_MODEL §4).
        sa.UniqueConstraint(
            "id", "authority_id", name=op.f("uq_knowledge_sources_id_authority_id")
        ),
    )

    # One authority never has the same page twice, or the search would find
    # double chunks. The index starts with `authority_id`, so it also serves
    # the foreign key and the admin list (DATA_MODEL §7).
    op.create_index(
        op.f("uq_knowledge_sources_authority_id_source_url"),
        "knowledge_sources",
        ["authority_id", "source_url"],
        unique=True,
    )
    op.create_index(
        op.f("ix_knowledge_sources_next_crawl_at"),
        "knowledge_sources",
        ["next_crawl_at"],
        postgresql_where=sa.text("source_type = 'url'"),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.knowledge_sources ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.knowledge_sources "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_knowledge_sources "
        "BEFORE UPDATE ON public.knowledge_sources "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )

    # `add_token_usages_table` made the column and its index before this table
    # existed. A deleted source keeps its usage rows, because the cost stays
    # (DATA_MODEL §4).
    op.create_foreign_key(
        op.f("fk_token_usages_knowledge_source_id_knowledge_sources"),
        "token_usages",
        "knowledge_sources",
        ["knowledge_source_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Remove `knowledge_sources` and the foreign key that points to it."""
    # The foreign key goes first, because it needs the table. Dropping the
    # table also drops its constraints, indexes, trigger, row level security
    # and rights.
    op.drop_constraint(
        op.f("fk_token_usages_knowledge_source_id_knowledge_sources"),
        "token_usages",
        type_="foreignkey",
    )
    op.drop_table("knowledge_sources")

    # All sources are gone now, so their ids go too, as `SET NULL` does it.
    # With an old id left, the next upgrade could not add the foreign key.
    op.execute(
        "UPDATE public.token_usages SET knowledge_source_id = NULL "
        "WHERE knowledge_source_id IS NOT NULL"
    )
