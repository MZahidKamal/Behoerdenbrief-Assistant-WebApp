"""Add three counts and two error codes to `knowledge_sources` (DATA_MODEL §3.3).

1. Allow the error codes `pdf_not_readable` and `malware_detected`.
2. Add the three counts with their rules. They stay empty in the rows that
   exist already.

Revision ID: b27c5e90d14f
Revises: 4d7e1b90c6a3
Create Date: 2026-12-26 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "b27c5e90d14f"
down_revision: str | Sequence[str] | None = "4d7e1b90c6a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The rules are written out here and not taken from the app: a migration must
# do the same thing for ever, also when the app changes.
ERROR_CODE_CHECK_NAME = "ck_knowledge_sources_error_code_allowed_values"
OLD_ERROR_CODE_CHECK = (
    "error_code IN ('robots_disallowed', 'fetch_failed', 'no_text_layer', "
    "'empty_content', 'embedding_failed', 'internal_error')"
)
NEW_ERROR_CODE_CHECK = (
    "error_code IN ('robots_disallowed', 'fetch_failed', 'no_text_layer', "
    "'pdf_not_readable', 'malware_detected', 'empty_content', "
    "'embedding_failed', 'internal_error')"
)

COUNT_COLUMN_NAMES = ("page_count", "empty_page_count", "skipped_document_count")


def upgrade() -> None:
    """Allow the two codes and add the three counts."""
    op.drop_constraint(op.f(ERROR_CODE_CHECK_NAME), "knowledge_sources", type_="check")
    op.create_check_constraint(
        op.f(ERROR_CODE_CHECK_NAME), "knowledge_sources", NEW_ERROR_CODE_CHECK
    )

    # The columns can be empty and have no default, so the rows that exist
    # already are not written again.
    for column_name in COUNT_COLUMN_NAMES:
        op.add_column(
            "knowledge_sources", sa.Column(column_name, sa.Integer(), nullable=True)
        )
        op.create_check_constraint(
            op.f(f"ck_knowledge_sources_{column_name}_not_negative"),
            "knowledge_sources",
            f"{column_name} >= 0",
        )

    # `IS NOT NULL` is needed: a comparison with NULL refuses nothing.
    op.create_check_constraint(
        op.f("ck_knowledge_sources_empty_page_count_at_most_page_count"),
        "knowledge_sources",
        "empty_page_count IS NULL "
        "OR (page_count IS NOT NULL AND empty_page_count <= page_count)",
    )


def downgrade() -> None:
    """Remove the counts and the two codes. The sources and chunks stay."""
    # Postgres removes the rules of a column together with the column.
    for column_name in reversed(COUNT_COLUMN_NAMES):
        op.drop_column("knowledge_sources", column_name)

    # The older rule knows two codes less. A row with one of them stays failed
    # and gets the general code, so no source is lost. The old rule goes first,
    # and the new one comes only when every row fits.
    op.drop_constraint(op.f(ERROR_CODE_CHECK_NAME), "knowledge_sources", type_="check")
    op.execute(
        "UPDATE knowledge_sources SET error_code = 'internal_error' "
        "WHERE error_code IN ('pdf_not_readable', 'malware_detected')"
    )
    op.create_check_constraint(
        op.f(ERROR_CODE_CHECK_NAME), "knowledge_sources", OLD_ERROR_CODE_CHECK
    )
