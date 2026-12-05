"""Add the table `authorities` (DATA_MODEL §3.2).

1. Create the helper function for the checks of `alternative_names`.
2. Create the table with its checks and the unique index without case.
3. Close the table and the function for the Data API roles (DATA_MODEL §8).
4. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).

Revision ID: 5e93c88baaae
Revises: 702f98213465
Create Date: 2026-12-05 01:37:30.941042
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "5e93c88baaae"
down_revision: str | Sequence[str] | None = "702f98213465"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The helper function with its argument types, as REVOKE and DROP need it.
HELPER_FUNCTION_SIGNATURE = (
    "public.text_array_values_are_trimmed_with_length_between(text[], integer, integer)"
)


def upgrade() -> None:
    """Create `authorities` with its helper function, checks, RLS and trigger."""
    # A CHECK cannot test each text inside an array, so this function does it
    # (MEMORY D-175). It is true when every value is not NULL, has no space at
    # the start or the end, and has a length between the two limits. An empty
    # array gives true. IMMUTABLE: the result depends only on the arguments.
    # `search_path = ''` and full names: an object with the same name in
    # another schema can never be used instead.
    op.execute(
        """
        CREATE FUNCTION public.text_array_values_are_trimmed_with_length_between(
            text_values text[],
            minimum_length integer,
            maximum_length integer
        )
        RETURNS boolean
        LANGUAGE sql
        IMMUTABLE
        PARALLEL SAFE
        SET search_path = ''
        RETURN NOT EXISTS (
            SELECT FROM pg_catalog.unnest(text_values) AS text_value
            WHERE text_value IS NULL
                OR pg_catalog.char_length(text_value) < minimum_length
                OR pg_catalog.char_length(text_value) > maximum_length
                OR text_value <> pg_catalog.btrim(text_value)
        )
        """
    )

    # The table (DATA_MODEL §3.2). `is_active` has no default (MEMORY D-175).
    # The limits are fixed text here, so a later code change never changes
    # this migration.
    op.create_table(
        "authorities",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "alternative_names",
            sa.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False),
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
            "char_length(display_name) BETWEEN 1 AND 100",
            name=op.f("ck_authorities_display_name_length"),
        ),
        sa.CheckConstraint(
            "display_name = btrim(display_name)",
            name=op.f("ck_authorities_display_name_trimmed"),
        ),
        sa.CheckConstraint(
            "char_length(description) BETWEEN 1 AND 1000",
            name=op.f("ck_authorities_description_length"),
        ),
        sa.CheckConstraint(
            "description = btrim(description)",
            name=op.f("ck_authorities_description_trimmed"),
        ),
        sa.CheckConstraint(
            "cardinality(alternative_names) <= 20",
            name=op.f("ck_authorities_alternative_names_count"),
        ),
        sa.CheckConstraint(
            "public.text_array_values_are_trimmed_with_length_between("
            "alternative_names, 1, 100)",
            name=op.f("ck_authorities_alternative_names_values_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_authorities")),
    )

    # One name per authority, case ignored: "TK" and "tk" are the same name
    # (MEMORY D-175).
    op.create_index(
        op.f("uq_authorities_display_name_case_insensitive"),
        "authorities",
        [sa.text("lower(display_name)")],
        unique=True,
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058, D-175). A new
    # function gives EXECUTE to PUBLIC, so PUBLIC loses it here too.
    op.execute("ALTER TABLE public.authorities ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.authorities FROM anon, authenticated, service_role"
    )
    op.execute(
        f"REVOKE ALL ON FUNCTION {HELPER_FUNCTION_SIGNATURE} "
        "FROM PUBLIC, anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_authorities "
        "BEFORE UPDATE ON public.authorities "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove `authorities` with its index, trigger and helper function."""
    # Dropping the table also drops its constraints, trigger, row level
    # security and rights. The function goes last, because a CHECK of the
    # table uses it.
    op.drop_index(
        op.f("uq_authorities_display_name_case_insensitive"),
        table_name="authorities",
    )
    op.drop_table("authorities")
    op.execute(f"DROP FUNCTION {HELPER_FUNCTION_SIGNATURE}")
