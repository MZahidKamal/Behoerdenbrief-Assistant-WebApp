"""Integration tests: the table `letter_pages` (T-213) on the TestDB.

Most tests write rows through the model `LetterPage` with a real session, so
the model and the migration are checked together. A refused row must name its
own constraint, so a test can never pass because of another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.letters.constants import LetterPageContentType
from app.features.letters.models import Letter, LetterPage
from tests.factories.letters import build_letter_page, build_letter_page_column_values
from tests.support.database_rows import add_and_flush, add_new_letter, count_rows
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import open_default_rights_at_revision
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_allowed_values_of_check,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("letters")]

TABLE_STORY = "DATA_MODEL §3.5"

# The migration just before `add_letter_pages_table`.
PREVIOUS_MIGRATION_REVISION_ID = "9c5951e0c135"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_LETTER_PAGES_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_letter_pages ON public.letter_pages USING btree (id)",
    "CREATE UNIQUE INDEX uq_letter_pages_letter_id_page_number "
    "ON public.letter_pages USING btree (letter_id, page_number)",
    "CREATE UNIQUE INDEX uq_letter_pages_storage_path "
    "ON public.letter_pages USING btree (storage_path)",
]


async def _add_page(session: AsyncSession, **column_values: object) -> LetterPage:
    letter = await add_new_letter(session)
    page = build_letter_page(letter.id, **column_values)
    await add_and_flush(session, page)
    return page


async def test_letter_page_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    page = await _add_page(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(page.id, UUID)
    assert page.created_at == current_time


@pytest.mark.parametrize(
    "missing_column_name", ["letter_id", "page_number", "storage_path", "content_type"]
)
async def test_insert_page_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    letter = await add_new_letter(test_database_session)
    column_values = build_letter_page_column_values(letter.id)
    del column_values[missing_column_name]
    letter_pages_table = Base.metadata.tables["letter_pages"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(letter_pages_table).values(column_values)
        )


async def test_letter_accepts_ten_pages(test_database_session: AsyncSession) -> None:
    allure.dynamic.story("U-08")

    # Arrange
    letter = await add_new_letter(test_database_session)

    # Act
    for page_number in range(1, 11):
        await add_and_flush(
            test_database_session, build_letter_page(letter.id, page_number=page_number)
        )

    # Assert
    assert await count_rows(test_database_session, LetterPage) == 10


@pytest.mark.parametrize("content_type", list(LetterPageContentType))
async def test_page_accepts_every_content_type(
    test_database_session: AsyncSession, content_type: LetterPageContentType
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    page = await _add_page(test_database_session, content_type=content_type)

    # Assert
    assert page.content_type == content_type


@pytest.mark.parametrize("file_key_version", [None, 1, 255])
async def test_page_accepts_an_unknown_and_every_real_key_version(
    test_database_session: AsyncSession, file_key_version: int | None
) -> None:
    allure.dynamic.story("SECURITY §5.3")

    page = await _add_page(test_database_session, file_key_version=file_key_version)

    assert page.file_key_version == file_key_version


async def test_allowed_content_types_match_the_constants(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, "ck_letter_pages_content_type_allowed_values"
    )

    # Assert
    assert database_values == sorted(LetterPageContentType)


@pytest.mark.parametrize(
    ("changed_values", "check_name"),
    [
        ({"page_number": 0}, "page_number_between_1_and_10"),
        ({"page_number": 11}, "page_number_between_1_and_10"),
        ({"content_type": "image/gif"}, "content_type_allowed_values"),
        ({"storage_path": ""}, "storage_path_not_empty"),
        ({"file_key_version": 0}, "file_key_version_between_1_and_255"),
        ({"file_key_version": 256}, "file_key_version_between_1_and_255"),
    ],
    ids=["page_0", "page_11", "content_type", "storage_path", "key_0", "key_256"],
)
async def test_page_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_letter_pages_{check_name}"'):
        await _add_page(test_database_session, **changed_values)


async def test_page_number_is_rejected_when_letter_has_it_already(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    page = await _add_page(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_letter_pages_letter_id_page_number"):
        await add_and_flush(test_database_session, build_letter_page(page.letter_id))


async def test_page_number_is_accepted_when_another_letter_has_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act: the helper makes a new letter for each page.
    await _add_page(test_database_session)
    await _add_page(test_database_session)

    # Assert
    assert await count_rows(test_database_session, LetterPage) == 2


async def test_storage_path_is_rejected_when_another_page_has_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    page = await _add_page(test_database_session)

    # Act and assert: also a page of another letter never shares the file.
    with pytest.raises(IntegrityError, match="uq_letter_pages_storage_path"):
        await _add_page(test_database_session, storage_path=page.storage_path)


async def test_page_is_replaced_by_its_cleaned_image(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange
    page = await _add_page(test_database_session, content_type="image/heic")
    new_path = f"{uuid4()}/{page.letter_id}/{uuid4()}"

    # Act: no trigger refuses this update.
    page.storage_path = new_path
    page.content_type = LetterPageContentType.JPEG
    await test_database_session.flush()

    # Assert
    await test_database_session.refresh(page)
    assert (page.storage_path, page.content_type) == (new_path, "image/jpeg")


async def test_insert_page_fails_when_letter_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `letters` row has.
    with pytest.raises(IntegrityError, match="fk_letter_pages_letter_id_letters"):
        await add_and_flush(test_database_session, build_letter_page(uuid4()))


async def test_delete_letter_deletes_only_its_own_pages(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-04")

    # Arrange: a letter with two pages, and a page of another letter.
    page = await _add_page(test_database_session)
    await add_and_flush(
        test_database_session, build_letter_page(page.letter_id, page_number=2)
    )
    other_page = await _add_page(test_database_session)

    # Act
    await test_database_session.execute(
        delete(Letter).where(Letter.id == page.letter_id)
    )

    # Assert
    page_ids = (await test_database_session.scalars(select(LetterPage.id))).all()
    assert page_ids == [other_page.id]


async def test_foreign_key_of_pages_uses_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, "fk_letter_pages_letter_id_letters"
    )

    # Assert
    assert foreign_key_definition == (
        "FOREIGN KEY (letter_id) REFERENCES letters(id) ON DELETE CASCADE"
    )


async def test_pages_table_has_no_trigger(test_database_session: AsyncSession) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "letter_pages"
    )

    # Assert
    assert trigger_definitions == []


async def test_pages_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "letter_pages"
    )

    # Assert
    assert index_definitions == EXPECTED_LETTER_PAGES_INDEX_DEFINITIONS


async def test_pages_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "letter_pages"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_pages_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, "letter_pages")

    # Assert
    assert database_check_names == read_model_check_names("letter_pages")


def test_upgrade_revokes_pages_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.letter_pages")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)
