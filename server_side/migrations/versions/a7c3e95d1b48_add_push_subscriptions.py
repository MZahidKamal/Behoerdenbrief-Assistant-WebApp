"""Add the table `push_subscriptions` (DATA_MODEL §3.1, MEMORY D-377).

One row for each browser that gets push messages.

Revision ID: a7c3e95d1b48
Revises: d4b81e6f9a37
Create Date: 2026-12-30 16:42:11.307452
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "a7c3e95d1b48"
down_revision: str | Sequence[str] | None = "d4b81e6f9a37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, RLS and trigger."""
    op.create_table(
        "push_subscriptions",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint_url", sa.Text(), nullable=False),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("authentication_secret", sa.Text(), nullable=False),
        sa.Column("device_description", sa.Text(), nullable=True),
        sa.Column("last_successful_push_at", sa.DateTime(timezone=True), nullable=True),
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
            "char_length(endpoint_url) <= 2000",
            name=op.f("ck_push_subscriptions_endpoint_url_length"),
        ),
        sa.CheckConstraint(
            "char_length(public_key) = 87",
            name=op.f("ck_push_subscriptions_public_key_length"),
        ),
        sa.CheckConstraint(
            "char_length(authentication_secret) = 22",
            name=op.f("ck_push_subscriptions_authentication_secret_length"),
        ),
        sa.CheckConstraint(
            "char_length(device_description) BETWEEN 1 AND 200",
            name=op.f("ck_push_subscriptions_device_description_length"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_push_subscriptions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_push_subscriptions")),
        sa.UniqueConstraint(
            "endpoint_url", name=op.f("uq_push_subscriptions_endpoint_url")
        ),
    )
    op.create_index(
        op.f("ix_push_subscriptions_user_id"), "push_subscriptions", ["user_id"]
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.push_subscriptions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.push_subscriptions "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_push_subscriptions "
        "BEFORE UPDATE ON public.push_subscriptions "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove the table. The users must turn push on again afterwards."""
    # Dropping a table also drops its constraints, index, trigger, row level
    # security and rights.
    op.drop_table("push_subscriptions")
