"""Integration tests: the migration for `preview_changed` with existing rows (T-256).

The tests are normal `def` functions, because our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio

import allure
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
PREVIOUS_MIGRATION_REVISION_ID = "6e0b3a92d7c4"
MIGRATION_REVISION_ID = "c2f7a48d1b90"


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


def _read_messages(database_url: SecretStr) -> list[RowMapping]:
    async def read(connection: AsyncConnection) -> list[RowMapping]:
        result = await connection.execute(
            text("SELECT * FROM letter_chat_messages ORDER BY message_sequence")
        )
        return list(result.mappings())

    return asyncio.run(use_own_connection(database_url, read))


def test_upgrade_changes_no_row_of_the_chat(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange: rows as they were before the migration.
    _save_failed_answers(emptied_database_url, "llm_unavailable", "internal_error")
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    old_rows = _read_messages(emptied_database_url)

    # Act
    command.upgrade(alembic_configuration_at_head, MIGRATION_REVISION_ID)

    # Assert: every value is the same, also `updated_at`.
    assert len(old_rows) == 3
    assert _read_messages(emptied_database_url) == old_rows


def test_downgrade_gives_answers_with_the_new_code_an_old_one(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)
    _save_failed_answers(emptied_database_url, "preview_changed", "llm_unavailable")

    # Act
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)

    # Assert: the answers stay failed, and no message is lost.
    rows = _read_messages(emptied_database_url)
    assert [(row["processing_status"], row["error_code"]) for row in rows] == [
        ("ready", None),
        ("failed", "internal_error"),
        ("failed", "llm_unavailable"),
    ]
