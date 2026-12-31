"""Allow a last day of the identity data only on deleted accounts (T-344).

It adds one check to `users` (DATA_MODEL §3.1) and changes no row. The column
exists since the first migration, and no code has ever filled it, so every row
fits. The command `set_missing_identity_data_periods` fills old rows later.

Revision ID: b3e8d15c7f42
Revises: a7c3e95d1b48
Create Date: 2026-12-31 14:20:11.402817
"""

from collections.abc import Sequence

from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "b3e8d15c7f42"
down_revision: str | Sequence[str] | None = "a7c3e95d1b48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the check."""
    op.create_check_constraint(
        op.f("ck_users_identity_data_retained_until_only_when_deleted"),
        "users",
        "identity_data_retained_until IS NULL "
        "OR account_status IN ('deleted', 'purged')",
    )


def downgrade() -> None:
    """Remove the check. The days stay in the column."""
    op.drop_constraint(
        op.f("ck_users_identity_data_retained_until_only_when_deleted"),
        "users",
        type_="check",
    )
