"""Integration tests: the downgrade of `drop_user_authority_reference_numbers_table`.

T-401 drops `user_authority_reference_numbers`. The downgrade must create the
table again as `add_user_authority_reference_numbers_table` (`ffb515687ccf`)
did (DATA_MODEL §9, MEMORY D-256). The checks are the catalog checks of the
removed table tests (T-094).

The tests are normal `def` functions, not `async def`, for the same reason as
in `test_alembic_migrations.py`: our `env.py` calls `asyncio.run(...)`. Each
test brings the TestDB back to `head` in a `finally`.
"""

import asyncio
from dataclasses import dataclass

import allure
from alembic import command
from pydantic import SecretStr
from sqlalchemy import text

from app.core.database import create_database_engine
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    build_alembic_configuration_for_test_database,
    open_default_rights_at_revision,
    read_relation_exists,
)

pytestmark = [allure.feature("users")]

# Written out here, not read from the migration files.
DROP_REFERENCE_NUMBERS_REVISION_ID = "9931febd65f9"
ADMIN_AUDIT_LOGS_REVISION_ID = "d02202277414"
REFERENCE_NUMBERS_TABLE_NAME = "public.user_authority_reference_numbers"

# The catalog queries; fixed text, with no user input.
COLUMNS_QUERY = (
    "SELECT column_name, data_type, is_nullable, column_default "
    "FROM information_schema.columns WHERE table_schema = 'public' "
    "AND table_name = 'user_authority_reference_numbers' "
    "ORDER BY ordinal_position"
)
CHECK_NAMES_QUERY = (
    "SELECT conname FROM pg_constraint "
    "WHERE conrelid = 'public.user_authority_reference_numbers'::regclass "
    "AND contype = 'c' ORDER BY conname"
)
FOREIGN_KEY_DELETE_ACTIONS_QUERY = (
    "SELECT conname, confdeltype::text FROM pg_constraint "
    "WHERE conrelid = 'public.user_authority_reference_numbers'::regclass "
    "AND contype = 'f'"
)
INDEX_DEFINITIONS_QUERY = (
    "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
    "AND tablename = 'user_authority_reference_numbers' ORDER BY indexdef"
)
ROW_LEVEL_SECURITY_QUERY = (
    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
    "WHERE oid = 'public.user_authority_reference_numbers'::regclass"
)
POLICY_COUNT_QUERY = (
    "SELECT count(*) FROM pg_policies WHERE schemaname = 'public' "
    "AND tablename = 'user_authority_reference_numbers'"
)
TRIGGER_NAMES_QUERY = (
    "SELECT tgname FROM pg_trigger "
    "WHERE tgrelid = 'public.user_authority_reference_numbers'::regclass "
    "AND NOT tgisinternal ORDER BY tgname"
)

# The table as `ffb515687ccf` created it (MEMORY D-200).
EXPECTED_COLUMNS = [
    ("id", "uuid", "NO", "gen_random_uuid()"),
    ("user_id", "uuid", "NO", None),
    ("authority_id", "uuid", "NO", None),
    ("reference_label", "text", "NO", None),
    ("reference_number_encrypted", "bytea", "NO", None),
    ("created_at", "timestamp with time zone", "NO", "now()"),
    ("updated_at", "timestamp with time zone", "NO", "now()"),
]
EXPECTED_CHECK_NAMES = [
    "ck_user_authority_reference_numbers_reference_label_length",
    "ck_user_authority_reference_numbers_reference_label_trimmed",
]
# "c" means CASCADE and "r" means RESTRICT in `pg_constraint.confdeltype`.
EXPECTED_FOREIGN_KEY_DELETE_ACTIONS = {
    "fk_user_authority_reference_numbers_user_id_users": "c",
    "fk_user_authority_reference_numbers_authority_id_authorities": "r",
}
# The primary key, the unique pair and the `authority_id` index.
EXPECTED_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_user_authority_reference_numbers "
    "ON public.user_authority_reference_numbers USING btree (id)",
    "CREATE UNIQUE INDEX uq_user_authority_reference_numbers_user_id_authority_id "
    "ON public.user_authority_reference_numbers USING btree (user_id, authority_id)",
    "CREATE INDEX ix_user_authority_reference_numbers_authority_id "
    "ON public.user_authority_reference_numbers USING btree (authority_id)",
]
EXPECTED_TRIGGER_NAMES = ["set_updated_at_on_user_authority_reference_numbers"]


