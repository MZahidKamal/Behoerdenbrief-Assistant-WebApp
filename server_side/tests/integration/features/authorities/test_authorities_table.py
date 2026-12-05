"""Integration tests: the table `authorities` (T-074) on the TestDB.

Most tests write rows through the model `Authority` with a real session, so
the model and the migration are checked together. A failed insert must name
its own constraint, so a test can never pass because of another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import CheckConstraint, func, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base, create_database_engine
from app.features.authorities.models import Authority
from tests.factories.authorities import (
    build_authority,
    build_authority_column_values,
)
from tests.support.default_rights import (
    CLOSED_DEFAULT_RIGHTS_STATEMENTS,
    DATA_API_ROLE_NAMES,
    OPEN_DEFAULT_RIGHTS_STATEMENTS,
    execute_statements,
)
from tests.support.migrations import build_alembic_configuration_for_test_database

pytestmark = [allure.feature("authorities")]

# The migration just before `add_authorities_table` (T-073).
USERS_MIGRATION_REVISION_ID = "702f98213465"

# Every index of `authorities`, as Postgres writes it in `pg_indexes`.
EXPECTED_AUTHORITIES_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_authorities ON public.authorities USING btree (id)",
    "CREATE UNIQUE INDEX uq_authorities_display_name_case_insensitive "
    "ON public.authorities USING btree (lower(display_name))",
]


async def _add_and_flush(session: AsyncSession, authority: Authority) -> None:
    session.add(authority)
    await session.flush()


async def _read_authorities_rights(database_url: SecretStr) -> dict[str, bool]:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            # A list of rights is true if the role has any one of them. The
            # check also counts rights that the role gets through PUBLIC.
            rights_by_object: dict[str, bool] = {}
            for role_name in DATA_API_ROLE_NAMES:
                rights_by_object[f"{role_name} on table"] = bool(
                    await connection.scalar(
                        text(
                            "SELECT has_table_privilege(:role_name, "
                            "'public.authorities', 'SELECT, INSERT, UPDATE, "
                            "DELETE, TRUNCATE, REFERENCES, TRIGGER')"
                        ),
                        {"role_name": role_name},
                    )
                )
                rights_by_object[f"{role_name} on helper function"] = bool(
                    await connection.scalar(
                        text(
                            "SELECT has_function_privilege(:role_name, "
                            "'public.text_array_values_are_trimmed_with_length_"
                            "between(text[], integer, integer)', 'EXECUTE')"
                        ),
                        {"role_name": role_name},
                    )
                )
            return rights_by_object
    finally:
        await engine.dispose()


async def _read_authorities_objects_exist(database_url: SecretStr) -> dict[str, bool]:
    engine = create_database_engine(database_url)
    try:
        async with engine.connect() as connection:
            table_exists = await connection.scalar(
                text("SELECT to_regclass('public.authorities') IS NOT NULL")
            )
            helper_function_exists = await connection.scalar(
                text(
                    "SELECT to_regprocedure('public.text_array_values_are_"
                    "trimmed_with_length_between(text[], integer, integer)') "
                    "IS NOT NULL"
                )
            )
            return {
                "table": bool(table_exists),
                "helper function": bool(helper_function_exists),
            }
    finally:
        await engine.dispose()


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
def alembic_configuration_before_authorities_with_open_default_rights(
    migrated_test_database_url: SecretStr,
) -> Iterator[Config]:
    """Bring the TestDB to the users migration and open the default rights.

    The base migration has closed the default rights. Without opening them
    again, a test of the revoke in `add_authorities_table` would pass even if
    that revoke did nothing.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )
    command.downgrade(alembic_configuration, USERS_MIGRATION_REVISION_ID)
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


async def test_insert_authority_fills_defaults_when_optional_columns_are_missing(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.2")

    # Arrange
    authority = build_authority()

    # Act
    await _add_and_flush(test_database_session, authority)

    # Assert: the INSERT gave the database defaults back to the model.
    assert isinstance(authority.id, UUID)
    assert authority.alternative_names == []
    assert authority.description is None


async def test_authorities_id_default_is_gen_random_uuid_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Act
    column_default = await test_database_session.scalar(
        text(
            "SELECT column_default FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'authorities' "
            "AND column_name = 'id'"
        )
    )

    # Assert
    assert column_default == "gen_random_uuid()"


@pytest.mark.parametrize("missing_column_name", ["display_name", "is_active"])
async def test_insert_authority_fails_when_column_without_default_is_missing(
    test_database_session: AsyncSession,
    missing_column_name: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.2")

    # Arrange: a plain INSERT without the column.
    column_values = build_authority_column_values()
    del column_values[missing_column_name]
    authorities_table = Base.metadata.tables["authorities"]

    # Act and assert: neither column has a default (MEMORY D-175).
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(authorities_table).values(column_values)
        )


@pytest.mark.parametrize(
    "second_display_name",
    ["Jobcenter", "jobcenter", "JOBCENTER"],
    ids=["same_case", "lowercase", "uppercase"],
)
async def test_insert_authority_fails_when_display_name_is_used_in_any_case(
    test_database_session: AsyncSession,
    second_display_name: str,
) -> None:
    allure.dynamic.story("API_DESIGN §5.2")

    # Arrange
    first_authority = build_authority(display_name="Jobcenter")
    await _add_and_flush(test_database_session, first_authority)
    second_authority = build_authority(display_name=second_display_name)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="uq_authorities_display_name_case_insensitive"
    ):
        await _add_and_flush(test_database_session, second_authority)


