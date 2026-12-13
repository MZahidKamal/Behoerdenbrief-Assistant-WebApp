"""Integration tests: the table `user_authority_reference_numbers` (T-094).

Most tests write rows through the model `UserAuthorityReferenceNumber` with a
real session, so the model and the migration are checked together. A failed
insert must name its own constraint, so a test can never pass because of
another error.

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
from app.features.authorities.models import Authority
from app.features.users.models import UserAuthorityReferenceNumber
from tests.factories.authorities import build_authority
from tests.factories.user_authority_reference_numbers import (
    build_user_authority_reference_number,
)
from tests.support.database_rows import add_and_flush, add_new_user
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
)

pytestmark = [allure.feature("users")]

# An old, invented time, so a test can set `created_at` itself.
OLD_TIME = datetime(2000, 1, 1, tzinfo=UTC)

# The migration just before `add_user_authority_reference_numbers_table` (T-399).
REACTIVATION_CODES_MIGRATION_REVISION_ID = "4319e282d8ab"

# Constraint names, as the migration writes them.
UNIQUE_PAIR_NAME = "uq_user_authority_reference_numbers_user_id_authority_id"
USER_FOREIGN_KEY_NAME = "fk_user_authority_reference_numbers_user_id_users"
AUTHORITY_FOREIGN_KEY_NAME = (
    "fk_user_authority_reference_numbers_authority_id_authorities"
)
LENGTH_CHECK_NAME = "ck_user_authority_reference_numbers_reference_label_length"
TRIMMED_CHECK_NAME = "ck_user_authority_reference_numbers_reference_label_trimmed"

# Every index of the table, as Postgres writes it in `pg_indexes`.
EXPECTED_REFERENCE_NUMBERS_INDEX_DEFINITIONS = [
    "CREATE UNIQUE INDEX pk_user_authority_reference_numbers "
    "ON public.user_authority_reference_numbers USING btree (id)",
    "CREATE UNIQUE INDEX uq_user_authority_reference_numbers_user_id_authority_id "
    "ON public.user_authority_reference_numbers USING btree (user_id, authority_id)",
    "CREATE INDEX ix_user_authority_reference_numbers_authority_id "
    "ON public.user_authority_reference_numbers USING btree (authority_id)",
]


@pytest.fixture
def alembic_configuration_before_reference_numbers_with_open_default_rights(
    migrated_test_database_url: SecretStr,
) -> Iterator[Config]:
    """Bring the TestDB to the migration before this table and open the rights.

    The base migration has closed the default rights. Without opening them
    again, a test of the revoke in `add_user_authority_reference_numbers_table`
    would pass even if that revoke did nothing.

    Args:
        migrated_test_database_url: The TestDB URL after the migrations.

    Yields:
        The configuration. Pass it to `alembic.command` functions.
    """
    with open_default_rights_at_revision(
        migrated_test_database_url, REACTIVATION_CODES_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        yield alembic_configuration


async def _add_new_authority(session: AsyncSession) -> Authority:
    authority = build_authority()
    await add_and_flush(session, authority)
    return authority


async def _add_reference_number(
    session: AsyncSession, user_id: UUID, authority_id: UUID, **column_values: object
) -> UserAuthorityReferenceNumber:
    reference_number = build_user_authority_reference_number(
        user_id, authority_id, **column_values
    )
    await add_and_flush(session, reference_number)
    return reference_number


async def test_insert_reference_number_fills_defaults_when_columns_are_missing(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)

    # Act
    reference_number = await _add_reference_number(
        test_database_session, user.id, authority.id
    )

    # Assert: `now()` is the start time of the transaction.
    transaction_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(reference_number.id, UUID)
    assert reference_number.created_at == transaction_time
    assert reference_number.updated_at == transaction_time


async def test_insert_reference_number_fails_when_pair_already_exists(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)
    await _add_reference_number(test_database_session, user.id, authority.id)

    # Act and assert: one number per user and authority.
    with pytest.raises(IntegrityError, match=UNIQUE_PAIR_NAME):
        await _add_reference_number(test_database_session, user.id, authority.id)


async def test_insert_reference_number_succeeds_when_user_has_other_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    user = await add_new_user(test_database_session)
    first_authority = await _add_new_authority(test_database_session)
    second_authority = await _add_new_authority(test_database_session)
    await _add_reference_number(test_database_session, user.id, first_authority.id)

    # Act: the unique rule is the pair, not the user alone.
    await _add_reference_number(test_database_session, user.id, second_authority.id)

    # Assert
    reference_number_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM public.user_authority_reference_numbers "
            "WHERE user_id = :user_id"
        ),
        {"user_id": user.id},
    )
    assert reference_number_count == 2


async def test_insert_reference_number_succeeds_when_other_user_has_authority(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Arrange
    first_user = await add_new_user(test_database_session)
    second_user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)
    await _add_reference_number(test_database_session, first_user.id, authority.id)

    # Act: the unique rule is the pair, not the authority alone.
    await _add_reference_number(test_database_session, second_user.id, authority.id)

    # Assert
    reference_number_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM public.user_authority_reference_numbers "
            "WHERE authority_id = :authority_id"
        ),
        {"authority_id": authority.id},
    )
    assert reference_number_count == 2


@pytest.mark.parametrize(
    ("reference_label", "constraint_name"),
    [
        ("", LENGTH_CHECK_NAME),
        ("A" * 51, LENGTH_CHECK_NAME),
        (" Versichertennummer", TRIMMED_CHECK_NAME),
        ("Versichertennummer ", TRIMMED_CHECK_NAME),
    ],
    ids=["empty", "51_characters", "leading_space", "trailing_space"],
)
async def test_insert_reference_number_fails_when_check_is_broken(
    test_database_session: AsyncSession,
    reference_label: str,
    constraint_name: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match=constraint_name):
        await _add_reference_number(
            test_database_session,
            user.id,
            authority.id,
            reference_label=reference_label,
        )


@pytest.mark.parametrize(
    "reference_label", ["A", "A" * 50], ids=["1_character", "50_characters"]
)
async def test_insert_reference_number_succeeds_when_label_has_limit_length(
    test_database_session: AsyncSession,
    reference_label: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.1")

    # Arrange
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)
    reference_number = await _add_reference_number(
        test_database_session,
        user.id,
        authority.id,
        reference_label=reference_label,
    )

    # Act: read the stored value back with plain SQL.
    stored_label = await test_database_session.scalar(
        text(
            "SELECT reference_label FROM public.user_authority_reference_numbers "
            "WHERE id = :reference_number_id"
        ),
        {"reference_number_id": reference_number.id},
    )

    # Assert
    assert stored_label == reference_label


async def test_insert_reference_number_fails_when_user_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: a user id that no users row has.
    authority = await _add_new_authority(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match=USER_FOREIGN_KEY_NAME):
        await _add_reference_number(test_database_session, uuid4(), authority.id)


async def test_insert_reference_number_fails_when_authority_does_not_exist(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: an authority id that no authorities row has.
    user = await add_new_user(test_database_session)

    # Act and assert
    with pytest.raises(IntegrityError, match=AUTHORITY_FOREIGN_KEY_NAME):
        await _add_reference_number(test_database_session, user.id, uuid4())


async def test_delete_user_removes_reference_numbers_when_user_row_is_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)
    await _add_reference_number(test_database_session, user.id, authority.id)

    # Act: plain SQL, so no loaded object of the session is involved.
    await test_database_session.execute(
        text("DELETE FROM public.users WHERE id = :user_id"), {"user_id": user.id}
    )

    # Assert
    remaining_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM public.user_authority_reference_numbers "
            "WHERE user_id = :user_id"
        ),
        {"user_id": user.id},
    )
    assert remaining_count == 0


async def test_delete_authority_fails_when_reference_number_points_to_it(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)
    await _add_reference_number(test_database_session, user.id, authority.id)

    # Act and assert: `RESTRICT` keeps the authority while a number points to it.
    with pytest.raises(IntegrityError, match=AUTHORITY_FOREIGN_KEY_NAME):
        await test_database_session.execute(
            text("DELETE FROM public.authorities WHERE id = :authority_id"),
            {"authority_id": authority.id},
        )


async def test_reference_numbers_foreign_keys_have_delete_actions_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act: "c" means CASCADE and "r" means RESTRICT in `pg_constraint.confdeltype`.
    result = await test_database_session.execute(
        text(
            "SELECT conname, confdeltype::text FROM pg_constraint "
            "WHERE conrelid = 'public.user_authority_reference_numbers'::regclass "
            "AND contype = 'f'"
        )
    )

    # Assert
    delete_action_by_name = {str(name): str(action) for name, action in result}
    assert delete_action_by_name == {
        USER_FOREIGN_KEY_NAME: "c",
        AUTHORITY_FOREIGN_KEY_NAME: "r",
    }


async def test_reference_numbers_table_has_expected_indexes_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
            "AND tablename = 'user_authority_reference_numbers'"
        )
    )

    # Assert: the primary key, the unique pair and the `authority_id` index.
    index_definitions = sorted(str(index_definition) for index_definition in result)
    assert index_definitions == sorted(EXPECTED_REFERENCE_NUMBERS_INDEX_DEFINITIONS)


async def test_reference_numbers_table_has_row_level_security_without_policies(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    result = await test_database_session.execute(
        text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.user_authority_reference_numbers'::regclass"
        )
    )
    row_level_security_enabled, row_level_security_forced = result.one()
    policy_count = await test_database_session.scalar(
        text(
            "SELECT count(*) FROM pg_policies WHERE schemaname = 'public' "
            "AND tablename = 'user_authority_reference_numbers'"
        )
    )

    # Assert: on, not forced, and no policy (deny-all).
    assert row_level_security_enabled is True
    assert row_level_security_forced is False
    assert policy_count == 0


async def test_select_reference_numbers_returns_no_rows_for_authenticated_role(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Arrange: one row, and a SELECT right that the migration never gives.
    # Now only row level security can hide the row. The session is closed
    # without a commit, so the rows, the right and the role are rolled back.
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)
    await _add_reference_number(test_database_session, user.id, authority.id)
    await test_database_session.execute(
        text("GRANT SELECT ON public.user_authority_reference_numbers TO authenticated")
    )
    await test_database_session.execute(text("SET LOCAL ROLE authenticated"))

    # Act
    visible_row_count = await test_database_session.scalar(
        text("SELECT count(*) FROM public.user_authority_reference_numbers")
    )

    # Assert
    assert visible_row_count == 0


def test_upgrade_head_revokes_reference_numbers_rights_when_rights_are_open(
    alembic_configuration_before_reference_numbers_with_open_default_rights: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act: `add_user_authority_reference_numbers_table` and every later migration.
    command.upgrade(
        alembic_configuration_before_reference_numbers_with_open_default_rights,
        "head",
    )

    # Assert: no Data API role has a right on the table.
    rights_by_role = asyncio.run(
        read_table_rights(
            migrated_test_database_url, "public.user_authority_reference_numbers"
        )
    )
    assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


async def test_update_reference_number_sets_updated_at_to_transaction_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: a row with an old time in both columns.
    user = await add_new_user(test_database_session)
    authority = await _add_new_authority(test_database_session)
    reference_number = await _add_reference_number(
        test_database_session,
        user.id,
        authority.id,
        created_at=OLD_TIME,
        updated_at=OLD_TIME,
    )

    # Act: the UPDATE does not set `updated_at`; the trigger must do it.
    reference_number.reference_label = "Mitgliedsnummer"
    await test_database_session.flush()

    # Assert: `now()` is the start time of the transaction.
    transaction_time = await test_database_session.scalar(select(func.now()))
    assert reference_number.updated_at == transaction_time
    assert reference_number.created_at == OLD_TIME


async def test_check_constraint_names_match_reference_number_model_when_migrated(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Arrange: Alembic does not compare CHECK constraints, so we compare names.
    table = Base.metadata.tables["user_authority_reference_numbers"]
    model_check_names = sorted(
        str(constraint.name)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    )

    # Act
    result = await test_database_session.scalars(
        text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'public.user_authority_reference_numbers'::regclass "
            "AND contype = 'c'"
        )
    )

    # Assert
    database_check_names = sorted(str(check_name) for check_name in result)
    assert database_check_names == model_check_names


def test_downgrade_removes_reference_numbers_table_when_migration_ran(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    command.downgrade(
        alembic_configuration_at_head, REACTIVATION_CODES_MIGRATION_REVISION_ID
    )

    # Assert
    assert (
        asyncio.run(
            read_relation_exists(
                migrated_test_database_url, "public.user_authority_reference_numbers"
            )
        )
        is False
    )
