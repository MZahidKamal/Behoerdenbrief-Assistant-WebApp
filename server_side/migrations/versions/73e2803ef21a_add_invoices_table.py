"""Add the table `invoices` (DATA_MODEL §3.8).

1. Create the table with its checks, foreign keys and indexes.
2. Close the table for the Data API roles (DATA_MODEL §8).
3. Attach the triggers that set `updated_at`, keep the user and the subscription
   of an invoice, and reject every DELETE (§5, §9).

Revision ID: 73e2803ef21a
Revises: 01bc354bc79a
Create Date: 2026-12-25 10:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "73e2803ef21a"
down_revision: str | Sequence[str] | None = "01bc354bc79a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the table with its checks, indexes, RLS and triggers."""
    # The table (DATA_MODEL §3.8). The allowed values and limits are fixed text
    # here, so a later code change never changes this migration.
    op.create_table(
        "invoices",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("stripe_invoice_id", sa.Text(), nullable=False),
        sa.Column("invoice_number", sa.Text(), nullable=True),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("invoice_status", sa.Text(), nullable=False),
        sa.Column("hosted_invoice_url", sa.Text(), nullable=True),
        sa.Column("invoice_pdf_url", sa.Text(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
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
            "amount_cents >= 0", name=op.f("ck_invoices_amount_cents_not_negative")
        ),
        sa.CheckConstraint(
            "currency IN ('EUR')", name=op.f("ck_invoices_currency_allowed_values")
        ),
        sa.CheckConstraint(
            "invoice_status IN ('draft', 'open', 'paid', 'uncollectible', 'void')",
            name=op.f("ck_invoices_invoice_status_allowed_values"),
        ),
        # The app shows both as links. Only printable ASCII characters without
        # the space (`!` to `~`), as for `knowledge_sources.source_url`.
        sa.CheckConstraint(
            "hosted_invoice_url ~ '^https://[!-~]+$'",
            name=op.f("ck_invoices_hosted_invoice_url_format"),
        ),
        sa.CheckConstraint(
            "invoice_pdf_url ~ '^https://[!-~]+$'",
            name=op.f("ck_invoices_invoice_pdf_url_format"),
        ),
        sa.CheckConstraint(
            "(paid_at IS NOT NULL) = (invoice_status = 'paid')",
            name=op.f("ck_invoices_paid_at_set_exactly_when_paid"),
        ),
        # Stripe gives the number when it finalizes the draft. A draft can only
        # be finalized or deleted, so a void invoice also had a number.
        sa.CheckConstraint(
            "invoice_number IS NOT NULL OR invoice_status = 'draft'",
            name=op.f("ck_invoices_invoice_number_missing_only_for_draft"),
        ),
        sa.CheckConstraint(
            "issued_at IS NOT NULL OR invoice_status = 'draft'",
            name=op.f("ck_invoices_issued_at_missing_only_for_draft"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_invoices_user_id_users"),
            ondelete="RESTRICT",
        ),
        # One key over both columns: an invoice can never show up for another
        # user than the one of its subscription (DATA_MODEL §4).
        sa.ForeignKeyConstraint(
            ["subscription_id", "user_id"],
            ["subscriptions.id", "subscriptions.user_id"],
            name=op.f("fk_invoices_subscription_id_subscriptions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
        sa.UniqueConstraint(
            "stripe_invoice_id", name=op.f("uq_invoices_stripe_invoice_id")
        ),
    )

    # The first index serves the invoice list of a user and also that foreign
    # key. The second one serves the key to the subscription (DATA_MODEL §7).
    op.create_index(
        op.f("ix_invoices_user_id_issued_at"), "invoices", ["user_id", "issued_at"]
    )
    op.create_index(
        op.f("ix_invoices_subscription_id"), "invoices", ["subscription_id"]
    )

    # Deny-all for the Data API (DATA_MODEL §8, MEMORY D-058).
    op.execute("ALTER TABLE public.invoices ENABLE ROW LEVEL SECURITY")
    op.execute(
        "REVOKE ALL ON TABLE public.invoices FROM anon, authenticated, service_role"
    )

    # The database sets `updated_at` on every update (DATA_MODEL §1).
    op.execute(
        "CREATE TRIGGER set_updated_at_on_invoices "
        "BEFORE UPDATE ON public.invoices "
        "FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
    )
    # An invoice stays with its user and its subscription (DATA_MODEL §5). The
    # trigger also fires when an UPDATE names one of the columns with its old
    # value.
    op.execute(
        "CREATE TRIGGER reject_update_on_invoices "
        "BEFORE UPDATE OF user_id, subscription_id ON public.invoices "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_update()"
    )
    # Invoices are never deleted (DATA_MODEL §5).
    op.execute(
        "CREATE TRIGGER reject_delete_on_invoices "
        "BEFORE DELETE ON public.invoices "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_delete()"
    )


def downgrade() -> None:
    """Remove `invoices`."""
    # Dropping the table also drops its constraints, indexes, triggers, row
    # level security and rights. The shared trigger functions stay, because
    # other tables use them.
    op.drop_table("invoices")