@pytest.mark.parametrize(
    ("column_name", "invalid_value", "constraint_name"),
    [
        ("display_name", "", "ck_authorities_display_name_length"),
        ("display_name", "a" * 101, "ck_authorities_display_name_length"),
        ("display_name", " Jobcenter", "ck_authorities_display_name_trimmed"),
        ("display_name", "Jobcenter ", "ck_authorities_display_name_trimmed"),
        ("display_name", "   ", "ck_authorities_display_name_trimmed"),
        ("description", "", "ck_authorities_description_length"),
        ("description", "a" * 1001, "ck_authorities_description_length"),
        ("description", " Short text", "ck_authorities_description_trimmed"),
        ("description", "Short text ", "ck_authorities_description_trimmed"),
    ],
    ids=[
        "display_name_empty",
        "display_name_101_characters",
        "display_name_leading_space",
        "display_name_trailing_space",
        "display_name_only_spaces",
        "description_empty",
        "description_1001_characters",
        "description_leading_space",
        "description_trailing_space",
    ],
)
async def test_insert_authority_fails_when_text_breaks_its_check(
    test_database_session: AsyncSession,
    column_name: str,
    invalid_value: str,
    constraint_name: str,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    authority = build_authority(**{column_name: invalid_value})

    # Act and assert
    with pytest.raises(IntegrityError, match=constraint_name):
        await _add_and_flush(test_database_session, authority)


@pytest.mark.parametrize(
    ("column_name", "valid_value"),
    [
        ("display_name", "a"),
        ("display_name", "a" * 100),
        ("description", "a"),
        ("description", "a" * 1000),
    ],
    ids=[
        "display_name_1_character",
        "display_name_100_characters",
        "description_1_character",
        "description_1000_characters",
    ],
)
async def test_insert_authority_works_when_text_is_at_its_limit(
    test_database_session: AsyncSession,
    column_name: str,
    valid_value: str,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    authority = build_authority(**{column_name: valid_value})

    # Act
    await _add_and_flush(test_database_session, authority)

    # Assert
    assert getattr(authority, column_name) == valid_value


async def test_insert_authority_fails_when_there_are_21_alternative_names(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    authority = build_authority(
        alternative_names=[f"Name {number}" for number in range(21)]
    )

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_authorities_alternative_names_count"):
        await _add_and_flush(test_database_session, authority)


async def test_insert_authority_works_when_there_are_20_alternative_names(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    alternative_names = [f"Name {number}" for number in range(20)]
    authority = build_authority(alternative_names=alternative_names)

    # Act
    await _add_and_flush(test_database_session, authority)

    # Assert
    assert authority.alternative_names == alternative_names


@pytest.mark.parametrize(
    "alternative_names",
    [[""], ["a" * 101], [" TK"], ["TK "], ["TK", None]],
    ids=["empty", "101_characters", "leading_space", "trailing_space", "null_value"],
)
async def test_insert_authority_fails_when_an_alternative_name_is_invalid(
    test_database_session: AsyncSession,
    alternative_names: list[str | None],
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    authority = build_authority(alternative_names=alternative_names)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_authorities_alternative_names_values_valid"
    ):
        await _add_and_flush(test_database_session, authority)


async def test_insert_authority_works_when_alternative_names_are_at_the_limits(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    authority = build_authority(alternative_names=["a", "a" * 100])

    # Act
    await _add_and_flush(test_database_session, authority)

    # Assert
    assert authority.alternative_names == ["a", "a" * 100]


@pytest.mark.parametrize(
    ("text_values", "expected_result"),
    [
        ([], True),
        (["a"], True),
        (["a" * 100], True),
        ([""], False),
        (["a" * 101], False),
        (["a", None], False),
        ([" a"], False),
        (["a "], False),
    ],
    ids=[
        "empty_array",
        "at_minimum",
        "at_maximum",
        "below_minimum",
        "above_maximum",
        "null_value",
        "leading_space",
        "trailing_space",
    ],
)
async def test_helper_function_gives_expected_result_when_values_are_checked(
    test_database_session: AsyncSession,
    text_values: list[str | None],
    expected_result: bool,
) -> None:
    allure.dynamic.story("MEMORY D-175")

    # Act: the same limits as the check on `alternative_names`.
    result = await test_database_session.scalar(
        text(
            "SELECT public.text_array_values_are_trimmed_with_length_between("
            "CAST(:text_values AS text[]), 1, 100)"
        ),
        {"text_values": text_values},
    )

    # Assert
    assert result is expected_result


async def test_helper_function_is_immutable_with_empty_search_path_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("MEMORY D-175")

    # Act
    result = await test_database_session.execute(
        text(
            "SELECT provolatile::text, coalesce(proconfig, '{}') FROM pg_proc "
            "WHERE oid = to_regprocedure('public.text_array_values_are_"
            "trimmed_with_length_between(text[], integer, integer)')"
        )
    )
    volatility, function_settings = result.one()

    # Assert: `i` means IMMUTABLE.
    assert volatility == "i"
    assert list(function_settings) == ['search_path=""']


async def test_authorities_table_has_expected_indexes_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = 'authorities'"
        )
    )

    # Assert
    index_definitions = sorted(str(index_definition) for index_definition in result)
    assert index_definitions == sorted(EXPECTED_AUTHORITIES_INDEX_DEFINITIONS)


async def test_authorities_table_has_row_level_security_without_policies_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    result = await test_database_session.execute(
        text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.authorities'::regclass"
        )
    )
    row_level_security_enabled, row_level_security_forced = result.one()
    policy_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM pg_policies "
            "WHERE schemaname = 'public' AND tablename = 'authorities'"
        )
    )

    # Assert: on, not forced, and no policy (deny-all).
    assert row_level_security_enabled is True
    assert row_level_security_forced is False
    assert policy_count == 0


