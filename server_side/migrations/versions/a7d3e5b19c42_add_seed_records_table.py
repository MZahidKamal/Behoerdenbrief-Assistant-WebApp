"""Remember which entries of the seed file were inserted once (DATA_MODEL §12).

1. Create the table `seed_records` and close it for the Data API roles
   (DATA_MODEL §8).
2. Refuse every UPDATE of a record (DATA_MODEL §1).

Revision ID: a7d3e5b19c42
Revises: f1c6a9d4e2b7
Create Date: 2026-12-31 15:20:08.417302
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "a7d3e5b19c42"
down_revision: str | Sequence[str] | None = "f1c6a9d4e2b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, RLS and trigger."""
    op.create_table(
        "seed_records",
        sa.Column("seed_key", sa.Text(), nullable=False),
        # No foreign key: the record must outlive its row.
        sa.Column("row_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "seed_key ~ '^authority:[a-z0-9]+(-[a-z0-9]+)*$' "
            "OR seed_key ~ "
            "'^source:[a-z0-9]+(-[a-z0-9]+)*:[a-z0-9]+(-[a-z0-9]+)*$'",
            name=op.f("ck_seed_records_seed_key_form"),
        ),
        sa.CheckConstraint(
            "char_length(seed_key) <= 100",
            name=op.f("ck_seed_records_seed_key_at_most_100_characters"),
        ),
        sa.PrimaryKeyConstraint("seed_key", name=op.f("pk_seed_records")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.seed_records ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.seed_records FROM anon, authenticated, service_role"
    )

    # `add_admin_audit_logs_table` created the function.
    op.execute(
        "CREATE TRIGGER reject_update_on_seed_records "
        "BEFORE UPDATE ON public.seed_records "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )


def downgrade() -> None:
    """Remove the table.

    The records are forgotten, but no row is deleted. The next run of the seed
    finds the rows again by name, address or title. A row that an admin renamed
    or deleted comes back then.
    """
    # Dropping a table also drops its constraints, trigger, row level security
    # and rights.
    op.drop_table("seed_records")
