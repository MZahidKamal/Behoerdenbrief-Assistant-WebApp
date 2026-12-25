"""Add the table `subscriptions` (DATA_MODEL §3.8).

1. Create the table with its checks, foreign keys and indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers that set `updated_at`, keep the user and the kind of a
   row, and reject every DELETE (§5, §9).

Revision ID: 01bc354bc79a
Revises: 2e6bee0e8fee
Create Date: 2026-12-25 10:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "01bc354bc79a"
down_revision: str | Sequence[str] | None = "2e6bee0e8fee"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and triggers."""
    # The table (DATA_MODEL §3.8). The allowed values and limits are fixed text
    # here, so a later code change never changes this migration.
    op.create_table(
        "subscriptions",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("plan_price_id", sa.Uuid(), nullable=True),
        sa.Column("is_trial", sa.Boolean(), nullable=False),
        sa.Column("subscription_status", sa.Text(), nullable=False),
        sa.Column("stripe_subscription_id", sa.Text(), nullable=True),
        sa.Column("payment_method_type", sa.Text(), nullable=True),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "trial_ending_email_sent_at", sa.DateTime(timezone=True), nullable=True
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
            "subscription_status IN "
            "('trialing', 'active', 'past_due', 'canceled', 'expired')",
            name=op.f("ck_subscriptions_subscription_status_allowed_values"),
        ),
        # `other` stands for every type that we do not list. A payment must
        # never fail to be saved because of its card brand.
        sa.CheckConstraint(
            "payment_method_type IN "
            "('visa', 'mastercard', 'paypal', 'sepa_debit', 'other')",
            name=op.f("ck_subscriptions_payment_method_type_allowed_values"),
        ),
        # A trial and a paid subscription are separate rows, and each has only
        # its own values (DATA_MODEL §5).
        sa.CheckConstraint(
            "is_trial = (subscription_status IN ('trialing', 'expired'))",
            name=op.f("ck_subscriptions_subscription_status_fits_is_trial"),
        ),
        sa.CheckConstraint(
            "(plan_price_id IS NULL) = is_trial",
            name=op.f("ck_subscriptions_plan_price_id_set_exactly_for_paid"),
        ),
        sa.CheckConstraint(
            "(stripe_subscription_id IS NULL) = is_trial",
            name=op.f("ck_subscriptions_stripe_subscription_id_set_exactly_for_paid"),
        ),
        sa.CheckConstraint(
            "payment_method_type IS NULL OR NOT is_trial",
            name=op.f("ck_subscriptions_payment_method_type_only_for_paid"),
        ),
        sa.CheckConstraint(
            "canceled_at IS NULL OR NOT is_trial",
            name=op.f("ck_subscriptions_canceled_at_only_for_paid"),
        ),
        sa.CheckConstraint(
            "trial_ending_email_sent_at IS NULL OR is_trial",
            name=op.f("ck_subscriptions_trial_ending_email_sent_at_only_for_trial"),
        ),
        # Not the other way round: a user can cancel to the end of the period,
        # and until then the subscription is active.
        sa.CheckConstraint(
            "subscription_status <> 'canceled' OR canceled_at IS NOT NULL",
            name=op.f("ck_subscriptions_canceled_has_canceled_at"),
        ),
        sa.CheckConstraint(
            "current_period_end > current_period_start",
            name=op.f("ck_subscriptions_current_period_end_after_start"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_subscriptions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["plans.id"],
            name=op.f("fk_subscriptions_plan_id_plans"),
            ondelete="RESTRICT",
        ),
        # One key over both columns: the price always belongs to the plan
        # (DATA_MODEL §4). Postgres skips it when there is no price (trial).
        sa.ForeignKeyConstraint(
            ["plan_price_id", "plan_id"],
            ["plan_prices.id", "plan_prices.plan_id"],
            name=op.f("fk_subscriptions_plan_price_id_plan_prices"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscriptions")),
        # The target of the foreign key of `invoices`: an invoice always has
        # the user of its subscription.
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_subscriptions_id_user_id")),
        sa.UniqueConstraint(
            "stripe_subscription_id",
            name=op.f("uq_subscriptions_stripe_subscription_id"),
        ),
    )

    # One trial per user, for ever (DATA_MODEL §5).
    op.create_index(
        op.f("uq_subscriptions_user_id_trial"),
        "subscriptions",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_trial"),
    )
    # The daily trial jobs, the read-only check of a user, and the foreign keys
    # to the plan and its price (DATA_MODEL §7).
    op.create_index(
        op.f("ix_subscriptions_subscription_status_current_period_end"),
        "subscriptions",
        ["subscription_status", "current_period_end"],
    )
    op.create_index(
        op.f("ix_subscriptions_user_id_subscription_status"),
        "subscriptions",
        ["user_id", "subscription_status"],
    )
    op.create_index(
        op.f("ix_subscriptions_plan_id_plan_price_id"),
        "subscriptions",
        ["plan_id", "plan_price_id"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.subscriptions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.subscriptions "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_subscriptions "
        "BEFORE UPDATE ON public.subscriptions "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )
    # A trial row that becomes a paid row, or moves to another user, would make
    # the way free for a second trial (DATA_MODEL §5). The trigger also fires
    # when an UPDATE names one of the columns with its old value.
    op.execute(
        "CREATE TRIGGER reject_update_on_subscriptions "
        "BEFORE UPDATE OF user_id, is_trial ON public.subscriptions "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )
    # Without the row of the old trial, a user would get a second one.
    op.execute(
        "CREATE TRIGGER reject_delete_on_subscriptions "
        "BEFORE DELETE ON public.subscriptions "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_delete()"
    )


def downgrade() -> None:
    """Remove `subscriptions`."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights. The shared trigger functions stay, because
    # other tables use them.
    op.drop_table("subscriptions")
