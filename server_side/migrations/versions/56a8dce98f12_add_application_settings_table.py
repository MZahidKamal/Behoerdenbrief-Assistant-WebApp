"""Add the table `application_settings` (DATA_MODEL §3.3).

1. Create the table with its checks.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the shared `updated_at` trigger (DATA_MODEL §9).

The migration writes no row. The seed command adds the first setting.

Revision ID: 56a8dce98f12
Revises: df32b4ffde89
Create Date: 2026-12-24 10:27:40.955477
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers, used by Alembic.
revision: str = "56a8dce98f12"
down_revision: str | Sequence[str] | None = "df32b4ffde89"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, RLS and trigger."""
    op.create_table(
        "application_settings",
        sa.Column("setting_key", sa.Text(), nullable=False),
        sa.Column(
            "setting_value", postgresql.JSONB(astext_type=sa.Text()), nullable=False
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
            "setting_key ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$'",
            name=op.f("ck_application_settings_setting_key_snake_case"),
        ),
        sa.CheckConstraint(
            "char_length(setting_key) <= 64",
            name=op.f("ck_application_settings_setting_key_at_most_64_characters"),
        ),
        # NOT NULL does not refuse the JSON value `null`.
        sa.CheckConstraint(
            "jsonb_typeof(setting_value) <> 'null'",
            name=op.f("ck_application_settings_setting_value_not_json_null"),
        ),
        sa.PrimaryKeyConstraint("setting_key", name=op.f("pk_application_settings")),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.application_settings ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.application_settings "
        "FROM anon, authenticated, service_role"
    )

    # `add_base_database_setup` created the function.
    op.execute(
        "CREATE TRIGGER set_updated_at_on_application_settings "
        "BEFORE UPDATE ON public.application_settings "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove `application_settings` with its trigger."""
    # Dropping the table also drops its constraints, trigger, row level
    # security and rights. The trigger function stays, because another
    # migration created it.
    op.drop_table("application_settings")
