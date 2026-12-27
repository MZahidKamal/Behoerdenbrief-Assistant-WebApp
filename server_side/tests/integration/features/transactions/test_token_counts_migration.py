"""Integration tests: the migration for `token_counts_complete` with rows (T-165).

The table has data already, so both directions run with a row in it. The tests
are normal `def` functions, because our `env.py` calls `asyncio.run(...)`.
"""

import asyncio
from uuid import uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.database import create_database_engine
from tests.factories.transactions import build_token_usage, build_transaction
from tests.factories.users import build_user
from tests.support.database_rows import save_and_commit_rows
from tests.support.worker_runtime import use_own_connection

pytestmark = [allure.feature("transactions")]

MIGRATION_STORY = "RULES §9"
PREVIOUS_REVISION_ID = "4d17c6b90fe2"
NEW_REVISION_ID = "6e0b3a92d7c4"
NEW_COLUMN_NAME = "token_counts_complete"


async def _save_token_usage(database_url: SecretStr, *, is_complete: bool) -> None:
    user_id, transaction_id = uuid4(), uuid4()
    engine = create_database_engine(database_url)
    try:
        await save_and_commit_rows(engine, build_user(id=user_id))
        await save_and_commit_rows(
            engine, build_transaction(user_id, id=transaction_id)
        )
        await save_and_commit_rows(
            engine,
            build_token_usage(transaction_id, token_counts_complete=is_complete),
        )
    finally:
        await engine.dispose()


def _read_only_row(database_url: SecretStr) -> dict[str, object]:
    # Plain SQL, because the model does not fit the older table.
    async def read_row(connection: AsyncConnection) -> dict[str, object]:
        result = await connection.execute(text("SELECT * FROM token_usages"))
        return dict(result.mappings().one())

    return asyncio.run(use_own_connection(database_url, read_row))


def test_upgrade_marks_the_counts_of_old_rows_as_complete(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange: a row as it was before the migration. The downgrade forgets the
    # mark, and that is all it changes.
    asyncio.run(_save_token_usage(emptied_database_url, is_complete=False))
    new_row = _read_only_row(emptied_database_url)
    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    old_row = _read_only_row(emptied_database_url)
    assert old_row == {
        name: value for name, value in new_row.items() if name != NEW_COLUMN_NAME
    }

    # Act
    command.upgrade(alembic_configuration_at_head, NEW_REVISION_ID)

    # Assert
    assert _read_only_row(emptied_database_url) == {**old_row, NEW_COLUMN_NAME: True}


def test_upgrade_leaves_no_default_for_a_writer_that_forgets_the_mark(
    alembic_configuration_at_head: Config, emptied_database_url: SecretStr
) -> None:
    allure.dynamic.story(MIGRATION_STORY)

    # Arrange
    asyncio.run(_save_token_usage(emptied_database_url, is_complete=True))
    command.downgrade(alembic_configuration_at_head, PREVIOUS_REVISION_ID)
    command.upgrade(alembic_configuration_at_head, NEW_REVISION_ID)

    async def copy_row_without_the_mark(connection: AsyncConnection) -> None:
        await connection.execute(
            text(
                "INSERT INTO token_usages (transaction_id, operation_type, "
                "provider_name, model_name, used_fallback, prompt_version, "
                "input_tokens, output_tokens) SELECT transaction_id, "
                "operation_type, provider_name, model_name, used_fallback, "
                "prompt_version, input_tokens, output_tokens FROM token_usages"
            )
        )

    # Act and assert
    with pytest.raises(IntegrityError, match=NEW_COLUMN_NAME):
        asyncio.run(use_own_connection(emptied_database_url, copy_row_without_the_mark))
