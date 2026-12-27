"""Integration tests: all letter tables together (T-212 to T-214, T-407).

Deleting a letter must remove all its personal data and nothing else (PRD
H-04). The migrations must also run down and up when the tables have rows.

The migration test is a normal `def` function, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import date
from uuid import UUID, uuid4

import allure
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine
from app.features.letters.constants import LetterHeaderVersionSource
from app.features.letters.models import (
    Letter,
    LetterExplanation,
    LetterHeaderVersion,
    LetterPage,
    LetterTranslation,
)
from app.features.notifications.models import Reminder
from app.features.replies.models import LetterChatMessage, ReplyDocument, ReplyPreview
from app.features.transactions.models import TokenUsage, Transaction
from tests.factories.letters import (
    build_letter,
    build_letter_explanation,
    build_letter_header_version,
    build_letter_page,
    build_letter_translation,
)
from tests.factories.reminders import build_reminder
from tests.factories.replies import (
    build_chat_message,
    build_reply_document,
    build_reply_preview,
)
from tests.factories.transactions import build_token_usage, build_transaction
from tests.factories.users import build_user
from tests.support.database_rows import (
    add_and_flush,
    add_new_letter,
    save_and_commit_rows,
)
from tests.support.migrations import read_relation_exists

pytestmark = [allure.feature("letters")]

LETTER_TABLE_NAMES = (
    "letters",
    "letter_pages",
    "letter_explanations",
    "letter_header_versions",
    "letter_translations",
    "reply_previews",
    "letter_chat_messages",
    "reply_documents",
    "reminders",
)


async def _add_letter_with_all_rows(session: AsyncSession) -> tuple[UUID, UUID]:
    # Returns the id of the letter and the id of its transaction.
    letter = await add_new_letter(session)
    transaction = build_transaction(letter.user_id, letter_id=letter.id)
    for row in (
        build_letter_page(letter.id, page_number=1),
        build_letter_page(letter.id, page_number=2),
        build_letter_explanation(letter.id),
        build_letter_header_version(letter.id, letter.user_id),
        build_letter_header_version(
            letter.id,
            letter.user_id,
            version_number=2,
            version_source=LetterHeaderVersionSource.USER,
            confirmed_at=letter.created_at,
        ),
        build_letter_translation(letter.id),
        build_reply_preview(letter.id, "ready"),
        build_chat_message(letter.id),
        build_chat_message(letter.id, "assistant", "queued"),
        build_reply_document(letter.id, "sent"),
        build_reply_document(letter.id, "locked", version_number=2),
        build_reply_document(letter.id),
        build_reminder(letter.id, letter.user_id),
        build_reminder(letter.id, letter.user_id, "sent", remind_on=date(2026, 12, 13)),
        transaction,
    ):
        await add_and_flush(session, row)
    await add_and_flush(session, build_token_usage(transaction.id))
    return letter.id, transaction.id


async def test_delete_letter_removes_its_rows_and_no_others(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange
    deleted_id, deleted_transaction_id = await _add_letter_with_all_rows(
        test_database_session
    )
    other_id, other_transaction_id = await _add_letter_with_all_rows(
        test_database_session
    )

    # Act
    await test_database_session.execute(delete(Letter).where(Letter.id == deleted_id))

    # Assert: only the rows of the other letter are left.
    for letter_id_column, expected_count in (
        (Letter.id, 1),
        (LetterPage.letter_id, 2),
        (LetterExplanation.letter_id, 1),
        (LetterHeaderVersion.letter_id, 2),
        (LetterTranslation.letter_id, 1),
        (ReplyPreview.letter_id, 1),
        (LetterChatMessage.letter_id, 2),
        (ReplyDocument.letter_id, 3),
        (Reminder.letter_id, 2),
    ):
        letter_ids = (
            await test_database_session.scalars(select(letter_id_column))
        ).all()
        assert letter_ids == [other_id] * expected_count, str(letter_id_column)

    # Assert: both transactions and their token usages stay.
    letter_id_by_transaction_id = {
        transaction_id: letter_id
        for transaction_id, letter_id in await test_database_session.execute(
            select(Transaction.id, Transaction.letter_id)
        )
    }
    assert letter_id_by_transaction_id == {
        deleted_transaction_id: None,
        other_transaction_id: other_id,
    }
    transaction_ids = await test_database_session.scalars(
        select(TokenUsage.transaction_id)
    )
    assert set(transaction_ids.all()) == {deleted_transaction_id, other_transaction_id}


def test_migrations_run_down_to_base_and_up_when_tables_have_rows(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("RULES §9")

    def read_existing_table_names() -> list[str]:
        return [
            table_name
            for table_name in LETTER_TABLE_NAMES
            if asyncio.run(
                read_relation_exists(migrated_test_database_url, f"public.{table_name}")
            )
        ]

    # Arrange
    asyncio.run(_save_letter_with_all_rows(migrated_test_database_url))

    # Act and assert
    command.downgrade(alembic_configuration_at_head, "base")
    assert read_existing_table_names() == []

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_existing_table_names() == list(LETTER_TABLE_NAMES)


async def _save_letter_with_all_rows(database_url: SecretStr) -> None:
    user_id, letter_id, transaction_id = uuid4(), uuid4(), uuid4()
    engine = create_database_engine(database_url)
    try:
        # One after the other: without a relationship between the models, a
        # session does not know which row must come first.
        for row in (
            build_user(id=user_id),
            build_letter(user_id, id=letter_id),
            build_letter_page(letter_id),
            build_letter_explanation(letter_id),
            build_letter_header_version(letter_id, user_id),
            build_letter_translation(letter_id),
            build_reply_preview(letter_id, "ready"),
            build_chat_message(letter_id),
            build_chat_message(letter_id, "assistant", "queued"),
            build_reply_document(letter_id, "sent"),
            build_reply_document(letter_id),
            build_reminder(letter_id, user_id),
            build_transaction(user_id, id=transaction_id, letter_id=letter_id),
            build_token_usage(transaction_id),
        ):
            await save_and_commit_rows(engine, row)
    finally:
        await engine.dispose()
