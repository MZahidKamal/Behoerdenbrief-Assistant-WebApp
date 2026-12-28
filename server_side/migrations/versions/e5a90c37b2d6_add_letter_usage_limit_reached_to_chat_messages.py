"""Allow the code `letter_usage_limit_reached` in `letter_chat_messages` (T-466).

A chat answer gets it when the letter has used its AI work before the answer
starts (DATA_MODEL §3.6).

Revision ID: e5a90c37b2d6
Revises: c2f7a48d1b90
Create Date: 2026-12-28 10:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

# Revision identifiers, used by Alembic.
revision: str = "e5a90c37b2d6"
down_revision: str | Sequence[str] | None = "c2f7a48d1b90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The rules are written out here and not taken from the app: a migration must
# do the same thing for ever, also when the app changes.
TABLE_NAME = "letter_chat_messages"
ERROR_CODE_CHECK_NAME = "ck_letter_chat_messages_error_code_allowed_values"
OLD_ERROR_CODE_CHECK = (
    "error_code IN ('invalid_llm_output', 'llm_unavailable', 'preview_changed', "
    "'internal_error')"
)
NEW_ERROR_CODE_CHECK = (
    "error_code IN ('invalid_llm_output', 'llm_unavailable', 'preview_changed', "
    "'letter_usage_limit_reached', 'internal_error')"
)


def upgrade() -> None:
    """Allow the new code."""
    op.drop_constraint(op.f(ERROR_CODE_CHECK_NAME), TABLE_NAME, type_="check")
    op.create_check_constraint(
        op.f(ERROR_CODE_CHECK_NAME), TABLE_NAME, NEW_ERROR_CODE_CHECK
    )


def downgrade() -> None:
    """Remove the new code. Every message stays."""
    # The older rule does not know the code. Such an answer stays failed and
    # gets the general code. The old rule goes first, and the other one comes
    # only when every row fits.
    op.drop_constraint(op.f(ERROR_CODE_CHECK_NAME), TABLE_NAME, type_="check")
    op.execute(
        "UPDATE letter_chat_messages SET error_code = 'internal_error' "
        "WHERE error_code = 'letter_usage_limit_reached'"
    )
    op.create_check_constraint(
        op.f(ERROR_CODE_CHECK_NAME), TABLE_NAME, OLD_ERROR_CODE_CHECK
    )
