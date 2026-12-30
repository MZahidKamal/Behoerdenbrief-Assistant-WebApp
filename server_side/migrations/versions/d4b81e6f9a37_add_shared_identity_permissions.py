"""Let a checked person register with the identity of another account.

1. Create the table `shared_identity_permissions` and close it for the Data API
   roles (DATA_MODEL §3.1, §8).
2. Add `users.identity_distinguisher`. The hash stays unique for every account
   without this value. No stored hash changes (MEMORY D-375).

Revision ID: d4b81e6f9a37
Revises: e2b7c94f1a58
Create Date: 2026-12-30 11:24:06.518203
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "d4b81e6f9a37"
down_revision: str | Sequence[str] | None = "e2b7c94f1a58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks and RLS, then change `users`."""
    op.create_table(
        "shared_identity_permissions",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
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
            "email = lower(email)",
            name=op.f("ck_shared_identity_permissions_email_lowercase"),
        ),
        sa.CheckConstraint(
            "char_length(email) <= 254",
            name=op.f("ck_shared_identity_permissions_email_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_identity_permissions")),
        sa.UniqueConstraint("email", name=op.f("uq_shared_identity_permissions_email")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute(
        "ALTER TABLE public.shared_identity_permissions ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "REVOKE ALL ON TABLE public.shared_identity_permissions "
        "FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_shared_identity_permissions "
        "BEFORE UPDATE ON public.shared_identity_permissions "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )

    op.add_column(
        "users", sa.Column("identity_distinguisher", sa.Uuid(), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_users_identity_distinguisher_only_with_hash"),
        "users",
        "identity_distinguisher IS NULL OR identity_hash IS NOT NULL",
    )
    # In one transaction, so the table is never without the rule.
    op.drop_constraint(op.f("uq_users_identity_hash"), "users", type_="unique")
    op.create_index(
        "uq_users_identity_hash",
        "users",
        ["identity_hash"],
        unique=True,
        postgresql_where=sa.text("identity_distinguisher IS NULL"),
    )
    op.create_index("ix_users_identity_hash", "users", ["identity_hash"])


def downgrade() -> None:
    """Remove the column and the table, and make every hash unique again.

    It stops when two accounts have the same hash. The older version cannot
    hold both, and a migration must never choose which account goes.
    """
    has_shared_hash = op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM public.users "
            "WHERE identity_hash IS NOT NULL "
            "GROUP BY identity_hash HAVING count(*) > 1)"
        )
    )
    if has_shared_hash:
        raise RuntimeError(
            "Two accounts have the same identity hash. The older version of the "
            "database cannot hold both, so nothing was changed."
        )

    op.drop_index("ix_users_identity_hash", table_name="users")
    op.drop_index("uq_users_identity_hash", table_name="users")
    op.create_unique_constraint(
        op.f("uq_users_identity_hash"), "users", ["identity_hash"]
    )
    op.drop_constraint(
        op.f("ck_users_identity_distinguisher_only_with_hash"), "users", type_="check"
    )
    op.drop_column("users", "identity_distinguisher")
    # Dropping a table also drops its constraints, trigger, row level security
    # and rights.
    op.drop_table("shared_identity_permissions")
