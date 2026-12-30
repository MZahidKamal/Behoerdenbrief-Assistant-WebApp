"""Integration test: the migration `add_key_version_and_not_before`.

It is a normal `def` function, not `async def`, for the same reason as in
`test_alembic_migrations.py`: our `env.py` calls `asyncio.run(...)`.
"""

import asyncio
from uuid import uuid4

import allure
from alembic import command
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.file_deletion.models import PendingFileDeletion
from tests.factories.letters import build_letter_page
from tests.support.database_rows import add_new_letter
from tests.support.migrations import build_alembic_configuration_for_test_database
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("server")]

# The migration just before `add_key_version_and_not_before`.
PREVIOUS_MIGRATION_REVISION_ID = "c6f4a18d3b27"


def test_down_and_up_keep_the_rows_and_empty_the_new_columns(
    emptied_database_url: SecretStr,
) -> None:
    allure.dynamic.story("SECURITY §5.3")
    page_id = uuid4()

    async def save_rows(session: AsyncSession) -> None:
        letter = await add_new_letter(session)
        session.add(build_letter_page(letter.id, id=page_id, file_key_version=2))
        session.add(
            PendingFileDeletion(bucket_name="letters", storage_path="invented/path")
        )
        await session.flush()
        await session.execute(
            text("UPDATE pending_file_deletions SET not_before = now()")
        )

    async def read_rows(session: AsyncSession) -> list[tuple[object, ...]]:
        rows = await session.execute(
            text(
                "SELECT letter_pages.id, file_key_version, "
                "pending_file_deletions.storage_path, not_before "
                "FROM letter_pages CROSS JOIN pending_file_deletions"
            )
        )
        return [tuple(row) for row in rows]

    async def read_new_columns(session: AsyncSession) -> list[str]:
        names = await session.scalars(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' "
                "AND column_name IN ('file_key_version', 'not_before') "
                "ORDER BY column_name"
            )
        )
        return list(names)

    # Arrange
    asyncio.run(use_own_session(emptied_database_url, save_rows))
    configuration = build_alembic_configuration_for_test_database(emptied_database_url)

    # Act
    try:
        command.downgrade(configuration, PREVIOUS_MIGRATION_REVISION_ID)
        columns_after_downgrade = asyncio.run(
            use_own_session(emptied_database_url, read_new_columns)
        )
    finally:
        # The other tests need the newest version.
        command.upgrade(configuration, "head")

    # Assert: the rows are there, and nobody knows the key of the file any more.
    assert columns_after_downgrade == []
    assert asyncio.run(use_own_session(emptied_database_url, read_new_columns)) == [
        "file_key_version",
        "not_before",
    ]
    assert asyncio.run(use_own_session(emptied_database_url, read_rows)) == [
        (page_id, None, "invented/path", None)
    ]
