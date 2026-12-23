"""Add the table `mcp_access_tokens` (DATA_MODEL §3.11).

1. Create the table with its checks, the unique hash and the foreign key.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers for `updated_at` and against every DELETE (§5, §9).

Revision ID: 297bace54d14
Revises: 146b17adb3ec
Create Date: 2026-12-23 23:14:04.501133
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "297bace54d14"
down_revision: str | Sequence[str] | None = "146b17adb3ec"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, index, RLS and triggers."""
    # Only the SHA-256 hash and the first 8 characters of a token are stored
    # (DATA_MODEL §3.11). A full token does not fit the check of the hash, so
    # it can never be stored there by mistake. The limits of `partner_name`
    # come from API_DESIGN §1.12.
    op.create_table(
        "mcp_access_tokens",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("partner_name", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("token_prefix", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_admin_user_id", sa.Uuid(), nullable=False),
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
            "char_length(partner_name) BETWEEN 1 AND 100",
            name=op.f("ck_mcp_access_tokens_partner_name_length"),
        ),
        sa.CheckConstraint(
            "partner_name = btrim(partner_name)",
            name=op.f("ck_mcp_access_tokens_partner_name_trimmed"),
        ),
        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_mcp_access_tokens_token_hash_format"),
        ),
        sa.CheckConstraint(
            "char_length(token_prefix) = 8",
            name=op.f("ck_mcp_access_tokens_token_prefix_length"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_admin_user_id"],
            ["users.id"],
            name=op.f("fk_mcp_access_tokens_created_by_admin_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mcp_access_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_mcp_access_tokens_token_hash")),
    )

    # Foreign keys are always indexed (DATA_MODEL §1).
    op.create_index(
        op.f("ix_mcp_access_tokens_created_by_admin_user_id"),
        "mcp_access_tokens",
        ["created_by_admin_user_id"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.mcp_access_tokens ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.mcp_access_tokens "
        "FROM anon, authenticated, service_role"
    )

    # Tokens are revoked, never deleted (DATA_MODEL §5). `add_transactions_table`
    # created the shared function `reject_delete()`.
    op.execute(
        "CREATE TRIGGER set_updated_at_on_mcp_access_tokens "
        "BEFORE UPDATE ON public.mcp_access_tokens "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER reject_delete_on_mcp_access_tokens "
        "BEFORE DELETE ON public.mcp_access_tokens "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_delete()"
    )


def downgrade() -> None:
    """Remove `mcp_access_tokens` with its index and triggers."""
    # Dropping the table also drops its constraints, index, triggers, row level
    # security and rights. `reject_delete()` stays: `transactions` still uses it.
    op.drop_table("mcp_access_tokens")
