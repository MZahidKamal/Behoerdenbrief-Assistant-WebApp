"""Add the table `plans` (DATA_MODEL §3.8).

1. Create the table with its checks and indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers that set `updated_at`, keep the type of a plan and reject
   every DELETE (§5, §9).

Revision ID: e5add80403be
Revises: fb81b5bbd5ca
Create Date: 2026-12-25 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "e5add80403be"
down_revision: str | Sequence[str] | None = "fb81b5bbd5ca"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and triggers."""
    # The table (DATA_MODEL §3.8). The allowed values and limits are fixed text
    # here, so a later code change never changes this migration.
    op.create_table(
        "plans",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("plan_type", sa.Text(), nullable=False),
        sa.Column("trial_duration_days", sa.Integer(), nullable=True),
        sa.Column("transaction_limit", sa.Integer(), nullable=False),
        sa.Column("limit_scope", sa.Text(), nullable=False),
        sa.Column("chat_message_limit_per_letter", sa.Integer(), nullable=False),
        sa.Column("stripe_product_id", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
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
            "char_length(display_name) BETWEEN 1 AND 100",
            name=op.f("ck_plans_display_name_length"),
        ),
        sa.CheckConstraint(
            "display_name = btrim(display_name)",
            name=op.f("ck_plans_display_name_trimmed"),
        ),
        sa.CheckConstraint(
            "plan_type IN ('trial', 'paid')",
            name=op.f("ck_plans_plan_type_allowed_values"),
        ),
        sa.CheckConstraint(
            "limit_scope IN ('per_authority', 'total')",
            name=op.f("ck_plans_limit_scope_allowed_values"),
        ),
        sa.CheckConstraint(
            "(trial_duration_days IS NOT NULL) = (plan_type = 'trial')",
            name=op.f("ck_plans_trial_duration_days_set_exactly_for_trial"),
        ),
        sa.CheckConstraint(
            "trial_duration_days BETWEEN 1 AND 365",
            name=op.f("ck_plans_trial_duration_days_in_range"),
        ),
        sa.CheckConstraint(
            "transaction_limit >= 1",
            name=op.f("ck_plans_transaction_limit_at_least_one"),
        ),
        sa.CheckConstraint(
            "chat_message_limit_per_letter >= 0",
            name=op.f("ck_plans_chat_message_limit_per_letter_not_negative"),
        ),
        # Stripe never sees the free trial.
        sa.CheckConstraint(
            "stripe_product_id IS NULL OR plan_type = 'paid'",
            name=op.f("ck_plans_stripe_product_id_only_for_paid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plans")),
        sa.UniqueConstraint(
            "stripe_product_id", name=op.f("uq_plans_stripe_product_id")
        ),
    )

    # At most one active trial plan (DATA_MODEL §5). Every row of this index has
    # the same type, so a second row is refused.
    op.create_index(
        op.f("uq_plans_plan_type_active_trial"),
        "plans",
        ["plan_type"],
        unique=True,
        postgresql_where=sa.text("plan_type = 'trial' AND is_active"),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.plans ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.plans FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_plans "
        "BEFORE UPDATE ON public.plans "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )
    # A trial plan never becomes a paid plan or the other way round (API_DESIGN
    # §5.5). The trigger also fires when an UPDATE names the column with its old
    # value.
    op.execute(
        "CREATE TRIGGER reject_update_on_plans "
        "BEFORE UPDATE OF plan_type ON public.plans "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )
    # A plan is only deactivated, never deleted (API_DESIGN §5.5).
    op.execute(
        "CREATE TRIGGER reject_delete_on_plans "
        "BEFORE DELETE ON public.plans "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_delete()"
    )


def downgrade() -> None:
    """Remove `plans`."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights. The shared trigger functions stay, because
    # other tables use them.
    op.drop_table("plans")
