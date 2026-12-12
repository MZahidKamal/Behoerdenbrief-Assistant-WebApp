"""Integration tests: the table `reactivation_codes` (T-399) on the TestDB.

Most tests write rows through the model `ReactivationCode` with a real
session, so the model and the migration are checked together. A failed insert
must name its own constraint, so a test can never pass because of another
error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import CheckConstraint, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.users.models import ReactivationCode, User
from tests.factories.reactivation_codes import build_reactivation_code
from tests.factories.users import build_user
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
)

pytestmark = [allure.feature("users")]

# An old, invented time, so a test can set `created_at` itself.
OLD_TIME = datetime(2000, 1, 1, tzinfo=UTC)

# The migration just before `add_reactivation_codes_table` (T-074).
AUTHORITIES_MIGRATION_REVISION_ID = "5e93c88baaae"

# Every index of `reactivation_codes`, as Postgres writes it in `pg_indexes`.
EXPECTED_REACTIVATION_CODES_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_reactivation_codes ON public.reactivation_codes "
    "USING btree (id)",
    "CREATE UNIQUE INDEX uq_reactivation_codes_user_id "
    "ON public.reactivation_codes USING btree (user_id)",
]


@pytest.fixture
def alembic_configuration_before_reactivation_codes_with_open_default_rights(
    migrated_test_database_url: SecretStr,
) -> Iterator[Config]:
    """Bring the TestDB to the authorities migration and open the default rights.

    The base migration has closed the default rights. Without opening them
    again, a test of the revoke in `add_reactivation_codes_table` would pass
    even if that revoke did nothing.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    with open_default_rights_at_revision(
        migrated_test_database_url, AUTHORITIES_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        yield alembic_configuration


async def _add_and_flush(session: AsyncSession, row: User | ReactivationCode) -> None:
    session.add(row)
    await session.flush()


async def _add_user(session: AsyncSession) -> User:
    user = build_user()
    await _add_and_flush(session, user)
    return user


async def test_insert_reactivation_code_fills_defaults_when_columns_are_missing(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = await _add_user(test_database_session)
    reactivation_code = build_reactivation_code(user.id)

    # Act
    await _add_and_flush(test_database_session, reactivation_code)

    # Assert: `now()` is the start time of the transaction.
    transaction_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(reactivation_code.id, UUID)
    assert reactivation_code.used_at is None
    assert reactivation_code.failed_attempt_count == 0
    assert reactivation_code.created_at == transaction_time
    assert reactivation_code.updated_at == transaction_time


async def test_insert_reactivation_code_fails_when_user_already_has_a_code(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = await _add_user(test_database_session)
    await _add_and_flush(test_database_session, build_reactivation_code(user.id))

    # Act and assert: one code per user; a new request replaces the row.
    with pytest.raises(IntegrityError, match="uq_reactivation_codes_user_id"):
        await _add_and_flush(test_database_session, build_reactivation_code(user.id))


@pytest.mark.parametrize(
    ("column_values", "constraint_name"),
    [
        (
            {"failed_attempt_count": -1},
            "ck_reactivation_codes_failed_attempt_count_not_negative",
        ),
        ({"code_hash": "A" * 64}, "ck_reactivation_codes_code_hash_format"),
        ({"code_hash": "0" * 63}, "ck_reactivation_codes_code_hash_format"),
        (
            {"created_at": OLD_TIME, "expires_at": OLD_TIME},
            "ck_reactivation_codes_expires_after_created",
        ),
    ],
    ids=["negative_count", "uppercase_hash", "short_hash", "expires_at_created"],
)
async def test_insert_reactivation_code_fails_when_check_is_broken(
    test_database_session: AsyncSession,
    column_values: dict[str, object],
    constraint_name: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = await _add_user(test_database_session)
    reactivation_code = build_reactivation_code(user.id, **column_values)

    # Act and assert
    with pytest.raises(IntegrityError, match=constraint_name):
        await _add_and_flush(test_database_session, reactivation_code)


async def test_insert_reactivation_code_fails_when_user_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: an id that no users row has.
    reactivation_code = build_reactivation_code(uuid4())

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_reactivation_codes_user_id_users"):
        await _add_and_flush(test_database_session, reactivation_code)


async def test_delete_user_removes_reactivation_code_when_user_row_is_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    user = await _add_user(test_database_session)
    await _add_and_flush(test_database_session, build_reactivation_code(user.id))

    # Act: plain SQL, so no loaded object of the session is involved.
    await test_database_session.execute(
        text("DELETE FROM public.users WHERE id = :user_id"), {"user_id": user.id}
    )

    # Assert
    remaining_code_count = await test_database_session.scalar(
        text("SELECT count(*) FROM public.reactivation_codes WHERE user_id = :user_id"),
        {"user_id": user.id},
    )
    assert remaining_code_count == 0


async def test_reactivation_codes_foreign_key_cascades_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act: "c" means CASCADE in `pg_constraint.confdeltype`.
    delete_action = await test_database_session.scalar(
        text(
            "SELECT confdeltype::text FROM pg_constraint "
            "WHERE conname = 'fk_reactivation_codes_user_id_users'"
        )
    )

    # Assert
    assert delete_action == "c"


async def test_reactivation_codes_table_has_expected_indexes_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = 'reactivation_codes'"
        )
    )

    # Assert: the primary key and the unique user id; no other index.
    index_definitions = sorted(str(index_definition) for index_definition in result)
    assert index_definitions == sorted(EXPECTED_REACTIVATION_CODES_INDEX_DEFINITIONS)


async def test_reactivation_codes_table_has_row_level_security_without_policies(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    result = await test_database_session.execute(
        text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.reactivation_codes'::regclass"
        )
    )
    row_level_security_enabled, row_level_security_forced = result.one()
    policy_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM pg_policies "
            "WHERE schemaname = 'public' AND tablename = 'reactivation_codes'"
        )
    )

    # Assert: on, not forced, and no policy (deny-all).
    assert row_level_security_enabled is True
    assert row_level_security_forced is False
    assert policy_count == 0