async def test_select_authorities_returns_no_rows_when_authenticated_has_select_right(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: one row, and a SELECT right that the migration never gives.
    # Now only row level security can hide the row. The session is closed
    # without a commit, so the row, the right and the role are rolled back.
    await _add_and_flush(test_database_session, build_authority())
    await test_database_session.execute(
        text("GRANT SELECT ON public.authorities TO authenticated")
    )
    await test_database_session.execute(text("SET LOCAL ROLE authenticated"))

    # Act
    visible_row_count = await test_database_session.scalar(
        text("SELECT count(*) FROM public.authorities")
    )

    # Assert
    assert visible_row_count == 0


def test_upgrade_head_revokes_authorities_rights_when_default_rights_are_open(
    alembic_configuration_before_authorities_with_open_default_rights: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act: `add_authorities_table` and every later migration run.
    command.upgrade(
        alembic_configuration_before_authorities_with_open_default_rights, "head"
    )

    # Assert: no Data API role has a right on the table or the function.
    rights_by_object = asyncio.run(_read_authorities_rights(migrated_test_database_url))
    assert rights_by_object == dict.fromkeys(rights_by_object, False)
    assert len(rights_by_object) == 2 * len(DATA_API_ROLE_NAMES)


async def test_update_authority_sets_updated_at_to_transaction_time_when_row_changes(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: a row with an old time in both columns.
    old_time = datetime(2000, 1, 1, tzinfo=UTC)
    authority = build_authority(created_at=old_time, updated_at=old_time)
    await _add_and_flush(test_database_session, authority)

    # Act: the UPDATE does not set `updated_at`; the trigger must do it.
    authority.is_active = False
    await test_database_session.flush()

    # Assert: `now()` is the start time of the transaction.
    transaction_time = await test_database_session.scalar(select(func.now()))
    assert authority.updated_at == transaction_time
    assert authority.created_at == old_time


async def test_check_constraint_names_match_model_when_database_is_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Arrange: Alembic does not compare CHECK constraints, so we compare names.
    model_check_names = sorted(
        str(constraint.name)
        for constraint in Base.metadata.tables["authorities"].constraints
        if isinstance(constraint, CheckConstraint)
    )

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'public.authorities'::regclass AND contype = 'c'"
        )
    )

    # Assert
    database_check_names = sorted(str(check_name) for check_name in result)
    assert database_check_names == model_check_names


def test_downgrade_removes_authorities_table_and_function_when_migration_ran(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    command.downgrade(alembic_configuration_at_head, USERS_MIGRATION_REVISION_ID)

    # Assert
    objects_exist = asyncio.run(
        _read_authorities_objects_exist(migrated_test_database_url)
    )
    assert objects_exist == {"table": False, "helper function": False}
