"""Add the table `transactions` (DATA_MODEL §3.4).

1. Create the sequence for the transaction numbers (DATA_MODEL §1).
2. Create the table with its checks, unique constraints and indexes.
3. Close the table and the sequence for the Data API roles (DATA_MODEL §8).
4. Create the shared trigger function `reject_delete()` and close it too.
5. Attach the triggers for `updated_at` and against every DELETE (§5, §9).

Revision ID: 146b17adb3ec
Revises: 9931febd65f9
Create Date: 2026-12-23 23:11:24.534300
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "146b17adb3ec"
down_revision: str | Sequence[str] | None = "9931febd65f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its sequence, checks, indexes, RLS and triggers."""
    # The numbers never start again, also not in a new year (DATA_MODEL §1).
    # `lpad` would cut a 7-digit number to 6 digits, so MAXVALUE 999999 makes
    # such an insert fail instead.
    op.execute(
        "CREATE SEQUENCE public.transactions_transaction_number_sequence "
        "START WITH 1 MAXVALUE 999999 NO CYCLE"
    )

    # The table (DATA_MODEL §3.4). The allowed values are fixed text here, so a
    # later code change never changes this migration. The year of the number is
    # the year in Germany, not in UTC. `letter_id` has no foreign key yet: T-212
    # creates the table `letters` and adds it (MEMORY D-216).
    op.create_table(
        "transactions",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "transaction_number",
            sa.Text(),
            server_default=sa.text(
                "'TX-' || to_char(now() AT TIME ZONE 'Europe/Berlin', 'YYYY') "
                "|| '-' || lpad(nextval("
                "'public.transactions_transaction_number_sequence')::text, 6, '0')"
            ),
            nullable=False,
        ),
        sa.Column("transaction_kind", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("authority_id", sa.Uuid(), nullable=True),
        sa.Column("letter_id", sa.Uuid(), nullable=True),
        sa.Column("transaction_status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            "transaction_number ~ '^TX-[0-9]{4}-[0-9]{6}$'",
            name=op.f("ck_transactions_transaction_number_format"),
        ),
        sa.CheckConstraint(
            "transaction_kind IN ('uploaded_letter', 'composed_letter')",
            name=op.f("ck_transactions_transaction_kind_allowed_values"),
        ),
        sa.CheckConstraint(
            "transaction_status IN ('started', 'completed', 'failed')",
            name=op.f("ck_transactions_transaction_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "(transaction_status = 'completed') = (completed_at IS NOT NULL)",
            name=op.f("ck_transactions_completed_at_set_exactly_when_completed"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_transactions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["authority_id"],
            ["authorities.id"],
            name=op.f("fk_transactions_authority_id_authorities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transactions")),
        sa.UniqueConstraint(
            "transaction_number", name=op.f("uq_transactions_transaction_number")
        ),
        sa.UniqueConstraint("letter_id", name=op.f("uq_transactions_letter_id")),
    )

    # The first two indexes serve the monthly limits, and the first one also
    # the foreign key to `users` (DATA_MODEL §7). No other index starts with
    # `authority_id`, so this foreign key gets its own one (§1).
    op.create_index(
        op.f("ix_transactions_user_id_started_at"),
        "transactions",
        ["user_id", "started_at"],
    )
    op.create_index(
        op.f("ix_transactions_user_id_authority_id_started_at"),
        "transactions",
        ["user_id", "authority_id", "started_at"],
    )
    op.create_index(op.f("ix_transactions_started_at"), "transactions", ["started_at"])
    op.create_index(
        op.f("ix_transactions_authority_id"), "transactions", ["authority_id"]
    )

    # The column owns the sequence: Postgres drops the sequence together with
    # the table, and the test cleanup starts the numbers again at 000001.
    op.execute(
        "ALTER SEQUENCE public.transactions_transaction_number_sequence "
        "OWNED BY public.transactions.transaction_number"
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.transactions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.transactions FROM anon, authenticated, service_role"
    )
    op.execute(
        "REVOKE ALL ON SEQUENCE public.transactions_transaction_number_sequence "
        "FROM anon, authenticated, service_role"
    )

    # Shared trigger function: rows of these tables are never deleted
    # (DATA_MODEL §5). `search_path = ''`: an object with the same name in
    # another schema is never used. TRUNCATE does not fire it.
    op.execute(
        """
        CREATE FUNCTION public.reject_delete()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        BEGIN
            RAISE EXCEPTION '% rows are never deleted', TG_TABLE_NAME;
        END;
        $$
        """
    )
    # Postgres gives EXECUTE on a new function to PUBLIC (MEMORY D-175).
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_delete() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )

    op.execute(
        "CREATE TRIGGER set_updated_at_on_transactions "
        "BEFORE UPDATE ON public.transactions "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )
    op.execute(
        "CREATE TRIGGER reject_delete_on_transactions "
        "BEFORE DELETE ON public.transactions "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_delete()"
    )


def downgrade() -> None:
    """Remove `transactions`, its sequence and the function `reject_delete()`."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security, rights and the sequence that its column owns; then no
    # trigger uses the function.
    op.drop_table("transactions")
    op.execute("DROP FUNCTION public.reject_delete()")
