"""Integration tests: `data_exports` and `data_export_files` (T-339) on the TestDB.

A refused row must name its own constraint, so a test can never pass because of
another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls `asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CommonErrorCode
from app.features.users.constants import (
    OPEN_DATA_EXPORT_STATUSES,
    DataExportErrorCode,
    DataExportStatus,
)
from app.features.users.models import DataExport, DataExportFile, User
from tests.factories.data_exports import build_data_export, build_data_export_file
from tests.support.database_rows import add_and_flush, add_new_user
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    build_alembic_configuration_for_test_database,
    open_default_rights_at_revision,
    read_relation_exists,
)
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

pytestmark = [allure.feature("users")]

TABLE_STORY = "DATA_MODEL §3.9"
TABLE_NAMES = ("data_exports", "data_export_files")

# The migration just before `add_data_exports_tables`.
PREVIOUS_MIGRATION_REVISION_ID = "e5a90c37b2d6"

INVENTED_END_TIME = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)


async def _add_export(
    session: AsyncSession,
    export_status: str = DataExportStatus.QUEUED,
    **column_values: object,
) -> DataExport:
    user = await add_new_user(session)
    data_export = build_data_export(user.id, export_status, **column_values)
    await add_and_flush(session, data_export)
    return data_export


async def test_export_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    data_export = await _add_export(test_database_session)
    file = build_data_export_file(data_export.id)
    await add_and_flush(test_database_session, file)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(data_export.id, UUID)
    assert data_export.work_start_count == 0
    assert data_export.created_at == current_time
    assert data_export.updated_at == current_time
    assert isinstance(file.id, UUID)
    assert file.created_at == current_time


@pytest.mark.parametrize("export_status", list(DataExportStatus))
async def test_export_accepts_every_status(
    test_database_session: AsyncSession, export_status: DataExportStatus
) -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Act
    data_export = await _add_export(test_database_session, export_status)

    # Assert
    assert data_export.export_status == export_status


@pytest.mark.parametrize(
    ("column_name", "allowed_values"),
    [("export_status", DataExportStatus), ("error_code", DataExportErrorCode)],
    ids=["status", "error_code"],
)
async def test_allowed_values_of_exports_match_the_constants(
    test_database_session: AsyncSession,
    column_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_data_exports_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(allowed_values)


def test_export_error_codes_contain_the_code_of_the_background_work() -> None:
    allure.dynamic.story("DATA_MODEL §11")

    # Assert: the shared background work stores this code.
    assert DataExportErrorCode.INTERNAL_ERROR == str(CommonErrorCode.INTERNAL_ERROR)


@pytest.mark.parametrize(
    ("export_status", "changed_values", "check_name"),
    [
        ("done", {}, "export_status_allowed_values"),
        ("failed", {"error_code": "llm_unavailable"}, "error_code_allowed_values"),
        ("failed", {"error_code": None}, "error_code_set_exactly_when_failed"),
        *(
            (
                export_status,
                {"error_code": "internal_error"},
                "error_code_set_exactly_when_failed",
            )
            for export_status in ("queued", "processing", "ready", "expired")
        ),
        *(
            (
                export_status,
                {"expires_at": None},
                "expires_at_set_exactly_when_ready_or_expired",
            )
            for export_status in ("ready", "expired")
        ),
        *(
            (
                export_status,
                {"expires_at": INVENTED_END_TIME},
                "expires_at_set_exactly_when_ready_or_expired",
            )
            for export_status in ("queued", "processing", "failed")
        ),
    ],
)
async def test_export_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    export_status: str,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(IntegrityError, match=f'"ck_data_exports_{check_name}"'):
        await _add_export(test_database_session, export_status, **changed_values)


@pytest.mark.parametrize(
    ("changed_values", "check_name"),
    [
        ({"part_number": 0}, "part_number_from_one"),
        ({"size_bytes": 0}, "size_bytes_above_zero"),
        ({"storage_path": ""}, "storage_path_not_empty"),
    ],
    ids=["part_number", "size", "path"],
)
async def test_export_file_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    data_export = await _add_export(test_database_session)
    file = build_data_export_file(data_export.id)
    for column_name, value in changed_values.items():
        setattr(file, column_name, value)

    # Act and assert
    with pytest.raises(IntegrityError, match=f'"ck_data_export_files_{check_name}"'):
        await add_and_flush(test_database_session, file)


@pytest.mark.parametrize("first_status", OPEN_DATA_EXPORT_STATUSES)
@pytest.mark.parametrize("second_status", OPEN_DATA_EXPORT_STATUSES)
async def test_second_open_export_of_a_user_is_rejected(
    test_database_session: AsyncSession, first_status: str, second_status: str
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    first_export = await _add_export(test_database_session, first_status)

    # Act and assert
    with pytest.raises(IntegrityError, match='"uq_data_exports_open_export"'):
        await add_and_flush(
            test_database_session,
            build_data_export(first_export.user_id, second_status),
        )


@pytest.mark.parametrize("ended_status", ["ready", "failed", "expired"])
async def test_ended_exports_do_not_stop_a_new_one(
    test_database_session: AsyncSession, ended_status: str
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange: two ended exports of the same user.
    first_export = await _add_export(test_database_session, ended_status)
    user_id = first_export.user_id
    await add_and_flush(test_database_session, build_data_export(user_id, ended_status))

    # Act
    await add_and_flush(test_database_session, build_data_export(user_id))

    # Assert
    export_count = await test_database_session.scalar(
        select(func.count()).where(DataExport.user_id == user_id)
    )
    assert export_count == 3


async def test_two_files_of_an_export_cannot_have_the_same_number(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    data_export = await _add_export(test_database_session)
    await add_and_flush(
        test_database_session, build_data_export_file(data_export.id, 1)
    )

    # Act and assert
    with pytest.raises(
        IntegrityError, match="uq_data_export_files_data_export_id_part_number"
    ):
        await add_and_flush(
            test_database_session, build_data_export_file(data_export.id, 1)
        )


async def test_two_files_cannot_have_the_same_path(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    first_export = await _add_export(test_database_session)
    second_export = await _add_export(test_database_session)
    path = f"{uuid4()}/{uuid4()}"
    await add_and_flush(
        test_database_session,
        build_data_export_file(first_export.id, storage_path=path),
    )

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_data_export_files_storage_path"):
        await add_and_flush(
            test_database_session,
            build_data_export_file(second_export.id, storage_path=path),
        )


async def test_one_update_can_turn_the_part_numbers_round(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    data_export = await _add_export(test_database_session)
    for part_number in (1, 2, 3):
        await add_and_flush(
            test_database_session,
            build_data_export_file(data_export.id, part_number, size_bytes=part_number),
        )

    # Act: a rule that is checked after each row would refuse this.
    await test_database_session.execute(
        update(DataExportFile)
        .where(DataExportFile.data_export_id == data_export.id)
        .values(part_number=4 - DataExportFile.part_number)
        .execution_options(synchronize_session=False)
    )

    # Assert
    rows = await test_database_session.execute(
        select(DataExportFile.part_number, DataExportFile.size_bytes).order_by(
            DataExportFile.part_number
        )
    )
    assert [tuple(row) for row in rows] == [(1, 3), (2, 2), (3, 1)]


async def test_delete_user_deletes_only_the_own_exports_and_files(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    deleted_export = await _add_export(test_database_session)
    kept_export = await _add_export(test_database_session)
    for data_export in (deleted_export, kept_export):
        await add_and_flush(
            test_database_session, build_data_export_file(data_export.id)
        )

    # Act
    await test_database_session.execute(
        delete(User).where(User.id == deleted_export.user_id)
    )

    # Assert
    export_ids = await test_database_session.scalars(select(DataExport.id))
    assert export_ids.all() == [kept_export.id]
    files_of = await test_database_session.scalars(
        select(DataExportFile.data_export_id)
    )
    assert files_of.all() == [kept_export.id]


async def test_foreign_keys_of_exports_use_cascade(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    key_of_exports = await read_constraint_definition(
        test_database_session, "fk_data_exports_user_id_users"
    )
    key_of_files = await read_constraint_definition(
        test_database_session, "fk_data_export_files_data_export_id_data_exports"
    )

    # Assert
    assert key_of_exports == (
        "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE"
    )
    assert key_of_files == (
        "FOREIGN KEY (data_export_id) REFERENCES data_exports(id) ON DELETE CASCADE"
    )


async def test_only_exports_have_the_updated_at_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    triggers_of_exports = await read_trigger_definitions(
        test_database_session, "data_exports"
    )
    triggers_of_files = await read_trigger_definitions(
        test_database_session, "data_export_files"
    )

    # Assert
    assert triggers_of_exports == [
        "CREATE TRIGGER set_updated_at_on_data_exports "
        "BEFORE UPDATE ON public.data_exports "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]
    assert triggers_of_files == []


async def test_export_tables_have_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    indexes_of_exports = await read_index_definitions(
        test_database_session, "data_exports"
    )
    indexes_of_files = await read_index_definitions(
        test_database_session, "data_export_files"
    )

    # Assert
    assert indexes_of_exports == [
        "CREATE INDEX ix_data_exports_expires_at "
        "ON public.data_exports USING btree (expires_at)",
        "CREATE INDEX ix_data_exports_user_id_created_at "
        "ON public.data_exports USING btree (user_id, created_at)",
        "CREATE UNIQUE INDEX pk_data_exports ON public.data_exports USING btree (id)",
        "CREATE UNIQUE INDEX uq_data_exports_open_export "
        "ON public.data_exports USING btree (user_id) "
        "WHERE (export_status = ANY (ARRAY['queued'::text, 'processing'::text]))",
    ]
    assert indexes_of_files == [
        "CREATE UNIQUE INDEX pk_data_export_files "
        "ON public.data_export_files USING btree (id)",
        "CREATE UNIQUE INDEX uq_data_export_files_data_export_id_part_number "
        "ON public.data_export_files USING btree (data_export_id, part_number)",
        "CREATE UNIQUE INDEX uq_data_export_files_storage_path "
        "ON public.data_export_files USING btree (storage_path)",
    ]


@pytest.mark.parametrize("table_name", TABLE_NAMES)
async def test_export_tables_have_deny_all_row_level_security(
    test_database_session: AsyncSession, table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, table_name
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


@pytest.mark.parametrize(
    ("table_name", "check_count"), [("data_exports", 4), ("data_export_files", 3)]
)
async def test_check_names_of_exports_match_the_model(
    test_database_session: AsyncSession, table_name: str, check_count: int
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, table_name)

    # Assert
    assert len(database_check_names) == check_count
    assert database_check_names == read_model_check_names(table_name)


def test_upgrade_revokes_export_rights_when_default_rights_are_open(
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
        for table_name in TABLE_NAMES:
            rights_by_role = asyncio.run(
                read_table_rights(migrated_test_database_url, f"public.{table_name}")
            )
            assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_both_export_tables(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.9")
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )

    def read_existing_tables() -> list[str]:
        return [
            table_name
            for table_name in TABLE_NAMES
            if asyncio.run(
                read_relation_exists(migrated_test_database_url, f"public.{table_name}")
            )
        ]

    try:
        # Act
        command.downgrade(alembic_configuration, PREVIOUS_MIGRATION_REVISION_ID)
        tables_after_downgrade = read_existing_tables()
    finally:
        # The other tests need the newest version.
        command.upgrade(alembic_configuration, "head")

    # Assert
    assert tables_after_downgrade == []
    assert read_existing_tables() == list(TABLE_NAMES)
