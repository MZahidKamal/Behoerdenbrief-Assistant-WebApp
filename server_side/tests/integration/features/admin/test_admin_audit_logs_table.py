"""Integration tests: the table `admin_audit_logs` (T-111).

Most tests write rows through the model `AdminAuditLog` with a real session,
so the model and the migration are checked together. The trigger tests write
plain SQL, so they can set `created_at` from the time of the database.

The migration test is a normal `def` function, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
import re
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import CheckConstraint, TextClause, func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base, create_database_engine
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.models import AdminAuditLog
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, add_new_user
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import read_relation_exists

pytestmark = [allure.feature("admin")]

# Constraint names, as the migration writes them.
ACTION_TYPE_CHECK_NAME = "ck_admin_audit_logs_action_type_allowed_values"
ADMIN_USER_FOREIGN_KEY_NAME = "fk_admin_audit_logs_admin_user_id_users"

# The messages of the trigger functions, with the `%` parts filled in.
DELETE_REJECTED_MESSAGE = "admin_audit_logs rows are kept for 2 years"
UPDATE_REJECTED_MESSAGE = "admin_audit_logs rows cannot be changed"

# Error codes of Postgres: RAISE EXCEPTION, and a foreign key violation.
TRIGGER_ERROR_SQLSTATE = "P0001"
FOREIGN_KEY_VIOLATION_SQLSTATE = "23503"

# The migration just before `add_admin_audit_logs_table`.
PREVIOUS_MIGRATION_REVISION_ID = "ffb515687ccf"

# Every index of the table, as Postgres writes it in `pg_indexes`.
EXPECTED_ADMIN_AUDIT_LOGS_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_admin_audit_logs "
    "ON public.admin_audit_logs USING btree (id)",
    "CREATE INDEX ix_admin_audit_logs_admin_user_id_created_at "
    "ON public.admin_audit_logs USING btree (admin_user_id, created_at)",
    "CREATE INDEX ix_admin_audit_logs_target_table_target_id "
    "ON public.admin_audit_logs USING btree (target_table, target_id)",
]


async def _add_admin_audit_log(
    session: AsyncSession, admin_user_id: UUID
) -> AdminAuditLog:
    admin_audit_log = AdminAuditLog(
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.VIEW,
        target_table="users",
    )
    await add_and_flush(session, admin_audit_log)
    return admin_audit_log


async def _add_admin_audit_log_created_before(
    session: AsyncSession, admin_user_id: UUID, years: int, months: int
) -> UUID:
    # The age is counted from `now()` of the database, so it is exact.
    row_id: UUID = await session.scalar(
        text(
            "INSERT INTO public.admin_audit_logs "
            "(admin_user_id, action_type, target_table, created_at) "
            "VALUES (:admin_user_id, 'view', 'users', "
            "now() - make_interval(years => :years, months => :months)) "
            "RETURNING id"
        ),
        {"admin_user_id": admin_user_id, "years": years, "months": months},
    )
    return row_id


def _build_update_statement(row_id: UUID) -> TextClause:
    return text(
        "UPDATE public.admin_audit_logs SET target_table = 'authorities' "
        "WHERE id = :row_id"
    ).bindparams(row_id=row_id)


def _build_delete_statement(row_id: UUID) -> TextClause:
    return text("DELETE FROM public.admin_audit_logs WHERE id = :row_id").bindparams(
        row_id=row_id
    )


async def _expect_trigger_error(
    session: AsyncSession, statement: TextClause, expected_message: str
) -> None:
    # The savepoint keeps the session usable after the error.
    with pytest.raises(DBAPIError, match=re.escape(expected_message)) as error_info:
        async with session.begin_nested():
            await session.execute(statement)
    assert getattr(error_info.value.orig, "sqlstate", None) == TRIGGER_ERROR_SQLSTATE


async def _count_rows_with_id(session: AsyncSession, row_id: UUID) -> int:
    row_count: int = await session.scalar(
        text("SELECT count(*) FROM public.admin_audit_logs WHERE id = :row_id"),
        {"row_id": row_id},
    )
    return row_count


async def _count_trigger_functions(database_url: SecretStr) -> int:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            function_count: int = await connection.scalar(
                text(
                    "SELECT count(*) FROM pg_proc "
                    "WHERE pronamespace = 'public'::regnamespace AND proname IN "
                    "('reject_delete_before_retention_period', 'reject_update')"
                )
            )
            return function_count
    finally:
        await engine.dispose()


async def test_admin_audit_log_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.10")

    # Arrange
    admin_user = await add_new_user(test_database_session)

    # Act
    admin_audit_log = await _add_admin_audit_log(test_database_session, admin_user.id)

    # Assert: `now()` is the start time of the transaction.
    transaction_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(admin_audit_log.id, UUID)
    assert admin_audit_log.created_at == transaction_time


@pytest.mark.parametrize("action_type", list(AdminAuditActionType))
async def test_action_type_accepts_every_allowed_value(
    test_database_session: AsyncSession, action_type: AdminAuditActionType
) -> None:
    allure.dynamic.story("DATA_MODEL §3.10")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    statement = insert(AdminAuditLog).values(
        admin_user_id=admin_user.id, action_type=action_type, target_table="users"
    )

    # Act: the helper returns an error code instead of raising, so M8 fails
    # on this test's own assert.
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate is None


async def test_action_type_rejects_unknown_value(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.10")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    admin_audit_log = AdminAuditLog(
        admin_user_id=admin_user.id, action_type="export", target_table="users"
    )

    # Act and assert
    with pytest.raises(IntegrityError, match=ACTION_TYPE_CHECK_NAME):
        await add_and_flush(test_database_session, admin_audit_log)


async def test_action_type_values_match_database_check(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    check_definition = await test_database_session.scalar(
        text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = :check_name"
        ),
        {"check_name": ACTION_TYPE_CHECK_NAME},
    )

    # Assert
    database_values = sorted(re.findall(r"'([^']*)'::text", str(check_definition)))
    assert database_values == sorted(AdminAuditActionType)


async def test_admin_user_id_rejects_unknown_user(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: a user id that no users row has.
    with pytest.raises(IntegrityError, match=ADMIN_USER_FOREIGN_KEY_NAME):
        await _add_admin_audit_log(test_database_session, uuid4())


async def test_deleting_admin_user_with_audit_log_is_restricted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    await _add_admin_audit_log(test_database_session, admin_user.id)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        text("DELETE FROM public.users WHERE id = :user_id").bindparams(
            user_id=admin_user.id
        ),
    )

    # Assert: `RESTRICT` keeps the user while an audit log points to it.
    assert sqlstate == FOREIGN_KEY_VIOLATION_SQLSTATE


async def test_update_is_rejected_for_young_and_old_rows(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange: a new row, and a row older than the 2 years.
    admin_user = await add_new_user(test_database_session)
    young_row_id = await _add_admin_audit_log_created_before(
        test_database_session, admin_user.id, years=0, months=0
    )
    old_row_id = await _add_admin_audit_log_created_before(
        test_database_session, admin_user.id, years=3, months=0
    )

    # Act and assert
    await _expect_trigger_error(
        test_database_session,
        _build_update_statement(young_row_id),
        UPDATE_REJECTED_MESSAGE,
    )
    await _expect_trigger_error(
        test_database_session,
        _build_update_statement(old_row_id),
        UPDATE_REJECTED_MESSAGE,
    )


async def test_delete_is_rejected_for_row_younger_than_two_years(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange: older than 1 year, but younger than 2 years.
    admin_user = await add_new_user(test_database_session)
    row_id = await _add_admin_audit_log_created_before(
        test_database_session, admin_user.id, years=1, months=6
    )

    # Act and assert
    await _expect_trigger_error(
        test_database_session, _build_delete_statement(row_id), DELETE_REJECTED_MESSAGE
    )


async def test_delete_is_allowed_for_row_exactly_two_years_old(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange: `now()` is the same in the whole transaction, so the row is
    # exactly 2 years old when it is deleted.
    admin_user = await add_new_user(test_database_session)
    row_id = await _add_admin_audit_log_created_before(
        test_database_session, admin_user.id, years=2, months=0
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, _build_delete_statement(row_id)
    )

    # Assert
    assert sqlstate is None
    assert await _count_rows_with_id(test_database_session, row_id) == 0


async def test_delete_is_allowed_for_row_older_than_two_years(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    row_id = await _add_admin_audit_log_created_before(
        test_database_session, admin_user.id, years=2, months=1
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, _build_delete_statement(row_id)
    )

    # Assert
    assert sqlstate is None
    assert await _count_rows_with_id(test_database_session, row_id) == 0


async def test_row_level_security_is_enabled_not_forced(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    result = await test_database_session.execute(
        text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.admin_audit_logs'::regclass"
        )
    )
    row_level_security_enabled, row_level_security_forced = result.one()
    policy_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM pg_policies WHERE schemaname = 'public' "
            "AND tablename = 'admin_audit_logs'"
        )
    )

    # Assert: on, not forced, and no policy (deny-all).
    assert row_level_security_enabled is True
    assert row_level_security_forced is False
    assert policy_count == 0


async def test_data_api_roles_have_no_table_rights(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    rights_by_role = await read_table_rights(
        migrated_test_database_url, "public.admin_audit_logs"
    )

    # Assert
    assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


@pytest.mark.parametrize(
    "function_signature",
    ["public.reject_delete_before_retention_period()", "public.reject_update()"],
    ids=["reject_delete_before_retention_period", "reject_update"],
)
async def test_data_api_roles_cannot_execute_trigger_functions(
    test_database_session: AsyncSession, function_signature: str
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act: the check also counts rights that a role gets through PUBLIC.
    execute_rights_by_role: dict[str, bool] = {}
    for role_name in DATA_API_ROLE_NAMES:
        execute_rights_by_role[role_name] = bool(
            await test_database_session.scalar(
                text(
                    "SELECT has_function_privilege(:role_name, "
                    "CAST(:function_signature AS text), 'EXECUTE')"
                ),
                {"role_name": role_name, "function_signature": function_signature},
            )
        )

    # Assert
    assert execute_rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


async def test_indexes_match_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
            "AND tablename = 'admin_audit_logs'"
        )
    )

    # Assert
    index_definitions = sorted(str(index_definition) for index_definition in result)
    assert index_definitions == sorted(EXPECTED_ADMIN_AUDIT_LOGS_INDEX_DEFINITIONS)


async def test_check_constraint_names_match_admin_audit_log_model_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Arrange: Alembic does not compare CHECK constraints, so we compare names.
    table = Base.metadata.tables["admin_audit_logs"]
    model_check_names = sorted(
        str(constraint.name)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    )

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'public.admin_audit_logs'::regclass AND contype = 'c'"
        )
    )

    # Assert
    database_check_names = sorted(str(check_name) for check_name in result)
    assert database_check_names == model_check_names


def test_downgrade_removes_admin_audit_logs_table_and_functions(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)

    # Assert
    table_exists = asyncio.run(
        read_relation_exists(migrated_test_database_url, "public.admin_audit_logs")
    )
    assert table_exists is False
    assert asyncio.run(_count_trigger_functions(migrated_test_database_url)) == 0