async def test_select_reactivation_codes_returns_no_rows_for_authenticated_role(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: one row, and a SELECT right that the migration never gives.
    # Now only row level security can hide the row. The session is closed
    # without a commit, so the rows, the right and the role are rolled back.
    user = await _add_user(test_database_session)
    await _add_and_flush(test_database_session, build_reactivation_code(user.id))
    await test_database_session.execute(
        text("GRANT SELECT ON public.reactivation_codes TO authenticated")
    )
    await test_database_session.execute(text("SET LOCAL ROLE authenticated"))

    # Act
    visible_row_count = await test_database_session.scalar(
        text("SELECT count(*) FROM public.reactivation_codes")
    )

    # Assert
    assert visible_row_count == 0


def test_upgrade_head_revokes_reactivation_codes_rights_when_rights_are_open(
    alembic_configuration_before_reactivation_codes_with_open_default_rights: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act: `add_reactivation_codes_table` and every later migration run.
    command.upgrade(
        alembic_configuration_before_reactivation_codes_with_open_default_rights,
        "head",
    )

    # Assert: no Data API role has a right on the table.
    rights_by_role = asyncio.run(
        read_table_rights(migrated_test_database_url, "public.reactivation_codes")
    )
    assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


async def test_update_reactivation_code_sets_updated_at_to_transaction_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: a row with an old time in both columns.
    user = await _add_user(test_database_session)
    reactivation_code = build_reactivation_code(
        user.id, created_at=OLD_TIME, updated_at=OLD_TIME
    )
    await _add_and_flush(test_database_session, reactivation_code)

    # Act: the UPDATE does not set `updated_at`; the trigger must do it.
    reactivation_code.failed_attempt_count = 1
    await test_database_session.flush()

    # Assert: `now()` is the start time of the transaction.
    transaction_time = await test_database_session.scalar(select(func.now()))
    assert reactivation_code.updated_at == transaction_time
    assert reactivation_code.created_at == OLD_TIME


async def test_check_constraint_names_match_reactivation_code_model_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Arrange: Alembic does not compare CHECK constraints, so we compare names.
    model_check_names = sorted(
        str(constraint.name)
        for constraint in Base.metadata.tables["reactivation_codes"].constraints
        if isinstance(constraint, CheckConstraint)
    )

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'public.reactivation_codes'::regclass "
            "AND contype = 'c'"
        )
    )

    # Assert
    database_check_names = sorted(str(check_name) for check_name in result)
    assert database_check_names == model_check_names


def test_downgrade_removes_reactivation_codes_table_when_migration_ran(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    command.downgrade(alembic_configuration_at_head, AUTHORITIES_MIGRATION_REVISION_ID)

    # Assert
    assert (
        asyncio.run(
            read_relation_exists(
                migrated_test_database_url, "public.reactivation_codes"
            )
        )
        is False
    )
