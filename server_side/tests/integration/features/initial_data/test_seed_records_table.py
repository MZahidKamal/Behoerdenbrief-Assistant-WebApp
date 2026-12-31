"""Integration tests: the table `seed_records` (T-192) on the TestDB.

The tests write rows through the model `SeedRecord` with a real session, so the
model and the migration are checked together. A refused row must name its own
constraint, so a test can never pass because of another error.

The migration tests are normal `def` functions, not `async def`, because our
`env.py` calls `asyncio.run(...)`.
"""

import asyncio
from uuid import UUID

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.initial_data.models import SeedRecord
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

pytestmark = [allure.feature("initial_data")]

TABLE_STORY = "DATA_MODEL §12"

# The migration just before `add_seed_records_table`.
PREVIOUS_MIGRATION_REVISION_ID = "f1c6a9d4e2b7"

# No row has this id. The table has no foreign key, so it is allowed.
INVENTED_ROW_ID = UUID("6f1d2f0e-0f53-4c1b-9d0a-3f1f3a5e7b11")


async def _add_seed_record(
    session: AsyncSession, seed_key: str = "authority:invented"
) -> SeedRecord:
    seed_record = SeedRecord(seed_key=seed_key, row_id=INVENTED_ROW_ID)
    await add_and_flush(session, seed_record)
    return seed_record


async def test_migrations_write_no_seed_record(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Assert
    assert await count_rows(test_database_session, SeedRecord) == 0


async def test_seed_record_keeps_the_id_of_a_row_that_is_gone(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    seed_record = await _add_seed_record(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert seed_record.row_id == INVENTED_ROW_ID
    assert seed_record.created_at == current_time


@pytest.mark.parametrize(
    ("missing_column_name", "insert_statement"),
    [
        (
            "seed_key",
            "INSERT INTO public.seed_records (row_id) VALUES (gen_random_uuid())",
        ),
        (
            "row_id",
            "INSERT INTO public.seed_records (seed_key) VALUES ('authority:invented')",
        ),
    ],
    ids=["seed_key", "row_id"],
)
async def test_insert_seed_record_fails_when_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str, insert_statement: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(text(insert_statement))


@pytest.mark.parametrize(
    "seed_key",
    [
        "authority:jobcenter",
        "authority:agentur-fuer-arbeit",
        "source:jobcenter:sgb-2-31a",
        "source:agentur-fuer-arbeit:text-sperrzeit",
        "authority:" + "a" * 90,
    ],
    ids=["authority", "two_hyphens", "source", "text_source", "100_characters"],
)
async def test_seed_record_accepts_keys_of_authorities_and_sources(
    test_database_session: AsyncSession, seed_key: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    await _add_seed_record(test_database_session, seed_key=seed_key)

    # Assert
    stored_key = await test_database_session.scalar(select(SeedRecord.seed_key))
    assert stored_key == seed_key


@pytest.mark.parametrize(
    "wrong_seed_key",
    [
        "",
        "jobcenter",
        "plan:monthly",
        "authority:",
        "authority:Jobcenter",
        "authority:job_center",
        "authority:-jobcenter",
        "authority:jobcenter-",
        "authority:job--center",
        "authority:jobcenter:sgb-2-31",
        "authority:jobcenter\n",
        "authority:behörde",
        "source:jobcenter",
        "source:jobcenter:",
        "source:jobcenter:sgb:2",
        " authority:jobcenter",
    ],
    ids=[
        "empty",
        "no_kind",
        "other_kind",
        "no_name",
        "capital_letter",
        "underscore",
        "hyphen_first",
        "hyphen_last",
        "two_hyphens",
        "authority_with_three_parts",
        "line_break",
        "umlaut",
        "source_with_two_parts",
        "source_without_name",
        "source_with_four_parts",
        "space_first",
    ],
)
async def test_seed_record_rejects_keys_with_a_wrong_form(
    test_database_session: AsyncSession, wrong_seed_key: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(IntegrityError, match='"ck_seed_records_seed_key_form"'):
        await _add_seed_record(test_database_session, seed_key=wrong_seed_key)


async def test_seed_record_rejects_a_key_with_101_characters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match='"ck_seed_records_seed_key_at_most_100_characters"'
    ):
        await _add_seed_record(test_database_session, seed_key="authority:" + "a" * 91)


async def test_seed_record_is_rejected_when_its_key_exists_already(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await _add_seed_record(test_database_session)

    # Act and assert: a plain INSERT, because a session already refuses a
    # second object with the same primary key.
    with pytest.raises(IntegrityError, match='"pk_seed_records"'):
        await test_database_session.execute(
            text(
                "INSERT INTO public.seed_records (seed_key, row_id) "
                "VALUES ('authority:invented', gen_random_uuid())"
            )
        )


async def test_seed_record_can_never_be_changed(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange
    await _add_seed_record(test_database_session)

    # Act and assert
    with pytest.raises(DBAPIError, match="seed_records"):
        await test_database_session.execute(
            update(SeedRecord).values(seed_key="authority:other")
        )


async def test_seed_records_table_has_only_the_reject_update_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "seed_records"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_update_on_seed_records "
        "BEFORE UPDATE ON public.seed_records "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
    ]


async def test_seed_records_table_has_only_the_primary_key_index(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "seed_records"
    )

    # Assert
    assert index_definitions == [
        "CREATE UNIQUE INDEX pk_seed_records "
        "ON public.seed_records USING btree (seed_key)",
    ]


async def test_seed_records_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "seed_records"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_seed_records_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, "seed_records")

    # Assert
    assert database_check_names == read_model_check_names("seed_records")


def test_upgrade_revokes_seed_record_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.seed_records")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_seed_records_and_upgrade_creates_them_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(migrated_test_database_url, "public.seed_records")
        )

    # Act and assert
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True
