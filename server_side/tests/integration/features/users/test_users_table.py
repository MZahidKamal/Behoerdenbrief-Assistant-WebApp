"""Integration tests: the table `users` (T-073) on the TestDB.

Most tests write rows through the model `User` with a real session, so the
model and the migration are checked together. A failed insert must name its
own constraint, so a test can never pass because of another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

import allure
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from pydantic import SecretStr
from sqlalchemy import CheckConstraint, delete, func, insert, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base, create_database_engine
from app.features.users.constants import AccountStatus, UserRole
from app.features.users.models import User
from tests.factories.users import build_user, build_user_column_values
from tests.support.database_cleanup import empty_application_tables
from tests.support.default_rights import (
    CLOSED_DEFAULT_RIGHTS_STATEMENTS,
    DATA_API_ROLE_NAMES,
    OPEN_DEFAULT_RIGHTS_STATEMENTS,
    execute_statements,
)
from tests.support.migrations import build_alembic_configuration_for_test_database

pytestmark = [allure.feature("users")]

# The migration just before `add_users_table` (T-038).
BASE_MIGRATION_REVISION_ID = "36e00defc17a"

# The sequence of the customer numbers (DATA_MODEL §1).
CUSTOMER_NUMBER_SEQUENCE_NAME = "public.users_customer_number_sequence"

# An email address ends with this invented domain in these tests.
INVENTED_EMAIL_DOMAIN = "@example.test"

# Every index of `users`, as Postgres writes it in `pg_indexes`. The primary
# key and the unique constraints bring their own indexes (DATA_MODEL §7).
EXPECTED_USERS_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_users_identity_data_retained_until ON public.users "
    "USING btree (identity_data_retained_until) "
    "WHERE (account_status = 'deleted'::text)",
    "CREATE INDEX ix_users_last_login_at ON public.users USING btree (last_login_at)",
    "CREATE INDEX ix_users_previous_user_id ON public.users "
    "USING btree (previous_user_id)",
    "CREATE UNIQUE INDEX pk_users ON public.users USING btree (id)",
    "CREATE UNIQUE INDEX uq_users_customer_number ON public.users "
    "USING btree (customer_number)",
    "CREATE UNIQUE INDEX uq_users_email ON public.users USING btree (email)",
    "CREATE UNIQUE INDEX uq_users_identity_hash ON public.users "
    "USING btree (identity_hash)",
    "CREATE UNIQUE INDEX uq_users_stripe_customer_id ON public.users "
    "USING btree (stripe_customer_id)",
]


async def _add_and_flush(session: AsyncSession, user: User) -> None:
    session.add(user)
    await session.flush()


async def _read_users_rights(database_url: SecretStr) -> dict[str, bool]:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            # A list of rights is true if the role has any one of them.
            rights_by_object: dict[str, bool] = {}
            for role_name in DATA_API_ROLE_NAMES:
                rights_by_object[f"{role_name} on table"] = bool(
                    await connection.scalar(
                        text(
                            "SELECT has_table_privilege(:role_name, "
                            "'public.users', 'SELECT, INSERT, UPDATE, DELETE, "
                            "TRUNCATE, REFERENCES, TRIGGER')"
                        ),
                        {"role_name": role_name},
                    )
                )
                rights_by_object[f"{role_name} on sequence"] = bool(
                    await connection.scalar(
                        text(
                            "SELECT has_sequence_privilege(:role_name, "
                            "'public.users_customer_number_sequence', "
                            "'USAGE, SELECT, UPDATE')"
                        ),
                        {"role_name": role_name},
                    )
                )
            return rights_by_object
    finally:
        await engine.dispose()


async def _read_relation_exists(database_url: SecretStr, relation_name: str) -> bool:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            return bool(
                await connection.scalar(
                    text("SELECT to_regclass(:relation_name) IS NOT NULL"),
                    {"relation_name": relation_name},
                )
            )
    finally:
        await engine.dispose()


def _compare_model_with_database(connection: Connection) -> list[object]:
    migration_context = MigrationContext.configure(connection)
    return list(compare_metadata(migration_context, Base.metadata))


@pytest.fixture
def alembic_configuration_at_head(
    migrated_test_database_url: SecretStr,
) -> Iterator[Config]:
    """Give an Alembic configuration for the TestDB, which is at `head`.

    After the test the TestDB goes back to `head`, the state between two
    tests (ARCHITECTURE §9.2).

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )
    try:
        yield alembic_configuration
    finally:
        command.upgrade(alembic_configuration, "head")


