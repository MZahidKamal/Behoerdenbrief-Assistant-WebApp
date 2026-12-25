"""Add the table `stripe_events` (DATA_MODEL §3.8).

1. Create the table with its checks.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers that reject every UPDATE and an early DELETE (§5, §9).

Revision ID: 9600fe0359f9
Revises: 73e2803ef21a
Create Date: 2026-12-25 10:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "9600fe0359f9"
down_revision: str | Sequence[str] | None = "73e2803ef21a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, RLS and triggers."""
    # The table (DATA_MODEL §3.8). The id comes from Stripe, and the primary key
    # makes sure that an event counts only once. There is no column for the
    # content of an event, because it holds personal data.
    op.create_table(
        "stripe_events",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id <> ''", name=op.f("ck_stripe_events_id_not_empty")),
        sa.CheckConstraint(
            "event_type <> ''", name=op.f("ck_stripe_events_event_type_not_empty")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stripe_events")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.stripe_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.stripe_events "
        "FROM anon, authenticated, service_role"
    )

    # Stripe events are kept 1 year and never changed (DATA_MODEL §5).
    op.execute(
        "CREATE TRIGGER reject_delete_before_retention_period_on_stripe_events "
        "BEFORE DELETE ON public.stripe_events FOR EACH ROW "
        "EXECUTE FUNCTION public.reject_delete_before_retention_period('1 year')"
    )
    op.execute(
        "CREATE TRIGGER reject_update_on_stripe_events "
        "BEFORE UPDATE ON public.stripe_events "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )


def downgrade() -> None:
    """Remove `stripe_events`."""
    # Dropping the table also drops its constraints, triggers, row level
    # security and rights. The shared trigger functions stay, because other
    # tables use them.
    op.drop_table("stripe_events")
