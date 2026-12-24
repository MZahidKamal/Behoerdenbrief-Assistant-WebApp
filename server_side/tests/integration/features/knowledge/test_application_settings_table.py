"""Integration tests: the table `application_settings` (T-169) on the TestDB.

The tests write rows through the model `ApplicationSetting` with a real
session, so the model and the migration are checked together. A refused row
must name its own constraint, so a test can never pass because of another
error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge.models import ApplicationSetting
from tests.support.database_rows import add_and_flush, count_rows
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("knowledge")]

TABLE_STORY = "DATA_MODEL §3.3"

# The migration just before `add_application_settings_table`.
PREVIOUS_MIGRATION_REVISION_ID = "df32b4ffde89"


async def _add_setting(
    session: AsyncSession,
    setting_key: str = "invented_setting",
    setting_value: object = 30,
) -> ApplicationSetting:
    application_setting = ApplicationSetting(
        setting_key=setting_key, setting_value=setting_value
    )
    await add_and_flush(session, application_setting)
    return application_setting


async def test_migrations_write_no_setting(test_database_session: AsyncSession) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Assert
    assert await count_rows(test_database_session, ApplicationSetting) == 0


async def test_setting_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    application_setting = await _add_setting(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert application_setting.created_at == current_time
    assert application_setting.updated_at == current_time


@pytest.mark.parametrize(
    "setting_value",
    [30, 0, False, "", "Text", [], {"invented_name": None}],
    ids=["number", "zero", "false", "empty_text", "text", "list", "object"],
)
async def test_setting_gives_the_saved_json_value_back(
    test_database_session: AsyncSession, setting_value: object
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await _add_setting(test_database_session, setting_value=setting_value)

    # Act
    stored_value = await test_database_session.scalar(
        select(ApplicationSetting.setting_value)
    )

    # Assert: `False` and `0` are equal in Python, so the type counts too.
    assert stored_value == setting_value
    assert type(stored_value) is type(setting_value)


@pytest.mark.parametrize(
    ("missing_column_name", "insert_statement"),
    [
        (
            "setting_key",
            "INSERT INTO public.application_settings (setting_value) VALUES ('30')",
        ),
        (
            "setting_value",
            "INSERT INTO public.application_settings (setting_key) VALUES ('invented')",
        ),
    ],
    ids=["setting_key", "setting_value"],
)
async def test_insert_setting_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str, insert_statement: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(text(insert_statement))


async def test_setting_rejects_the_json_value_null(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: SQLAlchemy writes `None` as the JSON value `null` here.
    with pytest.raises(
        IntegrityError, match='"ck_application_settings_setting_value_not_json_null"'
    ):
        await _add_setting(test_database_session, setting_value=None)


@pytest.mark.parametrize(
    "setting_key",
    ["a", "recrawl_interval_days", "limit_2", "a" * 64],
    ids=["one_letter", "words", "digit", "64_characters"],
)
async def test_setting_accepts_snake_case_keys(
    test_database_session: AsyncSession, setting_key: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await _add_setting(test_database_session, setting_key=setting_key)

    # Assert
    stored_key = await test_database_session.scalar(
        select(ApplicationSetting.setting_key)
    )
    assert stored_key == setting_key


@pytest.mark.parametrize(
    "wrong_setting_key",
    [
        "",
        "Recrawl",
        "recrawl-interval",
        "recrawl interval",
        "2_days",
        "_days",
        "days_",
        "days__left",
        "days\n",
        "tägliche_zahl",
    ],
    ids=[
        "empty",
        "capital_letter",
        "hyphen",
        "space",
        "digit_first",
        "underscore_first",
        "underscore_last",
        "two_underscores",
        "line_break",
        "umlaut",
    ],
)
async def test_setting_rejects_keys_that_are_not_snake_case(
    test_database_session: AsyncSession, wrong_setting_key: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match='"ck_application_settings_setting_key_snake_case"'
    ):
        await _add_setting(test_database_session, setting_key=wrong_setting_key)


async def test_setting_rejects_a_key_with_65_characters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match='"ck_application_settings_setting_key_at_most_64_characters"',
    ):
        await _add_setting(test_database_session, setting_key="a" * 65)


async def test_setting_is_rejected_when_its_key_exists_already(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await _add_setting(test_database_session)

    # Act and assert: a plain INSERT, because a session already refuses a
    # second object with the same primary key.
    with pytest.raises(IntegrityError, match='"pk_application_settings"'):
        await test_database_session.execute(
            text(
                "INSERT INTO public.application_settings (setting_key, setting_value) "
                "VALUES ('invented_setting', '31')"
            )
        )


async def test_update_setting_sets_updated_at(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: an old time, because `now()` stays the same in one transaction.
    old_time = datetime(2026, 1, 1, tzinfo=UTC)
    application_setting = ApplicationSetting(
        setting_key="invented_setting", setting_value=30, updated_at=old_time
    )
    await add_and_flush(test_database_session, application_setting)
    updated_at_before = application_setting.updated_at

    # Act
    application_setting.setting_value = 31
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert updated_at_before == old_time
    assert application_setting.updated_at == current_time


async def test_settings_table_has_only_the_updated_at_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "application_settings"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER set_updated_at_on_application_settings "
        "BEFORE UPDATE ON public.application_settings "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_settings_table_has_only_the_primary_key_index(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "application_settings"
    )

    # Assert
    assert index_definitions == [
        "CREATE UNIQUE INDEX pk_application_settings "
        "ON public.application_settings USING btree (setting_key)",
    ]


async def test_settings_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "application_settings"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_settings_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(
        test_database_session, "application_settings"
    )

    # Assert
    assert database_check_names == read_model_check_names("application_settings")


def test_upgrade_revokes_settings_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.application_settings")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_settings_and_upgrade_creates_them_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(
                migrated_test_database_url, "public.application_settings"
            )
        )

    # Act and assert
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True
