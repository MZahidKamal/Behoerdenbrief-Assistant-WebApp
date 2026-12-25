"""Add the table `plan_prices` (DATA_MODEL §3.8).

1. Create the table with its checks, the foreign key and the indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers that keep the amount and reject every DELETE (§5, §9).

Revision ID: 2e6bee0e8fee
Revises: e5add80403be
Create Date: 2026-12-25 10:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "2e6bee0e8fee"
down_revision: str | Sequence[str] | None = "e5add80403be"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and triggers."""
    # The table (DATA_MODEL §3.8). The allowed values and limits are fixed text
    # here, so a later code change never changes this migration.
    op.create_table(
        "plan_prices",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("price_amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("stripe_price_id", sa.Text(), nullable=True),
        sa.Column("stripe_sync_status", sa.Text(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "price_amount_cents > 0",
            name=op.f("ck_plan_prices_price_amount_cents_positive"),
        ),
        sa.CheckConstraint(
            "currency IN ('EUR')", name=op.f("ck_plan_prices_currency_allowed_values")
        ),
        sa.CheckConstraint(
            "stripe_sync_status IN ('pending', 'synced', 'failed')",
            name=op.f("ck_plan_prices_stripe_sync_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "(stripe_price_id IS NOT NULL) = (stripe_sync_status = 'synced')",
            name=op.f("ck_plan_prices_stripe_price_id_set_exactly_when_synced"),
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"],
            ["plans.id"],
            name=op.f("fk_plan_prices_plan_id_plans"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_prices")),
        # The target of the foreign key of `subscriptions`: a price always
        # belongs to the plan of its subscription.
        sa.UniqueConstraint("id", "plan_id", name=op.f("uq_plan_prices_id_plan_id")),
        sa.UniqueConstraint(
            "stripe_price_id", name=op.f("uq_plan_prices_stripe_price_id")
        ),
    )

    # The first index serves the foreign key and the price history. The others:
    # one current price per plan, and the worker that creates missing prices in
    # Stripe (DATA_MODEL §7).
    op.create_index(op.f("ix_plan_prices_plan_id"), "plan_prices", ["plan_id"])
    op.create_index(
        op.f("uq_plan_prices_plan_id_current"),
        "plan_prices",
        ["plan_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.create_index(
        op.f("ix_plan_prices_stripe_sync_status"),
        "plan_prices",
        ["stripe_sync_status"],
        postgresql_where=sa.text("stripe_sync_status = 'pending'"),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.plan_prices ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.plan_prices FROM anon, authenticated, service_role"
    )

    # Existing subscribers keep their price (PRD AD-11), so these three columns
    # never change. The other columns stay changeable, because the worker saves
    # the id of Stripe and a new price replaces the current one.
    op.execute(
        "CREATE TRIGGER reject_update_on_plan_prices "
        "BEFORE UPDATE OF plan_id, price_amount_cents, currency "
        "ON public.plan_prices "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )
    op.execute(
        "CREATE TRIGGER reject_delete_on_plan_prices "
        "BEFORE DELETE ON public.plan_prices "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_delete()"
    )


def downgrade() -> None:
    """Remove `plan_prices`."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights. The shared trigger functions stay, because
    # other tables use them.
    op.drop_table("plan_prices")
