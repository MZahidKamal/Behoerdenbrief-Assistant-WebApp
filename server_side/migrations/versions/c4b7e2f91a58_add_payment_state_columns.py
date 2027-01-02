"""Add the columns for the state of payments (T-308).

1. `subscriptions.past_due_since`: when a failed payment began. The user keeps the
   access for some days from then on. Empty on a row with a failed payment means
   that no payment was ever successful, so there is no access (DATA_MODEL §5).
2. `users.payment_state_saved_at`: when the rows of this account were last made equal
   to Stripe. It also shows whether another worker has saved in the meantime.

Both columns stay empty in the rows that exist already.

Revision ID: c4b7e2f91a58
Revises: d5e8a1c72f36
Create Date: 2027-01-02 14:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "c4b7e2f91a58"
down_revision: str | Sequence[str] | None = "d5e8a1c72f36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add both columns with their rules."""
    # The columns can be empty and have no default, so the rows that exist already
    # are not written again.
    op.add_column(
        "subscriptions",
        sa.Column("past_due_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_subscriptions_past_due_since_only_for_past_due"),
        "subscriptions",
        "past_due_since IS NULL OR subscription_status = 'past_due'",
    )
    op.add_column(
        "users",
        sa.Column("payment_state_saved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_users_payment_state_saved_at_only_with_customer"),
        "users",
        "payment_state_saved_at IS NULL OR stripe_customer_id IS NOT NULL",
    )


def downgrade() -> None:
    """Remove both columns. The subscriptions and the invoices stay."""
    # Postgres removes the rules together with the columns.
    op.drop_column("users", "payment_state_saved_at")
    op.drop_column("subscriptions", "past_due_since")
