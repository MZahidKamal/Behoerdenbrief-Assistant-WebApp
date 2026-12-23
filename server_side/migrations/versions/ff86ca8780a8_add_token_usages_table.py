"""Add the table `token_usages` (DATA_MODEL §3.4).

1. Create the table with its checks, foreign keys and indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the trigger against every DELETE (§5, §9).

Revision ID: ff86ca8780a8
Revises: 297bace54d14
Create Date: 2026-12-23 23:16:21.265694
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "ff86ca8780a8"
down_revision: str | Sequence[str] | None = "297bace54d14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and trigger."""
    # The table (DATA_MODEL §3.4, §5). The allowed values are fixed text here,
    # so a later code change never changes this migration. There is no
    # `updated_at`, because our code never changes a row. `used_fallback` has
    # no default, so the caller must always say which model answered.
    # `knowledge_source_id` has no foreign key yet: T-167 creates the table
    # `knowledge_sources` and adds it (MEMORY D-216).
    op.create_table(
        "token_usages",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("transaction_id", sa.Uuid(), nullable=True),
        sa.Column("knowledge_source_id", sa.Uuid(), nullable=True),
        sa.Column("mcp_access_token_id", sa.Uuid(), nullable=True),
        sa.Column("operation_type", sa.Text(), nullable=False),
        sa.Column("provider_name", sa.Text(), nullable=False),
        sa.Column("model_name", sa.Text(), nullable=False),
        sa.Column("used_fallback", sa.Boolean(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=True),
        sa.Column("tool_round_number", sa.SmallInteger(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "operation_type IN ('letter_reading', 'translation', "
            "'authority_recognition', 'explanation', 'reply_preview', "
            "'chat_answer', 'german_letter', 'retrieval_query', "
            "'knowledge_ingestion', 'mcp_query')",
            name=op.f("ck_token_usages_operation_type_allowed_values"),
        ),
        # A letter pays for its calls through its transaction. Ingestion and
        # MCP searches belong to no user, so they never have one.
        sa.CheckConstraint(
            "(transaction_id IS NULL) = "
            "(operation_type IN ('knowledge_ingestion', 'mcp_query'))",
            name=op.f("ck_token_usages_transaction_id_matches_operation_type"),
        ),
        sa.CheckConstraint(
            "knowledge_source_id IS NULL OR operation_type = 'knowledge_ingestion'",
            name=op.f("ck_token_usages_knowledge_source_id_only_for_ingestion"),
        ),
        sa.CheckConstraint(
            "mcp_access_token_id IS NULL OR operation_type = 'mcp_query'",
            name=op.f("ck_token_usages_mcp_access_token_id_only_for_mcp_query"),
        ),
        # An embedding call has no prompt; every other call has one (RAG §7.1).
        sa.CheckConstraint(
            "(prompt_version IS NULL) = (operation_type IN "
            "('retrieval_query', 'knowledge_ingestion', 'mcp_query'))",
            name=op.f("ck_token_usages_prompt_version_missing_only_for_embeddings"),
        ),
        sa.CheckConstraint(
            "tool_round_number >= 1",
            name=op.f("ck_token_usages_tool_round_number_at_least_one"),
        ),
        sa.CheckConstraint(
            "input_tokens >= 0", name=op.f("ck_token_usages_input_tokens_not_negative")
        ),
        sa.CheckConstraint(
            "output_tokens >= 0",
            name=op.f("ck_token_usages_output_tokens_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_token_usages_transaction_id_transactions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["mcp_access_token_id"],
            ["mcp_access_tokens.id"],
            name=op.f("fk_token_usages_mcp_access_token_id_mcp_access_tokens"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_token_usages")),
    )

    # Token totals per transaction, ingestion cost, MCP cost per token and the
    # admin statistics (DATA_MODEL §7).
    op.create_index(
        op.f("ix_token_usages_transaction_id"), "token_usages", ["transaction_id"]
    )
    op.create_index(
        op.f("ix_token_usages_knowledge_source_id"),
        "token_usages",
        ["knowledge_source_id"],
    )
    op.create_index(
        op.f("ix_token_usages_mcp_access_token_id"),
        "token_usages",
        ["mcp_access_token_id"],
    )
    op.create_index(
        op.f("ix_token_usages_operation_type_created_at"),
        "token_usages",
        ["operation_type", "created_at"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.token_usages ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.token_usages FROM anon, authenticated, service_role"
    )

    # Token usages are never deleted (DATA_MODEL §5). There is no trigger
    # against updates: when a knowledge source is deleted, `SET NULL` updates
    # its rows. `add_transactions_table` created the function.
    op.execute(
        "CREATE TRIGGER reject_delete_on_token_usages "
        "BEFORE DELETE ON public.token_usages "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_delete()"
    )


def downgrade() -> None:
    """Remove `token_usages` with its indexes and trigger."""
    # Dropping the table also drops its constraints, indexes, trigger, row
    # level security and rights. `reject_delete()` stays: two other tables
    # still use it.
    op.drop_table("token_usages")
