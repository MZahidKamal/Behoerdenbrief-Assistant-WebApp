"""Integration tests: the table `letter_translations` (T-407) on the TestDB.

Most tests write rows through the model `LetterTranslation` with a real
session, so the model and the migration are checked together. A refused row
must name its own constraint, so a test can never pass because of another
error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from uuid import uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.letters.models import LetterTranslation
from tests.factories.letters import INVENTED_ENCRYPTED_VALUE, build_letter_translation
from tests.support.database_rows import add_and_flush, add_new_letter
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import open_default_rights_at_revision
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("letters")]

TABLE_STORY = "DATA_MODEL §3.5"

# The migration just before `add_letter_translations_table`.
PREVIOUS_MIGRATION_REVISION_ID = "a371501a9d81"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_LETTER_TRANSLATIONS_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_letter_translations "
    "ON public.letter_translations USING btree (letter_id)",
]


async def _add_translation(session: AsyncSession) -> LetterTranslation:
    letter = await add_new_letter(session)
    translation = build_letter_translation(letter.id)
    await add_and_flush(session, translation)
    return translation


async def test_translation_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    translation = await _add_translation(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert translation.created_at == current_time
    assert translation.translation_encrypted == INVENTED_ENCRYPTED_VALUE


@pytest.mark.parametrize("missing_column_name", ["letter_id", "translation_encrypted"])
async def test_insert_translation_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT with NULL in the column.
    letter = await add_new_letter(test_database_session)
    column_values: dict[str, object] = {
        "letter_id": letter.id,
        "translation_encrypted": INVENTED_ENCRYPTED_VALUE,
        missing_column_name: None,
    }
    letter_translations_table = Base.metadata.tables["letter_translations"]

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(letter_translations_table).values(column_values)
        )


async def test_second_translation_of_a_letter_is_rejected(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT, because a session refuses two objects with the
    # same primary key before it asks the database.
    translation = await _add_translation(test_database_session)
    letter_translations_table = Base.metadata.tables["letter_translations"]

    # Act and assert
    with pytest.raises(IntegrityError, match="pk_letter_translations"):
        await test_database_session.execute(
            insert(letter_translations_table).values(
                letter_id=translation.letter_id,
                translation_encrypted=INVENTED_ENCRYPTED_VALUE,
            )
        )


async def test_translation_can_be_encrypted_again(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §5.3")

    # Arrange
    translation = await _add_translation(test_database_session)
    new_value = b"\x02invented encrypted bytes"

    # Act: no trigger refuses this update.
    translation.translation_encrypted = new_value
    await test_database_session.flush()

    # Assert
    await test_database_session.refresh(translation)
    assert translation.translation_encrypted == new_value


async def test_insert_translation_fails_when_letter_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `letters` row has.
    with pytest.raises(
        IntegrityError, match="fk_letter_translations_letter_id_letters"
    ):
        await add_and_flush(test_database_session, build_letter_translation(uuid4()))


async def test_foreign_key_of_translations_uses_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_letter_translations_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id) REFERENCES letters(id) ON DELETE CASCADE"
    )


async def test_translations_table_has_no_trigger_and_no_check(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "letter_translations"
    )
    check_names = await read_check_names(test_database_session, "letter_translations")

    # Assert
    assert trigger_definitions == []
    assert len(check_names) == 0


async def test_translations_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "letter_translations"
    )

    # Assert
    assert index_definitions == EXPECTED_LETTER_TRANSLATIONS_INDEX_DEFINITIONS


async def test_translations_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "letter_translations"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


def test_upgrade_revokes_translations_rights_when_rights_are_open(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: without open default rights, this test would pass even if the
    # migration revoked nothing (MEMORY D-205).
    with open_default_rights_at_revision(
        migrated_test_database_url, PREVIOUS_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        # Act
        command.upgrade(alembic_configuration, "head")

        # Assert
        rights_by_role = asyncio.run(
            read_table_rights(migrated_test_database_url, "public.letter_translations")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)
