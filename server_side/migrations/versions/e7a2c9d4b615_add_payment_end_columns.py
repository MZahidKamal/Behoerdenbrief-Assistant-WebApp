"""Add the columns for the end of the payments of a deleted account (T-338).

1. `users.payments_ended_at`: when a look at Stripe found nothing that can still take
   money. A job looks again while it is empty.
2. `users.payment_end_next_attempt_at`: the next look. A run moves it forward before it
   asks Stripe.

Both columns stay empty in the rows that exist already, so the job also handles every
account that was deleted before.

Revision ID: e7a2c9d4b615
Revises: c4b7e2f91a58
Create Date: 2027-01-02 19:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "e7a2c9d4b615"
down_revision: str | Sequence[str] | None = "c4b7e2f91a58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add both columns with their rules and the index of the job."""
    # The columns can be empty and have no default, so the rows that exist already
    # are not written again.
    op.add_column(
        "users",
        sa.Column("payments_ended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "payment_end_next_attempt_at", sa.DateTime(timezone=True), nullable=True
        ),
    )
    op.create_check_constraint(
        op.f("ck_users_payments_ended_only_when_deleted"),
        "users",
        "payments_ended_at IS NULL OR account_status IN ('deleted', 'purged')",
    )
    op.create_check_constraint(
        op.f("ck_users_payment_end_next_attempt_only_while_open"),
        "users",
        "payment_end_next_attempt_at IS NULL OR "
        "(account_status = 'deleted' AND payments_ended_at IS NULL)",
    )
    op.create_index(
        "ix_users_payments_not_ended",
        "users",
        ["payment_end_next_attempt_at"],
        postgresql_where=sa.text(
            "account_status = 'deleted' AND payments_ended_at IS NULL"
        ),
    )


def downgrade() -> None:
    """Remove both columns. The subscriptions and the invoices stay."""
    # Postgres removes the rules and the index together with the columns.
    op.drop_column("users", "payment_end_next_attempt_at")
    op.drop_column("users", "payments_ended_at")
