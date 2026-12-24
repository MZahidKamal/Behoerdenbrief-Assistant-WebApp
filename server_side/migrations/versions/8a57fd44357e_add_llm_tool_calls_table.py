"""Add the table `llm_tool_calls` (DATA_MODEL §3.4).

1. Create the table with its checks, foreign keys and indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers that reject every UPDATE and an early DELETE (§5, §9).

Revision ID: 8a57fd44357e
Revises: ff86ca8780a8
Create Date: 2026-12-24 07:23:49.698170
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "8a57fd44357e"
down_revision: str | Sequence[str] | None = "ff86ca8780a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and triggers."""
    # The table (DATA_MODEL §3.4, §5). The allowed values are fixed text here,
    # so a later code change never changes this migration. There is no
    # `updated_at`, because a row never changes. No column can hold the input
    # or the result of a tool (SECURITY §10a.1).
    op.create_table(
        "llm_tool_calls",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("caller_type", sa.Text(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=True),
        sa.Column("mcp_access_token_id", sa.Uuid(), nullable=True),
        sa.Column("operation_type", sa.Text(), nullable=True),
        sa.Column("tool_name", sa.Text(), nullable=False),
        sa.Column("round_number", sa.SmallInteger(), nullable=True),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("duration_milliseconds", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "caller_type IN ('application', 'mcp_http', 'mcp_local')",
            name=op.f("ck_llm_tool_calls_caller_type_allowed_values"),
        ),
        sa.CheckConstraint(
            "operation_type IN ('authority_recognition', 'chat_answer')",
            name=op.f("ck_llm_tool_calls_operation_type_allowed_values"),
        ),
        sa.CheckConstraint(
            "error_code IN ('invalid_tool_input', 'unknown_tool', 'not_found')",
            name=op.f("ck_llm_tool_calls_error_code_allowed_values"),
        ),
        # Only a step of our own AI belongs to a letter and has rounds. Only
        # MCP over HTTP has an access token.
        sa.CheckConstraint(
            "(transaction_id IS NOT NULL) = (caller_type = 'application')",
            name=op.f("ck_llm_tool_calls_transaction_id_set_exactly_for_application"),
        ),
        sa.CheckConstraint(
            "(mcp_access_token_id IS NOT NULL) = (caller_type = 'mcp_http')",
            name=op.f("ck_llm_tool_calls_mcp_access_token_id_set_exactly_for_mcp_http"),
        ),
        sa.CheckConstraint(
            "(operation_type IS NOT NULL) = (caller_type = 'application')",
            name=op.f("ck_llm_tool_calls_operation_type_set_exactly_for_application"),
        ),
        sa.CheckConstraint(
            "(round_number IS NOT NULL) = (caller_type = 'application')",
            name=op.f("ck_llm_tool_calls_round_number_set_exactly_for_application"),
        ),
        sa.CheckConstraint(
            "round_number >= 1",
            name=op.f("ck_llm_tool_calls_round_number_at_least_one"),
        ),
        sa.CheckConstraint(
            "duration_milliseconds >= 0",
            name=op.f("ck_llm_tool_calls_duration_milliseconds_not_negative"),
        ),
        sa.CheckConstraint(
            "succeeded = (error_code IS NULL)",
            name=op.f("ck_llm_tool_calls_succeeded_exactly_without_error_code"),
        ),
        # A model can invent a tool name with text of a letter in it. A
        # sentence never fits this form.
        sa.CheckConstraint(
            "tool_name ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$'",
            name=op.f("ck_llm_tool_calls_tool_name_format"),
        ),
        sa.CheckConstraint(
            "char_length(tool_name) <= 64",
            name=op.f("ck_llm_tool_calls_tool_name_at_most_64_characters"),
        ),
        # `IS NOT DISTINCT FROM` also works when there is no error code. With
        # `=` the result would be NULL, and a CHECK accepts NULL.
        sa.CheckConstraint(
            "(tool_name = 'unknown_tool') = "
            "(error_code IS NOT DISTINCT FROM 'unknown_tool')",
            name=op.f("ck_llm_tool_calls_tool_name_unknown_exactly_for_unknown_tool"),
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_llm_tool_calls_transaction_id_transactions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["mcp_access_token_id"],
            ["mcp_access_tokens.id"],
            name=op.f("fk_llm_tool_calls_mcp_access_token_id_mcp_access_tokens"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_tool_calls")),
    )

    # Debugging per transaction, MCP usage per token, statistics and the
    # retention job (DATA_MODEL §7).
    op.create_index(
        op.f("ix_llm_tool_calls_transaction_id"), "llm_tool_calls", ["transaction_id"]
    )
    op.create_index(
        op.f("ix_llm_tool_calls_mcp_access_token_id_created_at"),
        "llm_tool_calls",
        ["mcp_access_token_id", "created_at"],
    )
    op.create_index(
        op.f("ix_llm_tool_calls_tool_name_created_at"),
        "llm_tool_calls",
        ["tool_name", "created_at"],
    )
    op.create_index(
        op.f("ix_llm_tool_calls_created_at"), "llm_tool_calls", ["created_at"]
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.llm_tool_calls ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.llm_tool_calls "
        "FROM anon, authenticated, service_role"
    )

    # Tool calls are kept 1 year and never changed (DATA_MODEL §5).
    # `add_admin_audit_logs_table` created both functions.
    op.execute(
        "CREATE TRIGGER reject_delete_before_retention_period_on_llm_tool_calls "
        "BEFORE DELETE ON public.llm_tool_calls FOR EACH ROW "
        "EXECUTE FUNCTION public.reject_delete_before_retention_period('1 year')"
    )
    op.execute(
        "CREATE TRIGGER reject_update_on_llm_tool_calls "
        "BEFORE UPDATE ON public.llm_tool_calls "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )


def downgrade() -> None:
    """Remove `llm_tool_calls` with its indexes and triggers."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights. Both trigger functions stay, because
    # `admin_audit_logs` still uses them.
    op.drop_table("llm_tool_calls")