@pytest.fixture
def alembic_configuration_before_users_with_open_default_rights(
    migrated_test_database_url: SecretStr,
) -> Iterator[Config]:
    """Bring the TestDB to the base migration and open the default rights.

    The base migration has closed the default rights. Without opening them
    again, a test of the revoke in `add_users_table` would pass even if that
    revoke did nothing.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )
    command.downgrade(alembic_configuration, BASE_MIGRATION_REVISION_ID)
    asyncio.run(
        execute_statements(migrated_test_database_url, OPEN_DEFAULT_RIGHTS_STATEMENTS)
    )

    # Always close the rights again and go back to `head`.
    try:
        yield alembic_configuration
    finally:
        asyncio.run(
            execute_statements(
                migrated_test_database_url, CLOSED_DEFAULT_RIGHTS_STATEMENTS
            )
        )
        command.upgrade(alembic_configuration, "head")


async def test_insert_user_fills_defaults_when_optional_columns_are_missing(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = build_user()

    # Act
    await _add_and_flush(test_database_session, user)

    # Assert: the INSERT gave the database defaults back to the model.
    assert user.role == UserRole.USER
    assert user.reminder_email_enabled is True
    assert user.reminder_push_enabled is False


async def test_insert_user_sets_reminder_days_7_3_1_when_none_are_given(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("N-03")

    # Arrange
    user = build_user()

    # Act
    await _add_and_flush(test_database_session, user)

    # Assert
    assert user.reminder_days_before_deadline == [7, 3, 1]


# SQLAlchemy warns when an INSERT leaves out the primary key `id`. The warning
# is expected: the `id` case leaves out `id` on purpose. This mark only hides
# the warning; it does not check it.
@pytest.mark.filterwarnings(
    "ignore:Column 'users.id' is marked as a member of the primary key"
    ":sqlalchemy.exc.SAWarning"
)
@pytest.mark.parametrize("missing_column_name", ["id", "account_status"])
async def test_insert_user_fails_when_column_without_default_is_missing(
    test_database_session: AsyncSession,
    missing_column_name: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange: a plain INSERT without the column. The model would refuse a
    # missing `id` before it reaches the database.
    column_values = build_user_column_values()
    del column_values[missing_column_name]
    users_table = Base.metadata.tables["users"]

    # Act and assert: neither column has a default (MEMORY D-174).
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(insert(users_table).values(column_values))


async def test_insert_user_gives_next_customer_number_when_users_are_added(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: the cleanup before each test started the sequence again.
    first_user = build_user()
    second_user = build_user()

    # Act
    await _add_and_flush(test_database_session, first_user)
    await _add_and_flush(test_database_session, second_user)

    # Assert
    assert first_user.customer_number == "C-000001"
    assert second_user.customer_number == "C-000002"


async def test_empty_application_tables_restarts_customer_numbers_when_users_existed(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: one user takes C-000001.
    await _add_and_flush(test_database_session, build_user())
    connection = await test_database_session.connection()

    # Act: the same cleanup that runs before every test.
    await empty_application_tables(connection)
    user = build_user()
    await _add_and_flush(test_database_session, user)

    # Assert: only a sequence owned by the column starts again.
    assert user.customer_number == "C-000001"


async def test_insert_user_gives_c_999999_when_sequence_is_one_below_maximum(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange
    await test_database_session.execute(
        text("SELECT setval('public.users_customer_number_sequence', 999998)")
    )
    user = build_user()

    # Act
    await _add_and_flush(test_database_session, user)

    # Assert
    assert user.customer_number == "C-999999"


async def test_insert_user_fails_when_customer_number_sequence_is_at_maximum(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: the next number would be 1000000.
    await test_database_session.execute(
        text("SELECT setval('public.users_customer_number_sequence', 999999)")
    )
    test_database_session.add(build_user())

    # Act and assert: an error, never a cut-down 6-digit number.
    with pytest.raises(DBAPIError, match="reached maximum value of sequence"):
        await test_database_session.flush()


@pytest.mark.parametrize(
    "customer_number", ["C-12345", "C-1234567", "X-000001", "c-000001", "C-00000a"]
)
async def test_insert_user_fails_when_customer_number_has_wrong_format(
    test_database_session: AsyncSession,
    customer_number: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange
    user = build_user(customer_number=customer_number)

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_users_customer_number_format"):
        await _add_and_flush(test_database_session, user)


@pytest.mark.parametrize("account_status", ["unknown", "Active", ""])
async def test_insert_user_fails_when_account_status_is_not_allowed(
    test_database_session: AsyncSession,
    account_status: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = build_user(account_status=account_status)

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_users_account_status_allowed_values"):
        await _add_and_flush(test_database_session, user)


@pytest.mark.parametrize("role", ["Admin", "superuser", ""])
async def test_insert_user_fails_when_role_is_not_allowed(
    test_database_session: AsyncSession,
    role: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = build_user(role=role)

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_users_role_allowed_values"):
        await _add_and_flush(test_database_session, user)


@pytest.mark.parametrize(
    ("constraint_name", "allowed_values"),
    [
        ("ck_users_account_status_allowed_values", AccountStatus),
        ("ck_users_role_allowed_values", UserRole),
    ],
    ids=["account_status", "role"],
)
async def test_allowed_values_check_matches_constants_when_database_is_migrated(
    test_database_session: AsyncSession,
    constraint_name: str,
    allowed_values: type[StrEnum],
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    check_definition = await test_database_session.scalar(
        text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = 'public.users'::regclass "
            "AND conname = :constraint_name"
        ),
        {"constraint_name": constraint_name},
    )

    # Assert: Postgres writes each allowed value as 'value'::text.
    database_values = set(re.findall(r"'([^']*)'::text", str(check_definition)))
    assert database_values == {allowed_value.value for allowed_value in allowed_values}


@pytest.mark.parametrize(
    "reminder_days",
    [[], [0], [61], [7, None], [1, 61]],
    ids=["empty", "zero", "sixty_one", "null_value", "one_value_too_big"],
)
async def test_insert_user_fails_when_reminder_days_are_invalid(
    test_database_session: AsyncSession,
    reminder_days: list[int | None],
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = build_user(reminder_days_before_deadline=reminder_days)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_users_reminder_days_before_deadline_valid"
    ):
        await _add_and_flush(test_database_session, user)


async def test_insert_user_works_when_reminder_days_are_at_the_limits(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = build_user(reminder_days_before_deadline=[1, 60])

    # Act
    await _add_and_flush(test_database_session, user)

    # Assert
    assert user.reminder_days_before_deadline == [1, 60]


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "email",
        "first_name_encrypted",
        "last_name_encrypted",
        "date_of_birth_encrypted",
    ],
)
async def test_insert_user_fails_when_identity_data_is_missing_and_not_purged(
    test_database_session: AsyncSession,
    missing_column_name: str,
) -> None:
    allure.dynamic.story("H-05")

    # Arrange
    user = build_user(**{missing_column_name: None})

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_users_identity_data_present_when_not_purged"
    ):
        await _add_and_flush(test_database_session, user)


async def test_insert_user_works_when_purged_user_has_no_identity_data(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("H-05")

    # Arrange: only ids are left after a purge (DATA_MODEL §3.1).
    user = build_user(
        account_status=AccountStatus.PURGED.value,
        email=None,
        first_name_encrypted=None,
        last_name_encrypted=None,
        date_of_birth_encrypted=None,
        identity_hash=None,
    )

    # Act
    await _add_and_flush(test_database_session, user)

    # Assert
    user_count = await test_database_session.scalar(
        select(func.count()).select_from(User)
    )
    assert user_count == 1


async def test_insert_user_fails_when_identity_hash_is_missing_and_not_purged(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = build_user(account_status=AccountStatus.ACTIVE.value, identity_hash=None)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_users_identity_hash_present_when_not_purged"
    ):
        await _add_and_flush(test_database_session, user)


async def test_insert_user_fails_when_email_has_capital_letters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = build_user(email=f"Test-User{INVENTED_EMAIL_DOMAIN}")

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
        await _add_and_flush(test_database_session, user)


async def test_insert_user_fails_when_email_is_longer_than_254_characters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange: 255 characters in total.
    local_part = "a" * (255 - len(INVENTED_EMAIL_DOMAIN))
    user = build_user(email=f"{local_part}{INVENTED_EMAIL_DOMAIN}")

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_users_email_length"):
        await _add_and_flush(test_database_session, user)


async def test_insert_user_works_when_email_has_254_characters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    local_part = "a" * (254 - len(INVENTED_EMAIL_DOMAIN))
    user = build_user(email=f"{local_part}{INVENTED_EMAIL_DOMAIN}")

    # Act
    await _add_and_flush(test_database_session, user)

    # Assert
    assert user.email is not None
    assert len(user.email) == 254


async def test_insert_user_fails_when_previous_user_is_the_user_itself(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user_id = uuid4()
    user = build_user(id=user_id, previous_user_id=user_id)

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_users_previous_user_not_self"):
        await _add_and_flush(test_database_session, user)


@pytest.mark.parametrize(
    ("column_name", "shared_value", "story"),
    [
        ("customer_number", "C-000777", "DATA_MODEL §3.1"),
        ("email", f"same-user{INVENTED_EMAIL_DOMAIN}", "DATA_MODEL §3.1"),
        ("identity_hash", "f" * 64, "A-07"),
        ("stripe_customer_id", "cus_invented_customer", "DATA_MODEL §3.1"),
    ],
    ids=["customer_number", "email", "identity_hash", "stripe_customer_id"],
)
async def test_insert_user_fails_when_unique_value_is_already_used(
    test_database_session: AsyncSession,
    column_name: str,
    shared_value: str,
    story: str,
) -> None:
    allure.dynamic.story(story)

    # Arrange
    first_user = build_user(**{column_name: shared_value})
    await _add_and_flush(test_database_session, first_user)
    second_user = build_user(**{column_name: shared_value})

    # Act and assert
    with pytest.raises(IntegrityError, match=f"uq_users_{column_name}"):
        await _add_and_flush(test_database_session, second_user)


async def test_insert_user_fails_when_previous_user_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    user = build_user(previous_user_id=uuid4())

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_users_previous_user_id_users"):
        await _add_and_flush(test_database_session, user)


async def test_delete_user_fails_when_newer_account_points_to_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: a purged account and the new account of the same person.
    purged_user = build_user()
    await _add_and_flush(test_database_session, purged_user)
    await _add_and_flush(
        test_database_session, build_user(previous_user_id=purged_user.id)
    )

    # Act and assert
    with pytest.raises(IntegrityError, match="fk_users_previous_user_id_users"):
        await test_database_session.execute(
            delete(User).where(User.id == purged_user.id)
        )


async def test_previous_user_foreign_key_restricts_delete_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await test_database_session.scalar(
        text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'fk_users_previous_user_id_users'"
        )
    )

    # Assert: RESTRICT, not the default NO ACTION (DATA_MODEL §4).
    assert foreign_key_definition == (
        "FOREIGN KEY (previous_user_id) REFERENCES users(id) ON DELETE RESTRICT"
    )


async def test_users_table_has_expected_indexes_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = 'users'"
        )
    )

    # Assert
    index_definitions = sorted(str(index_definition) for index_definition in result)
    assert index_definitions == sorted(EXPECTED_USERS_INDEX_DEFINITIONS)


async def test_users_table_has_row_level_security_without_policies_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    result = await test_database_session.execute(
        text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.users'::regclass"
        )
    )
    row_level_security_enabled, row_level_security_forced = result.one()
    policy_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM pg_policies "
            "WHERE schemaname = 'public' AND tablename = 'users'"
        )
    )

    # Assert: on, not forced (MEMORY D-174), and no policy (deny-all).
    assert row_level_security_enabled is True
    assert row_level_security_forced is False
    assert policy_count == 0


async def test_select_users_returns_no_rows_when_authenticated_role_has_select_right(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: one row, and a SELECT right that the migration never gives.
    # Now only row level security can hide the row. The session is closed
    # without a commit, so the row, the right and the role are rolled back.
    await _add_and_flush(test_database_session, build_user())
    await test_database_session.execute(
        text("GRANT SELECT ON public.users TO authenticated")
    )
    await test_database_session.execute(text("SET LOCAL ROLE authenticated"))

    # Act
    visible_row_count = await test_database_session.scalar(
        text("SELECT count(*) FROM public.users")
    )

    # Assert
    assert visible_row_count == 0


def test_upgrade_head_revokes_users_rights_when_default_rights_are_open(
    alembic_configuration_before_users_with_open_default_rights: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act: only `add_users_table` runs; the base migration is already applied.
    command.upgrade(alembic_configuration_before_users_with_open_default_rights, "head")

    # Assert: no Data API role has a right on the table or the sequence.
    rights_by_object = asyncio.run(_read_users_rights(migrated_test_database_url))
    assert rights_by_object == dict.fromkeys(rights_by_object, False)
    assert len(rights_by_object) == 2 * len(DATA_API_ROLE_NAMES)


async def test_update_user_sets_updated_at_to_transaction_time_when_row_changes(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: a row with an old time in both columns.
    old_time = datetime(2000, 1, 1, tzinfo=UTC)
    user = build_user(created_at=old_time, updated_at=old_time)
    await _add_and_flush(test_database_session, user)

    # Act: the UPDATE does not set `updated_at`; the trigger must do it.
    user.reminder_push_enabled = True
    await test_database_session.flush()

    # Assert: `now()` is the start time of the transaction.
    transaction_time = await test_database_session.scalar(select(func.now()))
    assert user.updated_at == transaction_time
    assert user.created_at == old_time


async def test_compare_metadata_finds_no_difference_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act: the same comparison that `alembic revision --autogenerate` makes.
    connection = await test_database_session.connection()
    differences = await connection.run_sync(_compare_model_with_database)

    # Assert
    assert differences == []


async def test_check_constraint_names_match_model_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Arrange: Alembic does not compare CHECK constraints, so we compare names.
    model_check_names = sorted(
        str(constraint.name)
        for constraint in Base.metadata.tables["users"].constraints
        if isinstance(constraint, CheckConstraint)
    )

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'public.users'::regclass AND contype = 'c'"
        )
    )

    # Assert
    database_check_names = sorted(str(check_name) for check_name in result)
    assert database_check_names == model_check_names


def test_downgrade_removes_users_table_and_sequence_when_users_migration_ran(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    command.downgrade(alembic_configuration_at_head, BASE_MIGRATION_REVISION_ID)

    # Assert
    assert (
        asyncio.run(_read_relation_exists(migrated_test_database_url, "public.users"))
        is False
    )
    assert (
        asyncio.run(
            _read_relation_exists(
                migrated_test_database_url, CUSTOMER_NUMBER_SEQUENCE_NAME
            )
        )
        is False
    )
