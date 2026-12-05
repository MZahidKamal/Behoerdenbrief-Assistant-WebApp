"""Add the table `users` (DATA_MODEL §3.1).

1. Create the sequence for the customer numbers (DATA_MODEL §1).
2. Create the table with its checks, unique constraints and indexes.
3. Close the table for the Data API roles (DATA_MODEL §8, MEMORY D-058).
4. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).

Revision ID: 702f98213465
Revises: 36e00defc17a
Create Date: 2026-12-05 00:36:08.803838
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "702f98213465"
down_revision: str | Sequence[str] | None = "36e00defc17a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create `users` with its sequence, checks, indexes, RLS and trigger."""
    # Customer numbers come from this sequence and never start again
    # (DATA_MODEL §1). `lpad` would cut a 7-digit number to 6 digits and make
    # a duplicate, so MAXVALUE 999999 makes such an insert fail instead.
    op.execute(
        "CREATE SEQUENCE public.users_customer_number_sequence "
        "START WITH 1 MAXVALUE 999999 NO CYCLE"
    )

    # The table (DATA_MODEL §3.1). `id` has no default: it is always the
    # Supabase Auth user id. The allowed values are fixed text here, not read
    # from `constants.py`, so a later code change never changes this migration.
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "customer_number",
            sa.Text(),
            server_default=sa.text(
                "'C-' || lpad("
                "nextval('public.users_customer_number_sequence')::text, 6, '0')"
            ),
            nullable=False,
        ),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("first_name_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("last_name_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("date_of_birth_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("identity_hash", sa.Text(), nullable=True),
        sa.Column("previous_user_id", sa.Uuid(), nullable=True),
        sa.Column("address_line_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("postal_code_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("city_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("account_status", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), server_default=sa.text("'user'"), nullable=False),
        sa.Column("stripe_customer_id", sa.Text(), nullable=True),
        sa.Column(
            "reminder_email_enabled",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "reminder_push_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "reminder_days_before_deadline",
            sa.ARRAY(sa.Integer()),
            server_default=sa.text("'{7,3,1}'"),
            nullable=False,
        ),
        sa.Column("disclaimer_accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "privacy_terms_accepted_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("profile_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "inactivity_warning_sent_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "inactivity_final_warning_sent_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("identity_data_retained_until", sa.Date(), nullable=True),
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
            "customer_number ~ '^C-[0-9]{6}$'",
            name=op.f("ck_users_customer_number_format"),
        ),
        sa.CheckConstraint(
            "email = lower(email)", name=op.f("ck_users_email_lowercase")
        ),
        sa.CheckConstraint(
            "char_length(email) <= 254", name=op.f("ck_users_email_length")
        ),
        sa.CheckConstraint(
            "account_status = 'purged' OR (email IS NOT NULL "
            "AND first_name_encrypted IS NOT NULL "
            "AND last_name_encrypted IS NOT NULL "
            "AND date_of_birth_encrypted IS NOT NULL)",
            name=op.f("ck_users_identity_data_present_when_not_purged"),
        ),
        sa.CheckConstraint(
            "account_status = 'purged' OR identity_hash IS NOT NULL",
            name=op.f("ck_users_identity_hash_present_when_not_purged"),
        ),
        sa.CheckConstraint(
            "previous_user_id <> id", name=op.f("ck_users_previous_user_not_self")
        ),
        sa.CheckConstraint(
            "account_status IN "
            "('registered', 'verified', 'active', 'deleted', 'purged')",
            name=op.f("ck_users_account_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "role IN ('user', 'admin')", name=op.f("ck_users_role_allowed_values")
        ),
        sa.CheckConstraint(
            "cardinality(reminder_days_before_deadline) >= 1 "
            "AND array_position(reminder_days_before_deadline, NULL) IS NULL "
            "AND 1 <= ALL (reminder_days_before_deadline) "
            "AND 60 >= ALL (reminder_days_before_deadline)",
            name=op.f("ck_users_reminder_days_before_deadline_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["previous_user_id"],
            ["users.id"],
            name=op.f("fk_users_previous_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("customer_number", name=op.f("uq_users_customer_number")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.UniqueConstraint("identity_hash", name=op.f("uq_users_identity_hash")),
        sa.UniqueConstraint(
            "stripe_customer_id", name=op.f("uq_users_stripe_customer_id")
        ),
    )

    # Foreign keys are always indexed (DATA_MODEL §1). The other two indexes
    # serve the inactivity job and the purge job (DATA_MODEL §7).
    op.create_index(
        op.f("ix_users_previous_user_id"), "users", ["previous_user_id"], unique=False
    )
    op.create_index(
        op.f("ix_users_last_login_at"), "users", ["last_login_at"], unique=False
    )
    op.create_index(
        op.f("ix_users_identity_data_retained_until"),
        "users",
        ["identity_data_retained_until"],
        unique=False,
        postgresql_where=sa.text("account_status = 'deleted'"),
    )

    # The column owns the sequence: Postgres drops the sequence together with
    # the table, and the test cleanup (`TRUNCATE … RESTART IDENTITY`) starts
    # the numbers again at C-000001.
    op.execute(
        "ALTER SEQUENCE public.users_customer_number_sequence "
        "OWNED BY public.users.customer_number"
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058): RLS on and no
    # policy, so a role without BYPASSRLS sees no row. `service_role` has
    # BYPASSRLS, so only the revoke closes the table and sequence for it.
    op.execute("ALTER TABLE public.users ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.users FROM anon, authenticated, service_role"
    )
    op.execute(
        "REVOKE ALL ON SEQUENCE public.users_customer_number_sequence "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_users "
        "BEFORE UPDATE ON public.users "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove `users` with its indexes, trigger and sequence."""
    # Dropping the table also drops its constraints, trigger, row level
    # security and rights. The column owns the sequence, so Postgres drops
    # the sequence too.
    op.drop_index(
        op.f("ix_users_identity_data_retained_until"),
        table_name="users",
        postgresql_where=sa.text("account_status = 'deleted'"),
    )
    op.drop_index(op.f("ix_users_last_login_at"), table_name="users")
    op.drop_index(op.f("ix_users_previous_user_id"), table_name="users")
    op.drop_table("users")
