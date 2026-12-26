"""Add the table `reply_documents` (DATA_MODEL §3.6).

1. Create the table with its checks, its foreign key and its indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Protect every locked version with two triggers (DATA_MODEL §5, §9).
4. Attach the trigger that sets `updated_at` (DATA_MODEL §1, §9).

Revision ID: a93c5d18e7f4
Revises: 5e0d9b73a1c8
Create Date: 2026-12-26 22:36:51.094417
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "a93c5d18e7f4"
down_revision: str | Sequence[str] | None = "5e0d9b73a1c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and triggers."""
    op.create_table(
        "reply_documents",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("letter_id", sa.Uuid(), nullable=False),
        sa.Column("document_status", sa.Text(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=True),
        sa.Column("generation_status", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column(
            "work_start_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("german_text_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("pdf_storage_path", sa.Text(), nullable=True),
        sa.Column("delivery_method", sa.Text(), nullable=True),
        sa.Column(
            "generation_requested_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email_delivery_status", sa.Text(), nullable=True),
        sa.Column(
            "email_delivery_start_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("sent_on", sa.Date(), nullable=True),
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
            "document_status IN ('draft', 'locked', 'sent')",
            name=op.f("ck_reply_documents_document_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "generation_status IN ('queued', 'processing', 'ready', 'failed')",
            name=op.f("ck_reply_documents_generation_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "error_code IN ('invalid_llm_output', 'llm_unavailable', "
            "'pdf_rendering_failed', 'internal_error')",
            name=op.f("ck_reply_documents_error_code_allowed_values"),
        ),
        sa.CheckConstraint(
            "delivery_method IN ('download', 'email')",
            name=op.f("ck_reply_documents_delivery_method_allowed_values"),
        ),
        sa.CheckConstraint(
            "email_delivery_status IN ('queued', 'sent', 'failed')",
            name=op.f("ck_reply_documents_email_delivery_status_allowed_values"),
        ),
        sa.CheckConstraint(
            "(error_code IS NOT NULL) = (generation_status = 'failed')",
            name=op.f("ck_reply_documents_error_code_set_exactly_when_failed"),
        ),
        # A new generation may run or fail while the draft still has the text
        # and the PDF of the last one.
        sa.CheckConstraint(
            "(german_text_encrypted IS NOT NULL) = (pdf_storage_path IS NOT NULL)",
            name=op.f("ck_reply_documents_text_and_pdf_set_together"),
        ),
        sa.CheckConstraint(
            "generation_status <> 'ready' OR (german_text_encrypted IS NOT NULL "
            "AND pdf_storage_path IS NOT NULL)",
            name=op.f("ck_reply_documents_ready_document_has_text_and_pdf"),
        ),
        sa.CheckConstraint(
            "pdf_storage_path <> ''",
            name=op.f("ck_reply_documents_pdf_storage_path_not_empty"),
        ),
        sa.CheckConstraint(
            "document_status = 'draft' OR generation_status = 'ready'",
            name=op.f("ck_reply_documents_locked_document_is_ready"),
        ),
        sa.CheckConstraint(
            "(version_number IS NULL) = (document_status = 'draft')",
            name=op.f("ck_reply_documents_version_number_exactly_when_locked"),
        ),
        sa.CheckConstraint(
            "version_number >= 1",
            name=op.f("ck_reply_documents_version_number_from_one"),
        ),
        sa.CheckConstraint(
            "(delivery_method IS NULL) = (document_status = 'draft')",
            name=op.f("ck_reply_documents_delivery_method_exactly_when_locked"),
        ),
        sa.CheckConstraint(
            "(locked_at IS NULL) = (document_status = 'draft')",
            name=op.f("ck_reply_documents_locked_at_exactly_when_locked"),
        ),
        sa.CheckConstraint(
            "document_status <> 'draft' OR (downloaded_at IS NULL "
            "AND emailed_at IS NULL AND email_delivery_status IS NULL "
            "AND email_delivery_start_count = 0)",
            name=op.f("ck_reply_documents_draft_has_no_delivery"),
        ),
        sa.CheckConstraint(
            "(sent_on IS NOT NULL) = (document_status = 'sent')",
            name=op.f("ck_reply_documents_sent_on_exactly_when_sent"),
        ),
        sa.CheckConstraint(
            "delivery_method <> 'email' OR email_delivery_status IS NOT NULL",
            name=op.f("ck_reply_documents_email_delivery_has_a_status"),
        ),
        sa.CheckConstraint(
            "email_delivery_status <> 'sent' OR emailed_at IS NOT NULL",
            name=op.f("ck_reply_documents_sent_email_has_a_time"),
        ),
        sa.ForeignKeyConstraint(
            ["letter_id"],
            ["letters.id"],
            name=op.f("fk_reply_documents_letter_id_letters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reply_documents")),
        # Its index also serves the foreign key and the letter history.
        sa.UniqueConstraint(
            "letter_id",
            "version_number",
            name=op.f("uq_reply_documents_letter_id_version_number"),
        ),
        sa.UniqueConstraint(
            "pdf_storage_path", name=op.f("uq_reply_documents_pdf_storage_path")
        ),
    )

    # One draft for each letter (DATA_MODEL §7, PRD R-05).
    op.create_index(
        op.f("uq_reply_documents_draft"),
        "reply_documents",
        ["letter_id"],
        unique=True,
        postgresql_where=sa.text("document_status = 'draft'"),
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.reply_documents ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.reply_documents "
        "FROM anon, authenticated, service_role"
    )

    # A draft can change. The update that locks it changes neither its text, its
    # PDF nor its generation, so the user gets exactly the PDF that the user has
    # seen. A locked version can do exactly
    # one of two things in one update: be used (sent, downloaded, emailed), or
    # get its text and its PDF with a new encryption key (MEMORY D-336).
    # The first byte of an encrypted text is the version of its key, and the
    # same text always has the same length (SECURITY §5.3). The database cannot
    # see the key of a file. So a new path is accepted only together with a new
    # key of the text, and only in the same folder.
    # `IS NOT TRUE` also refuses a comparison with NULL.
    op.execute(
        """
        CREATE FUNCTION public.reject_locked_document_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        DECLARE
            is_same_document boolean := (
                NEW.id, NEW.letter_id, NEW.created_at
            ) IS NOT DISTINCT FROM (
                OLD.id, OLD.letter_id, OLD.created_at
            );
            is_draft_change boolean :=
                OLD.document_status = 'draft'
                AND NEW.document_status = 'draft';
            is_lock boolean :=
                OLD.document_status = 'draft'
                AND NEW.document_status = 'locked'
                AND (
                    NEW.german_text_encrypted, NEW.pdf_storage_path,
                    NEW.generation_status, NEW.error_code,
                    NEW.work_start_count, NEW.generation_requested_at
                ) IS NOT DISTINCT FROM (
                    OLD.german_text_encrypted, OLD.pdf_storage_path,
                    OLD.generation_status, OLD.error_code,
                    OLD.work_start_count, OLD.generation_requested_at
                );
            is_same_version boolean :=
                OLD.document_status IN ('locked', 'sent')
                AND (
                    NEW.version_number, NEW.generation_status, NEW.error_code,
                    NEW.work_start_count, NEW.delivery_method,
                    NEW.generation_requested_at, NEW.locked_at
                ) IS NOT DISTINCT FROM (
                    OLD.version_number, OLD.generation_status, OLD.error_code,
                    OLD.work_start_count, OLD.delivery_method,
                    OLD.generation_requested_at, OLD.locked_at
                );
            is_use boolean :=
                (NEW.german_text_encrypted, NEW.pdf_storage_path)
                    IS NOT DISTINCT FROM
                    (OLD.german_text_encrypted, OLD.pdf_storage_path)
                AND (
                    NEW.document_status = OLD.document_status
                    OR NEW.document_status = 'sent'
                );
            is_new_encryption_key boolean :=
                (
                    NEW.document_status, NEW.sent_on, NEW.downloaded_at,
                    NEW.emailed_at, NEW.email_delivery_status,
                    NEW.email_delivery_start_count
                ) IS NOT DISTINCT FROM (
                    OLD.document_status, OLD.sent_on, OLD.downloaded_at,
                    OLD.emailed_at, OLD.email_delivery_status,
                    OLD.email_delivery_start_count
                )
                AND pg_catalog.substring(NEW.german_text_encrypted, 1, 1)
                    <> pg_catalog.substring(OLD.german_text_encrypted, 1, 1)
                AND pg_catalog.octet_length(NEW.german_text_encrypted)
                    = pg_catalog.octet_length(OLD.german_text_encrypted)
                AND NEW.pdf_storage_path <> OLD.pdf_storage_path
                AND pg_catalog.regexp_replace(NEW.pdf_storage_path, '[^/]*$', '')
                    = pg_catalog.regexp_replace(OLD.pdf_storage_path, '[^/]*$', '');
        BEGIN
            IF (
                is_same_document
                AND (
                    is_draft_change
                    OR is_lock
                    OR (is_same_version AND (is_use OR is_new_encryption_key))
                )
            ) IS NOT TRUE
            THEN
                RAISE EXCEPTION '% rows do not allow this change of a document',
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
        CREATE FUNCTION public.reject_locked_document_delete()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = ''
        AS $$
        BEGIN
            IF OLD.document_status <> 'draft'
                AND EXISTS (SELECT 1 FROM public.letters WHERE id = OLD.letter_id)
            THEN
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
        "REVOKE ALL ON FUNCTION public.reject_locked_document_change() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION public.reject_locked_document_delete() "
        "FROM PUBLIC, anon, authenticated, service_role"
    )
    op.execute(
        "CREATE TRIGGER reject_locked_document_change_on_reply_documents "
        "BEFORE UPDATE ON public.reply_documents "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_locked_document_change()"
    )
    op.execute(
        "CREATE TRIGGER reject_locked_document_delete_on_reply_documents "
        "BEFORE DELETE ON public.reply_documents "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_locked_document_delete()"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_reply_documents "
        "BEFORE UPDATE ON public.reply_documents "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )


def downgrade() -> None:
    """Remove `reply_documents` and its two functions."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights; then nothing uses the functions.
    op.drop_table("reply_documents")
    op.execute("DROP FUNCTION public.reject_locked_document_delete()")
    op.execute("DROP FUNCTION public.reject_locked_document_change()")
