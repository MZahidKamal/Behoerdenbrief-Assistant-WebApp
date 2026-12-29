"""Integration tests: the migrations for new error codes of a chat answer.

They run with existing rows: `preview_changed` (T-256) and
`letter_usage_limit_reached` (T-466).

The tests are normal `def` functions, because our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.features.replies.constants import ChatMessageStatus, ChatSenderRole
from tests.factories.replies import build_chat_message
from tests.support.database_rows import add_and_flush, add_new_letter
from tests.support.worker_runtime import use_own_connection, use_own_session

pytestmark = [allure.feature("replies")]

MIGRATION_STORY = "RULES §9"

# Each migration adds one code: the revision before it, the migration, its code and
# an older code that must stay.
each_code_migration = pytest.mark.parametrize(
    ("previous_revision_id", "revision_id", "new_code", "older_code"),
    [
        pytest.param(
            "6e0b3a92d7c4",
            "c2f7a48d1b90",
            "preview_changed",
            "llm_unavailable",
            id="preview-changed",
        ),
        pytest.param(
            "c2f7a48d1b90",
            "e5a90c37b2d6",
            "letter_usage_limit_reached",
            "preview_changed",
            id="usage-limit",
        ),
    ],
)


def _save_failed_answers(database_url: SecretStr, *error_codes: str) -> None:
    async def save(session: AsyncSession) -> None:
        letter = await add_new_letter(session)
        await add_and_flush(session, build_chat_message(letter.id))
        for error_code in error_codes:
            await add_and_flush(
                session,
                build_chat_message(
                    letter.id,
                    ChatSenderRole.ASSISTANT,
                    ChatMessageStatus.FAILED,
                    error_code=error_code,
                ),
            )

    asyncio.run(use_own_session(database_url, save))


def _change_last_error_code(database_url: SecretStr, error_code: str) -> None:
    # Plain SQL: the models of the app fit only the newest migration.
    async def change(session: AsyncSession) -> None:
        await session.execute(
            text(
                "UPDATE letter_chat_messages SET error_code = :error_code "
                "WHERE message_sequence = "
                "(SELECT max(message_sequence) FROM letter_chat_messages)"
            ),
            {"error_code": error_code},
        )

    asyncio.run(use_own_session(database_url, change))


def _read_messages(database_url: SecretStr) -> list[RowMapping]:
    async def read(connection: AsyncConnection) -> list[RowMapping]:
        result = await connection.execute(
            text("SELECT * FROM letter_chat_messages ORDER BY message_sequence")
        )
        return list(result.mappings())

    return asyncio.run(use_own_connection(database_url, read))


@each_code_migration
def test_upgrade_changes_no_row_of_the_chat(
    previous_revision_id: str,
    revision_id: str,
    new_code: str,
    older_code: str,
    alembic_configuration_at_head: Config,
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange: rows as they were before the migration.
    _save_failed_answers(emptied_database_url, older_code, "internal_error")
    command.downgrade(alembic_configuration_at_head, previous_revision_id)
    old_rows = _read_messages(emptied_database_url)

    # Act
    command.upgrade(alembic_configuration_at_head, revision_id)

    # Assert: every value is the same, also `updated_at`, and the new code fits.
    assert len(old_rows) == 3
    assert _read_messages(emptied_database_url) == old_rows
    _change_last_error_code(emptied_database_url, new_code)
    assert _read_messages(emptied_database_url)[-1]["error_code"] == new_code


@each_code_migration
def test_downgrade_gives_answers_with_the_new_code_an_old_one(
    previous_revision_id: str,
    revision_id: str,
    new_code: str,
    older_code: str,
    alembic_configuration_at_head: Config,
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story(MIGRATION_STORY)
    _save_failed_answers(emptied_database_url, new_code, older_code)
    command.downgrade(alembic_configuration_at_head, revision_id)
    assert _read_messages(emptied_database_url)[1]["error_code"] == new_code

    # Act
    command.downgrade(alembic_configuration_at_head, previous_revision_id)

    # Assert: the answers stay failed, and no message is lost.
    rows = _read_messages(emptied_database_url)
    assert [(row["processing_status"], row["error_code"]) for row in rows] == [
        ("ready", None),
        ("failed", "internal_error"),
        ("failed", older_code),
    ]