@dataclass(frozen=True, kw_only=True)
class ReferenceNumbersCatalog:
    """What the catalog says about the recreated table."""

    columns: list[tuple[str, str, str, str | None]]
    check_names: list[str]
    foreign_key_delete_actions: dict[str, str]
    index_definitions: list[str]
    row_level_security_enabled: bool
    row_level_security_forced: bool
    policy_count: int
    trigger_names: list[str]


async def _read_reference_numbers_catalog(
    database_url: SecretStr,
) -> ReferenceNumbersCatalog:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            column_rows = await connection.execute(text(COLUMNS_QUERY))
            columns = [
                (
                    str(column_name),
                    str(data_type),
                    str(is_nullable),
                    None if column_default is None else str(column_default),
                )
                for column_name, data_type, is_nullable, column_default in column_rows
            ]
            check_names = await connection.scalars(text(CHECK_NAMES_QUERY))
            delete_action_rows = await connection.execute(
                text(FOREIGN_KEY_DELETE_ACTIONS_QUERY)
            )
            index_definitions = await connection.scalars(text(INDEX_DEFINITIONS_QUERY))
            row_level_security_row = await connection.execute(
                text(ROW_LEVEL_SECURITY_QUERY)
            )
            row_level_security_enabled, row_level_security_forced = (
                row_level_security_row.one()
            )
            policy_count = await connection.scalar(text(POLICY_COUNT_QUERY))
            trigger_names = await connection.scalars(text(TRIGGER_NAMES_QUERY))
            return ReferenceNumbersCatalog(
                columns=columns,
                check_names=[str(check_name) for check_name in check_names],
                foreign_key_delete_actions={
                    str(name): str(action) for name, action in delete_action_rows
                },
                index_definitions=sorted(
                    str(index_definition) for index_definition in index_definitions
                ),
                row_level_security_enabled=bool(row_level_security_enabled),
                row_level_security_forced=bool(row_level_security_forced),
                policy_count=int(policy_count),
                trigger_names=[str(trigger_name) for trigger_name in trigger_names],
            )
    finally:
        await engine.dispose()


def test_drop_reference_numbers_migration_leaves_no_table_at_head(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act: only a read; the TestDB is at `head` between two tests.
    table_exists = asyncio.run(
        read_relation_exists(migrated_test_database_url, REFERENCE_NUMBERS_TABLE_NAME)
    )

    # Assert: `upgrade()` of `drop_user_authority_reference_numbers_table` ran.
    assert table_exists is False


def test_downgrade_recreates_reference_numbers_table_with_catalog_objects(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Arrange
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )

    try:
        # Act: run only the downgrade of `drop_user_authority_reference_numbers_table`.
        command.downgrade(alembic_configuration, ADMIN_AUDIT_LOGS_REVISION_ID)
        catalog = asyncio.run(
            _read_reference_numbers_catalog(migrated_test_database_url)
        )
    finally:
        # The TestDB never stays below `head` (ARCHITECTURE §9.2).
        command.upgrade(alembic_configuration, "head")

    # Assert: RLS on, not forced, and no policy (deny-all, DATA_MODEL §8).
    assert catalog == ReferenceNumbersCatalog(
        columns=EXPECTED_COLUMNS,
        check_names=EXPECTED_CHECK_NAMES,
        foreign_key_delete_actions=EXPECTED_FOREIGN_KEY_DELETE_ACTIONS,
        index_definitions=sorted(EXPECTED_INDEX_DEFINITIONS),
        row_level_security_enabled=True,
        row_level_security_forced=False,
        policy_count=0,
        trigger_names=EXPECTED_TRIGGER_NAMES,
    )


def test_downgrade_revokes_reference_numbers_rights_when_rights_are_open(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: open default rights at `head`, so a missing revoke would show.
    # The context closes the rights again and goes back to `head`.
    with open_default_rights_at_revision(
        migrated_test_database_url, DROP_REFERENCE_NUMBERS_REVISION_ID
    ) as alembic_configuration:
        # Act
        command.downgrade(alembic_configuration, ADMIN_AUDIT_LOGS_REVISION_ID)
        rights_by_role = asyncio.run(
            read_table_rights(migrated_test_database_url, REFERENCE_NUMBERS_TABLE_NAME)
        )

    # Assert: no Data API role has a right on the recreated table.
    assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)
