"""Add the four tables of the cases (DATA_MODEL §3.12).

1. Make the pair `(id, letter_id)` of `letter_header_versions` unique for the
   foreign keys of the history.
2. Create the tables with their checks, foreign keys and indexes.
3. Close the tables for the Data API roles (DATA_MODEL §8).
4. Create the two trigger functions of the history and attach the triggers
   (DATA_MODEL §5, §9).

Revision ID: f1c6a9d4e2b7
Revises: b3e8d15c7f42
Create Date: 2026-12-31 13:20:41.306518
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "f1c6a9d4e2b7"
down_revision: str | Sequence[str] | None = "b3e8d15c7f42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the four tables with their checks, RLS and triggers."""
    # `id` alone is unique already. A foreign key to a pair needs a unique rule
    # for exactly this pair.
    op.create_unique_constraint(
        op.f("uq_letter_header_versions_id_letter_id"),
        "letter_header_versions",
        ["id", "letter_id"],
    )

    op.create_table(
        "user_authority_cases",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("authority_id", sa.Uuid(), nullable=False),
        sa.Column("case_reference_kind", sa.Text(), nullable=False),
        sa.Column("case_reference_label", sa.Text(), nullable=False),
        sa.Column("case_reference_value_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("case_reference_lookup_hash", sa.Text(), nullable=False),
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
            "case_reference_kind IN ('aktenzeichen', 'kundennummer', "
            "'bg_nummer', 'versichertennummer')",
            name=op.f("ck_user_authority_cases_case_reference_kind_allowed_values"),
        ),
        # The label is not encrypted. The limit keeps longer texts out of it.
        sa.CheckConstraint(
            "char_length(case_reference_label) BETWEEN 1 AND 50",
            name=op.f("ck_user_authority_cases_case_reference_label_length"),
        ),
        sa.CheckConstraint(
            "case_reference_label = btrim(case_reference_label)",
            name=op.f("ck_user_authority_cases_case_reference_label_trimmed"),
        ),
        # The number itself can never be stored here by mistake.
        sa.CheckConstraint(
            "case_reference_lookup_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_user_authority_cases_case_reference_lookup_hash_format"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_authority_cases_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["authority_id"],
            ["authorities.id"],
            name=op.f("fk_user_authority_cases_authority_id_authorities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_authority_cases")),
        # Its index also serves the foreign key to `users`.
        sa.UniqueConstraint(
            "user_id",
            "authority_id",
            "case_reference_lookup_hash",
            name=op.f("uq_user_authority_cases_user_authority_lookup_hash"),
        ),
        sa.UniqueConstraint(
            "id", "user_id", name=op.f("uq_user_authority_cases_id_user_id")
        ),
    )
    op.create_index(
        op.f("ix_user_authority_cases_authority_id"),
        "user_authority_cases",
        ["authority_id"],
    )

    op.create_table(
        "letter_cases",
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # The owner stands in both keys. So a letter can never be linked to a
        # case of another user (MEMORY D-382).
        sa.ForeignKeyConstraint(
            ["letter_id", "user_id"],
            ["letters.id", "letters.user_id"],
            name=op.f("fk_letter_cases_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["case_id", "user_id"],
            ["user_authority_cases.id", "user_authority_cases.user_id"],
            name=op.f("fk_letter_cases_case_id_user_authority_cases"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("letter_id", "case_id", name=op.f("pk_letter_cases")),
    )
    op.create_index(op.f("ix_letter_cases_case_id"), "letter_cases", ["case_id"])

    op.create_table(
        "case_reference_numbers",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("source_letter_id", sa.Uuid(), nullable=False),
        sa.Column("source_header_version_id", sa.Uuid(), nullable=False),
        sa.Column("source_letter_date", sa.Date(), nullable=True),
        sa.Column("reference_kind", sa.Text(), nullable=False),
        sa.Column("reference_label", sa.Text(), nullable=False),
        sa.Column("reference_value_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reference_kind IN ('aktenzeichen', 'kundennummer', "
            "'bg_nummer', 'versichertennummer')",
            name=op.f("ck_case_reference_numbers_reference_kind_allowed_values"),
        ),
        sa.CheckConstraint(
            "char_length(reference_label) BETWEEN 1 AND 50",
            name=op.f("ck_case_reference_numbers_reference_label_length"),
        ),
        sa.CheckConstraint(
            "reference_label = btrim(reference_label)",
            name=op.f("ck_case_reference_numbers_reference_label_trimmed"),
        ),
        # A row exists only while its letter is linked to its case.
        sa.ForeignKeyConstraint(
            ["source_letter_id", "case_id"],
            ["letter_cases.letter_id", "letter_cases.case_id"],
            name=op.f("fk_case_reference_numbers_source_letter_id_letter_cases"),
            ondelete="CASCADE",
        ),
        # The version always belongs to the letter of the row.
        sa.ForeignKeyConstraint(
            ["source_header_version_id", "source_letter_id"],
            ["letter_header_versions.id", "letter_header_versions.letter_id"],
            name=op.f("fk_case_reference_numbers_header_version_letter"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_reference_numbers")),
    )
    op.create_index(
        op.f("ix_case_reference_numbers_case_id_source_letter_date"),
        "case_reference_numbers",
        ["case_id", sa.text("source_letter_date DESC NULLS LAST")],
    )
    op.create_index(
        op.f("ix_case_reference_numbers_source_letter_id"),
        "case_reference_numbers",
        ["source_letter_id"],
    )

    op.create_table(
        "case_contact_versions",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("source_letter_id", sa.Uuid(), nullable=False),
        sa.Column("source_header_version_id", sa.Uuid(), nullable=False),
        sa.Column("source_letter_date", sa.Date(), nullable=True),
        sa.Column("department_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("officer_name_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("phone_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("email_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("address_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "num_nonnulls(department_encrypted, officer_name_encrypted, "
            "phone_encrypted, email_encrypted, address_encrypted) >= 1",
            name=op.f("ck_case_contact_versions_has_a_value"),
        ),
        sa.ForeignKeyConstraint(
            ["source_letter_id", "case_id"],
            ["letter_cases.letter_id", "letter_cases.case_id"],
            name=op.f("fk_case_contact_versions_source_letter_id_letter_cases"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_header_version_id", "source_letter_id"],
            ["letter_header_versions.id", "letter_header_versions.letter_id"],
            name=op.f("fk_case_contact_versions_header_version_letter"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_contact_versions")),
    )
    op.create_index(
        op.f("ix_case_contact_versions_case_id_source_letter_date"),
        "case_contact_versions",
        ["case_id", sa.text("source_letter_date DESC NULLS LAST")],
    )
    op.create_index(
        op.f("ix_case_contact_versions_source_letter_id"),
        "case_contact_versions",
        ["source_letter_id"],
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    for table_name in (
        "user_authority_cases",
        "letter_cases",
        "case_reference_numbers",
        "case_contact_versions",
    ):
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"REVOKE ALL ON TABLE public.{table_name} "
            "FROM anon, authenticated, service_role"
        )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_user_authority_cases "
        "BEFORE UPDATE ON public.user_authority_cases "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )

    # The history is insert-only. An update may only write the same value with a
    # new encryption key. The first byte of an encrypted value is the version of
    # its key, and the same text always has the same length (SECURITY §5.3).
    # `IS NOT TRUE` also refuses a comparison with NULL. A delete is not
    # refused, because a new header replaces the rows of its letter.
    op.execute(
        """
        CREATE FUNCTION public.reject_case_reference_number_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        DECLARE
            is_same_row boolean := (
                NEW.id, NEW.case_id, NEW.source_letter_id,
                NEW.source_header_version_id, NEW.source_letter_date,
                NEW.reference_kind, NEW.reference_label, NEW.created_at
            ) IS NOT DISTINCT FROM (
                OLD.id, OLD.case_id, OLD.source_letter_id,
                OLD.source_header_version_id, OLD.source_letter_date,
                OLD.reference_kind, OLD.reference_label, OLD.created_at
            );
            is_new_encryption_key boolean :=
                pg_catalog.substring(NEW.reference_value_encrypted, 1, 1)
                    <> pg_catalog.substring(OLD.reference_value_encrypted, 1, 1)
                AND pg_catalog.octet_length(NEW.reference_value_encrypted)
                    = pg_catalog.octet_length(OLD.reference_value_encrypted);
        BEGIN
            IF (is_same_row AND is_new_encryption_key) IS NOT TRUE THEN
                RAISE EXCEPTION '% rows can only get a new key', TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    # Each of the five values is judged alone: a value that cannot be read
    # keeps its old key while the others get the new one. An empty value stays
    # empty, and at least one value must change.
    op.execute(
        """
        CREATE FUNCTION public.reject_case_contact_version_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        DECLARE
            is_same_row boolean := (
                NEW.id, NEW.case_id, NEW.source_letter_id,
                NEW.source_header_version_id, NEW.source_letter_date,
                NEW.created_at
            ) IS NOT DISTINCT FROM (
                OLD.id, OLD.case_id, OLD.source_letter_id,
                OLD.source_header_version_id, OLD.source_letter_date,
                OLD.created_at
            );
            is_new_encryption_key boolean;
        BEGIN
            SELECT
                pg_catalog.bool_and(
                    pair.new_value IS NOT DISTINCT FROM pair.old_value
                    OR (
                        pg_catalog.substring(pair.new_value, 1, 1)
                            <> pg_catalog.substring(pair.old_value, 1, 1)
                        AND pg_catalog.octet_length(pair.new_value)
                            = pg_catalog.octet_length(pair.old_value)
                    ) IS TRUE
                )
                AND pg_catalog.bool_or(
                    pair.new_value IS DISTINCT FROM pair.old_value
                )
            INTO is_new_encryption_key
            FROM (
                VALUES
                    (OLD.department_encrypted, NEW.department_encrypted),
                    (OLD.officer_name_encrypted, NEW.officer_name_encrypted),
                    (OLD.phone_encrypted, NEW.phone_encrypted),
                    (OLD.email_encrypted, NEW.email_encrypted),
                    (OLD.address_encrypted, NEW.address_encrypted)
            ) AS pair (old_value, new_value);
            IF (is_same_row AND is_new_encryption_key) IS NOT TRUE THEN
                RAISE EXCEPTION '% rows can only get a new key', TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    # Postgres gives EXECUTE on a new function to PUBLIC (MEMORY D-175).
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_case_reference_number_change() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_case_contact_version_change() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )
    op.execute(
        "CREATE TRIGGER reject_case_reference_number_change_on_case_reference_numbers "
        "BEFORE UPDATE ON public.case_reference_numbers "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_case_reference_number_change()"
    )
    op.execute(
        "CREATE TRIGGER reject_case_contact_version_change_on_case_contact_versions "
        "BEFORE UPDATE ON public.case_contact_versions "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_case_contact_version_change()"
    )


def downgrade() -> None:
    """Remove the four tables, their functions and the unique pair."""
    # Dropping a table also drops its constraints, triggers, row level security
    # and rights; then nothing uses the functions and the pair.
    op.drop_table("case_contact_versions")
    op.drop_table("case_reference_numbers")
    op.drop_table("letter_cases")
    op.drop_table("user_authority_cases")
    op.execute("DROP FUNCTION public.reject_case_contact_version_change()")
    op.execute("DROP FUNCTION public.reject_case_reference_number_change()")
    op.drop_constraint(
        op.f("uq_letter_header_versions_id_letter_id"),
        "letter_header_versions",
        type_="unique",
    )
