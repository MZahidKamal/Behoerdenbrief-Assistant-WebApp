"""Remember when the email about the end of a trial can be tried (T-314).

It adds the column `trial_ending_email_next_attempt_at` to `subscriptions`, with
the rule that only a trial can have it (DATA_MODEL §3.8). The column stays empty
in the rows that exist already, so their email can be tried at once.

Revision ID: d5e8a1c72f36
Revises: a7d3e5b19c42
Create Date: 2027-01-01 18:10:24.518306
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "d5e8a1c72f36"
down_revision: str | Sequence[str] | None = "a7d3e5b19c42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the column with its rule."""
    # The column can be empty and has no default, so the rows that exist already
    # are not written again.
    op.add_column(
        "subscriptions",
        sa.Column(
            "trial_ending_email_next_attempt_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        op.f("ck_subscriptions_trial_ending_email_next_attempt_at_only_trial"),
        "subscriptions",
        "trial_ending_email_next_attempt_at IS NULL OR is_trial",
    )


def downgrade() -> None:
    """Remove the column. The trials and the sent emails stay.

    A refused email is forgotten, so it is tried once more after the next
    upgrade.
    """
    # Postgres removes the rule together with the column.
    op.drop_column("subscriptions", "trial_ending_email_next_attempt_at")
