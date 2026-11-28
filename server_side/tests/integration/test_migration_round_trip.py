"""Integration tests: all migrations run up, down and up again (RULES §9).

The tests use the real migrations in `migrations/versions/`, so every new
migration is checked here without a change to this file. They compare schema
snapshots (`tests/support/migrations.py`), so a downgrade that forgets an
object fails with the name of that object.

The fixture brings the TestDB to `base` with the same downgrades that these
tests check. So the first test checks `base` against a fixed, known state: no
objects in `public` and only the extensions of a new database. The other two
tests compare against the `base` that the fixture made, and rely on the
first test for it.

One exception is expected (MEMORY D-058): a downgrade never gives the default
rights back. So the default rights are checked on their own: after a
downgrade they must stay as they were before it.

This file is the example for Allure labels in later tests (RULES §10.3):
`feature` once for the file, `story` inside each test, and steps in longer
tests.

The tests are normal `def` functions, not `async def`, for the same reason as
in `test_alembic_migrations.py`: our `env.py` calls `asyncio.run(...)`.
"""

import asyncio

import allure
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import SecretStr

from tests.support.migrations import read_schema_snapshot

pytestmark = [allure.feature("server")]

# The rule these tests check. No PRD id applies (RULES §10.3, MEMORY D-119).
MIGRATION_ROUND_TRIP_STORY = "RULES §9"

# A downgrade keeps these closed on purpose (MEMORY D-058).
DEFAULT_RIGHTS_OBJECT_KIND = "default_rights"

# The kinds of objects that live in `public`. At `base` none may be left.
PUBLIC_SCHEMA_OBJECT_KINDS = (
    "relations",
    "columns",
    "constraints",
    "indexes",
    "functions",
    "triggers",
    "policies",
)

# A new database from `CREATE DATABASE` (README) has only these extensions.
# Every other extension comes from a migration, so at `base` it must be gone.
NEW_DATABASE_EXTENSION_NAMES = ["plpgsql"]


def _remove_default_rights(
    schema_snapshot: dict[str, list[str]],
) -> dict[str, list[str]]:
    return {
        object_kind: lines
        for object_kind, lines in schema_snapshot.items()
        if object_kind != DEFAULT_RIGHTS_OBJECT_KIND
    }


def _list_revision_ids_from_base_to_head(
    alembic_configuration: Config,
) -> list[str]:
    # Alembic walks from the head down to the first migration, so the list
    # is turned around: the oldest migration comes first.
    script_directory = ScriptDirectory.from_config(alembic_configuration)
    revision_ids = [
        script.revision
        for script in script_directory.walk_revisions(base="base", head="heads")
    ]
    revision_ids.reverse()
    return revision_ids


def test_downgrade_base_leaves_no_migration_objects_when_all_migrations_ran(
    alembic_configuration_at_base: Config,
    test_database_url: SecretStr,
) -> None:
    allure.dynamic.story(MIGRATION_ROUND_TRIP_STORY)

    # Arrange
    command.upgrade(alembic_configuration_at_base, "head")

    # Act
    command.downgrade(alembic_configuration_at_base, "base")

    # Assert: nothing of any migration is left in `public`.
    schema_snapshot_at_base = asyncio.run(read_schema_snapshot(test_database_url))
    for object_kind in PUBLIC_SCHEMA_OBJECT_KINDS:
        assert schema_snapshot_at_base[object_kind] == [], object_kind

    # Assert: no extension of any migration is left, in any schema. The first
    # word of each line is the extension name (`tests/support/migrations.py`).
    extension_names_at_base = [
        line.split(" ")[0] for line in schema_snapshot_at_base["extensions"]
    ]
    assert extension_names_at_base == NEW_DATABASE_EXTENSION_NAMES


def test_upgrade_head_builds_same_schema_when_all_migrations_ran_down_and_up(
    alembic_configuration_at_base: Config,
    test_database_url: SecretStr,
) -> None:
    allure.dynamic.story(MIGRATION_ROUND_TRIP_STORY)

    # Arrange
    with allure.step("Read the schema at base"):
        first_schema_at_base = asyncio.run(read_schema_snapshot(test_database_url))
    with allure.step("Upgrade to head"):
        command.upgrade(alembic_configuration_at_base, "head")
        first_schema_at_head = asyncio.run(read_schema_snapshot(test_database_url))

    # Act
    with allure.step("Downgrade to base"):
        command.downgrade(alembic_configuration_at_base, "base")
        second_schema_at_base = asyncio.run(read_schema_snapshot(test_database_url))
    with allure.step("Upgrade to head again"):
        command.upgrade(alembic_configuration_at_base, "head")
        second_schema_at_head = asyncio.run(read_schema_snapshot(test_database_url))

    # Assert: the downgrade removed everything except the default rights,
    # which stay as they were at head (MEMORY D-058).
    assert _remove_default_rights(second_schema_at_base) == _remove_default_rights(
        first_schema_at_base
    )
    assert (
        second_schema_at_base[DEFAULT_RIGHTS_OBJECT_KIND]
        == first_schema_at_head[DEFAULT_RIGHTS_OBJECT_KIND]
    )

    # Assert: the second upgrade built exactly the same schema.
    assert second_schema_at_head == first_schema_at_head


def test_each_migration_runs_up_down_and_up_when_applied_one_by_one(
    alembic_configuration_at_base: Config,
    test_database_url: SecretStr,
) -> None:
    allure.dynamic.story(MIGRATION_ROUND_TRIP_STORY)

    # Arrange
    revision_ids = _list_revision_ids_from_base_to_head(alembic_configuration_at_base)

    # Act and assert, one migration at a time (the "stairway" test). A later
    # migration cannot hide a broken downgrade of an earlier one this way.
    for revision_id in revision_ids:
        with allure.step(f"Migration {revision_id}: up, down, up"):
            schema_before_upgrade = asyncio.run(read_schema_snapshot(test_database_url))

            command.upgrade(alembic_configuration_at_base, revision_id)
            schema_after_upgrade = asyncio.run(read_schema_snapshot(test_database_url))

            # Our history has no branches, so "-1" is the migration before.
            command.downgrade(alembic_configuration_at_base, "-1")
            schema_after_downgrade = asyncio.run(
                read_schema_snapshot(test_database_url)
            )

            command.upgrade(alembic_configuration_at_base, revision_id)
            schema_after_second_upgrade = asyncio.run(
                read_schema_snapshot(test_database_url)
            )

            # The downgrade undid this migration, except the default rights,
            # which stay as they were after the upgrade (MEMORY D-058).
            assert _remove_default_rights(
                schema_after_downgrade
            ) == _remove_default_rights(schema_before_upgrade), revision_id
            assert (
                schema_after_downgrade[DEFAULT_RIGHTS_OBJECT_KIND]
                == schema_after_upgrade[DEFAULT_RIGHTS_OBJECT_KIND]
            ), revision_id

            # The second upgrade built the same schema as the first one.
            assert schema_after_second_upgrade == schema_after_upgrade, revision_id
