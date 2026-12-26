"""Add the table `letter_header_versions` (DATA_MODEL §3.5).

1. Make the pair `(id, user_id)` of `letters` unique for the foreign key.
2. Create the table with its checks, foreign key and unique rule.
3. Close the table for the Data API roles (DATA_MODEL §8).
4. Create the two trigger functions and attach them (DATA_MODEL §5, §9).

Revision ID: 7b3e92d05ac4
Revises: c81d4f07a2be
Create Date: 2026-12-26 10:14:32.518204
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "7b3e92d05ac4"
down_revision: str | Sequence[str] | None = "c81d4f07a2be"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, RLS and triggers."""
    # `id` alone is unique already. A foreign key to a pair needs a unique rule
    # for exactly this pair.
    op.create_unique_constraint(
        op.f("uq_letters_id_user_id"), "letters", ["id", "user_id"]
    )

    op.create_table(
        "letter_header_versions",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("version_source", sa.Text(), nullable=False),
        sa.Column("header_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "version_source IN ('extracted', 'user', 'case')",
            name=op.f("ck_letter_header_versions_version_source_allowed_values"),
        ),
        sa.CheckConstraint(
            "version_number >= 1",
            name=op.f("ck_letter_header_versions_version_number_at_least_one"),
        ),
        sa.CheckConstraint(
            "version_source <> 'extracted' OR version_number = 1",
            name=op.f("ck_letter_header_versions_extracted_is_version_one"),
        ),
        # Only the AI writes a header that nobody has checked yet.
        sa.CheckConstraint(
            "version_source = 'extracted' OR confirmed_at IS NOT NULL",
            name=op.f("ck_letter_header_versions_only_extracted_is_unconfirmed"),
        ),
        # The pair must exist in `letters`. So a version can never belong to
        # another user than its letter (MEMORY D-334).
        sa.ForeignKeyConstraint(
            ["letter_id", "user_id"],
            ["letters.id", "letters.user_id"],
            name=op.f("fk_letter_header_versions_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_letter_header_versions")),
        # Its index also serves the foreign key.
        sa.UniqueConstraint(
            "letter_id",
            "version_number",
            name=op.f("uq_letter_header_versions_letter_id_version_number"),
        ),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.letter_header_versions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.letter_header_versions "
        "FROM anon, authenticated, service_role"
    )

    # An update may do exactly one thing: confirm a version of the AI, or write
    # the header again with a new encryption key. The first byte of an encrypted
    # value is the version of its key, and the same text always has the same
    # length (SECURITY §5.3). The database cannot read the text, so the command
    # that changes the key must compare it first (MEMORY D-334).
    # `IS NOT TRUE` also refuses a comparison with NULL.
    op.execute(
        """
        CREATE FUNCTION public.reject_header_version_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        DECLARE
            is_same_version boolean := (
                NEW.id, NEW.letter_id, NEW.user_id, NEW.version_number,
                NEW.version_source, NEW.created_at
            ) IS NOT DISTINCT FROM (
                OLD.id, OLD.letter_id, OLD.user_id, OLD.version_number,
                OLD.version_source, OLD.created_at
            );
            is_confirmation boolean :=
                OLD.version_source = 'extracted'
                AND OLD.confirmed_at IS NULL
                AND NEW.confirmed_at IS NOT NULL
                AND NEW.header_encrypted = OLD.header_encrypted;
            is_new_encryption_key boolean :=
                NEW.confirmed_at IS NOT DISTINCT FROM OLD.confirmed_at
                AND pg_catalog.substring(NEW.header_encrypted, 1, 1)
                    <> pg_catalog.substring(OLD.header_encrypted, 1, 1)
                AND pg_catalog.octet_length(NEW.header_encrypted)
                    = pg_catalog.octet_length(OLD.header_encrypted);
        BEGIN
            IF (is_same_version AND (is_confirmation OR is_new_encryption_key))
                IS NOT TRUE
            THEN
                RAISE EXCEPTION '% rows can only be confirmed or get a new key',
                    TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    # In a CASCADE the letter is already gone when this function runs. So a
    # letter that is still there means that somebody deletes only the version.
    op.execute(
        """
        CREATE FUNCTION public.reject_header_version_delete()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM public.letters WHERE id = OLD.letter_id) THEN
                RAISE EXCEPTION '% rows are deleted only with their letter',
                    TG_TABLE_NAME;
            END IF;
            RETURN OLD;
        END;
        $$
        """
    )
    # Postgres gives EXECUTE on a new function to PUBLIC (MEMORY D-175).
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_header_version_change() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_header_version_delete() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )
    op.execute(
        "CREATE TRIGGER reject_header_version_change_on_letter_header_versions "
        "BEFORE UPDATE ON public.letter_header_versions "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_header_version_change()"
    )
    op.execute(
        "CREATE TRIGGER reject_header_version_delete_on_letter_header_versions "
        "BEFORE DELETE ON public.letter_header_versions "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_header_version_delete()"
    )


def downgrade() -> None:
    """Remove `letter_header_versions`, its functions and the unique pair."""
    # Dropping the table also drops its constraints, triggers, row level
    # security and rights; then nothing uses the functions and the pair.
    op.drop_table("letter_header_versions")
    op.execute("DROP FUNCTION public.reject_header_version_delete()")
    op.execute("DROP FUNCTION public.reject_header_version_change()")
    op.drop_constraint(op.f("uq_letters_id_user_id"), "letters", type_="unique")
