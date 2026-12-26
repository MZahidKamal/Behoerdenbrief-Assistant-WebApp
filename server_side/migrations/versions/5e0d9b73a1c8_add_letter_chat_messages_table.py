"""Add the table `letter_chat_messages` (DATA_MODEL §3.6).

1. Create the table with its checks, its foreign key and its indexes.
2. Close the table and its sequence for the Data API roles (DATA_MODEL §8).
3. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).

Revision ID: 5e0d9b73a1c8
Revises: c4a81f6e2d97
Create Date: 2026-12-26 21:48:05.771902
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers, used by Alembic.
revision: str = "5e0d9b73a1c8"
down_revision: str | Sequence[str] | None = "c4a81f6e2d97"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and trigger."""
    op.create_table(
        "letter_chat_messages",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        # The database always makes this number. It orders the messages, because
        # a question and its answer have the same `created_at` (MEMORY D-336).
        sa.Column(
            "message_sequence",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("sender_role", sa.Text(), nullable=False),
        sa.Column("chat_kind", sa.Text(), nullable=False),
        sa.Column("message_text_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("processing_status", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "work_start_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("preview_was_updated", sa.Boolean(), nullable=False),
        sa.Column("answer_basis", sa.Text(), nullable=True),
        sa.Column("source_references", postgresql.JSONB(), nullable=False),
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
            "sender_role IN ('user', 'assistant')",
            name=op.f("ck_letter_chat_messages_sender_role_allowed_values"),
        ),
        sa.CheckConstraint(
            "chat_kind IN ('explanation', 'reply')",
            name=op.f("ck_letter_chat_messages_chat_kind_allowed_values"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('queued', 'processing', 'ready', 'failed')",
            name=op.f("ck_letter_chat_messages_processing_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "answer_basis IN ('official_sources', 'letter', 'both', 'not_found')",
            name=op.f("ck_letter_chat_messages_answer_basis_allowed_values"),
        ),
        sa.CheckConstraint(
            "error_code IN ('invalid_llm_output', 'llm_unavailable', 'internal_error')",
            name=op.f("ck_letter_chat_messages_error_code_allowed_values"),
        ),
        sa.CheckConstraint(
            "(error_code IS NOT NULL) = (processing_status = 'failed')",
            name=op.f("ck_letter_chat_messages_error_code_set_exactly_when_failed"),
        ),
        # Nothing works on a message of the user.
        sa.CheckConstraint(
            "sender_role <> 'user' OR processing_status = 'ready'",
            name=op.f("ck_letter_chat_messages_user_message_is_ready"),
        ),
        sa.CheckConstraint(
            "sender_role <> 'user' OR work_start_count = 0",
            name=op.f("ck_letter_chat_messages_user_message_has_no_work_start"),
        ),
        sa.CheckConstraint(
            "(message_text_encrypted IS NOT NULL) = (processing_status = 'ready')",
            name=op.f("ck_letter_chat_messages_text_set_exactly_when_ready"),
        ),
        sa.CheckConstraint(
            "(answer_basis IS NOT NULL) = "
            "(sender_role = 'assistant' AND processing_status = 'ready')",
            name=op.f("ck_letter_chat_messages_answer_basis_exactly_in_ready_answer"),
        ),
        # The letter chat never changes the preview (PRD E-14).
        sa.CheckConstraint(
            "NOT preview_was_updated OR (sender_role = 'assistant' "
            "AND processing_status = 'ready' AND chat_kind = 'reply')",
            name=op.f("ck_letter_chat_messages_preview_update_only_in_reply_answer"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(source_references) = 'array'",
            name=op.f("ck_letter_chat_messages_source_references_is_array"),
        ),
        sa.CheckConstraint(
            "source_references = '[]'::jsonb "
            "OR (sender_role = 'assistant' AND processing_status = 'ready')",
            name=op.f("ck_letter_chat_messages_sources_only_in_ready_answer"),
        ),
        # The user must be able to open what the answer refers to (PRD R-02).
        sa.CheckConstraint(
            "answer_basis NOT IN ('official_sources', 'both') "
            "OR source_references <> '[]'::jsonb",
            name=op.f("ck_letter_chat_messages_official_basis_has_a_source"),
        ),
        sa.ForeignKeyConstraint(
            ["letter_id"],
            ["letters.id"],
            name=op.f("fk_letter_chat_messages_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_letter_chat_messages")),
        sa.UniqueConstraint(
            "message_sequence", name=op.f("uq_letter_chat_messages_message_sequence")
        ),
    )

    # The first index serves both chats, the message limit and the foreign key.
    # The second one allows only one open answer in each chat (DATA_MODEL §7).
    op.create_index(
        op.f("ix_letter_chat_messages_letter_id_message_sequence"),
        "letter_chat_messages",
        ["letter_id", "message_sequence"],
    )
    op.create_index(
        op.f("uq_letter_chat_messages_open_answer"),
        "letter_chat_messages",
        ["letter_id", "chat_kind"],
        unique=True,
        postgresql_where=sa.text("processing_status IN ('queued', 'processing')"),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058). Postgres made
    # the sequence for the column `message_sequence`.
    op.execute("ALTER TABLE public.letter_chat_messages ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.letter_chat_messages "
        "FROM anon, authenticated, service_role"
    )
    op.execute(
        "REVOKE ALL ON SEQUENCE public.letter_chat_messages_message_sequence_seq "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_letter_chat_messages "
        "BEFORE UPDATE ON public.letter_chat_messages "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove `letter_chat_messages`."""
    # Dropping the table also drops its sequence, constraints, indexes,
    # trigger, row level security and rights.
    op.drop_table("letter_chat_messages")
