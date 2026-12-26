"""Add the table `reply_previews` (DATA_MODEL §3.6).

1. Create the table with its checks and its foreign key.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).

Revision ID: c4a81f6e2d97
Revises: 7b3e92d05ac4
Create Date: 2026-12-26 21:12:40.306118
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "c4a81f6e2d97"
down_revision: str | Sequence[str] | None = "7b3e92d05ac4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, RLS and trigger."""
    op.create_table(
        "reply_previews",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("bengali_preview_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("open_questions_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("text_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("generation_status", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "work_start_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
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
            "generation_status IN ('queued', 'processing', 'ready', 'failed')",
            name=op.f("ck_reply_previews_generation_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "error_code IN ('invalid_llm_output', 'llm_unavailable', 'internal_error')",
            name=op.f("ck_reply_previews_error_code_allowed_values"),
        ),
        sa.CheckConstraint(
            "(error_code IS NOT NULL) = (generation_status = 'failed')",
            name=op.f("ck_reply_previews_error_code_set_exactly_when_failed"),
        ),
        sa.CheckConstraint(
            "(bengali_preview_encrypted IS NOT NULL) = (generation_status = 'ready')",
            name=op.f("ck_reply_previews_text_set_exactly_when_ready"),
        ),
        # A preview without an open question has an encrypted empty list.
        sa.CheckConstraint(
            "(open_questions_encrypted IS NOT NULL) = (generation_status = 'ready')",
            name=op.f("ck_reply_previews_open_questions_set_exactly_when_ready"),
        ),
        # The time decides whether a draft is outdated (MEMORY D-336).
        sa.CheckConstraint(
            "(text_changed_at IS NOT NULL) = (bengali_preview_encrypted IS NOT NULL)",
            name=op.f("ck_reply_previews_text_changed_at_set_exactly_with_text"),
        ),
        sa.ForeignKeyConstraint(
            ["letter_id"],
            ["letters.id"],
            name=op.f("fk_reply_previews_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reply_previews")),
        # One preview for each letter. Its index also serves the foreign key.
        sa.UniqueConstraint("letter_id", name=op.f("uq_reply_previews_letter_id")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.reply_previews ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.reply_previews "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_reply_previews "
        "BEFORE UPDATE ON public.reply_previews "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove `reply_previews`."""
    # Dropping the table also drops its constraints, trigger, row level
    # security and rights.
    op.drop_table("reply_previews")
