"""Add the table `letters` (DATA_MODEL §3.5).

1. Create the table with its checks, foreign keys and indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).
4. Connect `transactions.letter_id` to the new table (DATA_MODEL §4).

Revision ID: 9c5951e0c135
Revises: 56a8dce98f12
Create Date: 2026-12-25 00:36:54.973072
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "9c5951e0c135"
down_revision: str | Sequence[str] | None = "56a8dce98f12"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and trigger."""
    # The table (DATA_MODEL §3.5). The allowed values and limits are fixed text
    # here, so a later code change never changes this migration.
    op.create_table(
        "letters",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("letter_kind", sa.Text(), nullable=False),
        sa.Column("authority_id", sa.Uuid(), nullable=True),
        sa.Column("recognised_authority_id", sa.Uuid(), nullable=True),
        sa.Column("authority_recognition_confidence", sa.Text(), nullable=True),
        sa.Column(
            "authority_changed_by_user_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("processing_status", sa.Text(), nullable=False),
        sa.Column("processing_step", sa.Text(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "work_start_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("extracted_text_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("extracted_deadline", sa.Date(), nullable=True),
        sa.Column("user_deadline", sa.Date(), nullable=True),
        sa.Column("reply_needed", sa.Boolean(), nullable=True),
        sa.Column("letter_date", sa.Date(), nullable=True),
        sa.Column("search_queries_encrypted", sa.LargeBinary(), nullable=True),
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
            "letter_kind IN ('uploaded', 'composed')",
            name=op.f("ck_letters_letter_kind_allowed_values"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('queued', 'processing', 'ready', 'failed')",
            name=op.f("ck_letters_processing_status_allowed_values"),
        ),
        # No rule ties the step to the status `processing`. The shared
        # background work changes only the status and the error code, so such a
        # rule could stop a letter from being marked as failed.
        sa.CheckConstraint(
            "processing_step IN ('scanning', 'reading', 'translating', 'analysing')",
            name=op.f("ck_letters_processing_step_allowed_values"),
        ),
        sa.CheckConstraint(
            "authority_recognition_confidence IN ('high', 'low')",
            name=op.f("ck_letters_authority_recognition_confidence_allowed_values"),
        ),
        sa.CheckConstraint(
            "error_code IN ('malware_detected', 'letter_unreadable', "
            "'authority_not_supported', 'transaction_limit_reached', "
            "'invalid_llm_output', 'llm_unavailable', 'internal_error')",
            name=op.f("ck_letters_error_code_allowed_values"),
        ),
        sa.CheckConstraint(
            "(error_code IS NOT NULL) = (processing_status = 'failed')",
            name=op.f("ck_letters_error_code_set_exactly_when_failed"),
        ),
        # The AI gives the authority and its confidence together. The
        # recognised authority is then also the first authority in use.
        sa.CheckConstraint(
            "(recognised_authority_id IS NULL) = "
            "(authority_recognition_confidence IS NULL)",
            name=op.f("ck_letters_recognition_has_authority_and_confidence"),
        ),
        sa.CheckConstraint(
            "recognised_authority_id IS NULL OR authority_id IS NOT NULL",
            name=op.f("ck_letters_recognition_needs_authority_id"),
        ),
        sa.CheckConstraint(
            "letter_kind <> 'uploaded' OR processing_status <> 'ready' "
            "OR (authority_id IS NOT NULL AND extracted_text_encrypted IS NOT NULL)",
            name=op.f("ck_letters_ready_upload_has_authority_and_text"),
        ),
        # Nobody reads a composed letter, so it has no result of the AI.
        sa.CheckConstraint(
            "letter_kind <> 'composed' OR processing_status = 'ready'",
            name=op.f("ck_letters_composed_is_ready"),
        ),
        sa.CheckConstraint(
            "letter_kind <> 'composed' OR authority_id IS NOT NULL",
            name=op.f("ck_letters_composed_has_authority_id"),
        ),
        sa.CheckConstraint(
            "letter_kind <> 'composed' "
            "OR (extracted_text_encrypted IS NULL AND letter_date IS NULL)",
            name=op.f("ck_letters_composed_has_no_text_or_letter_date"),
        ),
        sa.CheckConstraint(
            "letter_kind <> 'composed' "
            "OR (recognised_authority_id IS NULL AND processing_step IS NULL)",
            name=op.f("ck_letters_composed_has_no_recognition_or_step"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_letters_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["authority_id"],
            ["authorities.id"],
            name=op.f("fk_letters_authority_id_authorities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recognised_authority_id"],
            ["authorities.id"],
            name=op.f("fk_letters_recognised_authority_id_authorities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_letters")),
    )

    # The first index serves the history of a user and also the foreign key.
    # The others serve the foreign keys and the statistics (DATA_MODEL §7).
    op.create_index(
        op.f("ix_letters_user_id_created_at"), "letters", ["user_id", "created_at"]
    )
    op.create_index(op.f("ix_letters_authority_id"), "letters", ["authority_id"])
    op.create_index(
        op.f("ix_letters_recognised_authority_id"),
        "letters",
        ["recognised_authority_id"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.letters ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.letters FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_letters "
        "BEFORE UPDATE ON public.letters "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )

    # `add_transactions_table` made the column and its unique rule before this
    # table existed. A deleted letter keeps its transaction, because it counts
    # for the limits and the costs (DATA_MODEL §4).
    op.create_foreign_key(
        op.f("fk_transactions_letter_id_letters"),
        "transactions",
        "letters",
        ["letter_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Remove `letters` and the foreign key that points to it."""
    # The foreign key goes first, because it needs the table. Dropping the
    # table also drops its constraints, indexes, trigger, row level security
    # and rights.
    op.drop_constraint(
        op.f("fk_transactions_letter_id_letters"), "transactions", type_="foreignkey"
    )
    op.drop_table("letters")

    # All letters are gone now, so their ids go too, as `SET NULL` does it.
    # With an old id left, the next upgrade could not add the foreign key.
    op.execute(
        "UPDATE public.transactions SET letter_id = NULL WHERE letter_id IS NOT NULL"
    )
