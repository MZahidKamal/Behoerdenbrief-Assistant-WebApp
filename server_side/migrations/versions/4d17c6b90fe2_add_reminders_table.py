"""Add the table `reminders` (DATA_MODEL §3.7).

1. Create the table with its checks, foreign key, unique rule and index.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers for `updated_at` and for final rows (DATA_MODEL §9).

Revision ID: 4d17c6b90fe2
Revises: a93c5d18e7f4
Create Date: 2026-12-27 09:41:16.207385
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "4d17c6b90fe2"
down_revision: str | Sequence[str] | None = "a93c5d18e7f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, RLS and triggers."""
    op.create_table(
        "reminders",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("remind_on", sa.Date(), nullable=False),
        sa.Column("reminder_status", sa.Text(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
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
            "reminder_status IN ('scheduled', 'sent', 'canceled')",
            name=op.f("ck_reminders_reminder_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "(sent_at IS NOT NULL) = (reminder_status = 'sent')",
            name=op.f("ck_reminders_sent_at_set_exactly_when_sent"),
        ),
        # The pair must exist in `letters`. So a reminder can never belong to
        # another user than its letter (MEMORY D-228).
        sa.ForeignKeyConstraint(
            ["letter_id", "user_id"],
            ["letters.id", "letters.user_id"],
            name=op.f("fk_reminders_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
        # Its index also serves the foreign key.
        sa.UniqueConstraint(
            "letter_id",
            "remind_on",
            name=op.f("uq_reminders_letter_id_remind_on"),
        ),
    )
    # The daily job reads only scheduled rows, and old rows stay for years.
    op.create_index(
        op.f("ix_reminders_remind_on"),
        "reminders",
        ["remind_on"],
        unique=False,
        postgresql_where=sa.text("reminder_status = 'scheduled'"),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.reminders ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.reminders FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_reminders "
        "BEFORE UPDATE ON public.reminders "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )
    # A sent or canceled reminder that becomes scheduled again would send a
    # second message to the user. `add_admin_audit_logs_table` created the function.
    op.execute(
        "CREATE TRIGGER reject_update_on_reminders "
        "BEFORE UPDATE ON public.reminders "
        "FOR EACH ROW WHEN (OLD.reminder_status <> 'scheduled') "
        "EXECUTE FUNCTION public.reject_update()"
    )


def downgrade() -> None:
    """Remove the table `reminders`."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights.
    op.drop_table("reminders")
