"""Integration tests: `pending_file_deletions` and `users.login_disabled_at`.

A refused row must name its own constraint, so a test can never pass because of
another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls `asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import allure
import pytest
from alembic import command
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.file_deletion.models import PendingFileDeletion
from app.features.users.constants import AccountStatus
from app.integrations.storage.base import StorageBucket
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush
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
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
)

pytestmark = [allure.feature("file_deletion")]

TABLE_STORY = "DATA_MODEL §3.13"
LOGIN_STORY = "DATA_MODEL §3.1"
TABLE_NAME = "pending_file_deletions"

# The migration just before `add_pending_file_deletions`.
PREVIOUS_MIGRATION_REVISION_ID = "b8d2f06a93e1"

INVENTED_TIME = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _build_row(**column_values: object) -> PendingFileDeletion:
    return PendingFileDeletion(
        **{"bucket_name": "letters", "storage_path": "invented/path"} | column_values
    )


async def test_row_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    row = _build_row()
    await add_and_flush(test_database_session, row)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(row.id, UUID)
    assert row.created_at == current_time
    assert row.first_deleted_at is None


async def test_allowed_buckets_match_the_buckets_of_the_app(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session,
        "ck_pending_file_deletions_bucket_name_allowed_values",
    )

    # Assert
    assert database_values == sorted(StorageBucket)


@pytest.mark.parametrize(
    ("changed_values", "check_name"),
    [
        ({"bucket_name": "other"}, "bucket_name_allowed_values"),
        ({"storage_path": ""}, "storage_path_not_empty"),
    ],
    ids=["bucket", "path"],
)
async def test_row_rejects_values_that_break_a_check(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert: the error names exactly this rule.
    with pytest.raises(
        IntegrityError, match=f'"ck_pending_file_deletions_{check_name}"'
    ):
        await add_and_flush(test_database_session, _build_row(**changed_values))


async def test_same_file_is_refused_twice_but_not_in_another_bucket(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    await add_and_flush(test_database_session, _build_row())
    await add_and_flush(test_database_session, _build_row(bucket_name="replies"))

    # Act and assert
    with pytest.raises(
        IntegrityError, match="uq_pending_file_deletions_bucket_name_storage_path"
    ):
        await add_and_flush(test_database_session, _build_row())


async def test_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    assert await read_index_definitions(test_database_session, TABLE_NAME) == [
        "CREATE INDEX ix_pending_file_deletions_created_at "
        "ON public.pending_file_deletions USING btree (created_at)",
        "CREATE UNIQUE INDEX pk_pending_file_deletions "
        "ON public.pending_file_deletions USING btree (id)",
        "CREATE UNIQUE INDEX uq_pending_file_deletions_bucket_name_storage_path "
        "ON public.pending_file_deletions USING btree (bucket_name, storage_path)",
    ]


async def test_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    row_level_security = await read_row_level_security(
        test_database_session, TABLE_NAME
    )

    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    database_check_names = await read_check_names(test_database_session, TABLE_NAME)

    assert len(database_check_names) == 2
    assert database_check_names == read_model_check_names(TABLE_NAME)


async def test_deleted_account_can_have_a_disabled_login(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(LOGIN_STORY)

    # Arrange
    user = build_user(
        account_status=AccountStatus.DELETED,
        deleted_at=INVENTED_TIME,
        login_disabled_at=INVENTED_TIME,
    )

    # Act
    await add_and_flush(test_database_session, user)

    # Assert
    await test_database_session.refresh(user)
    assert user.login_disabled_at == INVENTED_TIME


@pytest.mark.parametrize(
    "account_status", [AccountStatus.REGISTERED, AccountStatus.VERIFIED]
)
async def test_open_account_never_has_a_disabled_login(
    test_database_session: AsyncSession, account_status: AccountStatus
) -> None:
    allure.dynamic.story(LOGIN_STORY)

    # Act and assert: a reactivation must empty the column (T-090).
    with pytest.raises(
        IntegrityError, match='"ck_users_login_disabled_only_when_deleted"'
    ):
        await add_and_flush(
            test_database_session,
            build_user(account_status=account_status, login_disabled_at=INVENTED_TIME),
        )


def test_upgrade_revokes_the_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, f"public.{TABLE_NAME}")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_the_table_and_the_index_of_the_logins(
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story(TABLE_STORY)
    alembic_configuration = build_alembic_configuration_for_test_database(
        migrated_test_database_url
    )
    relation_names = [TABLE_NAME, "ix_users_login_not_disabled"]

    def read_existing_relations() -> list[str]:
        return [
            name
            for name in relation_names
            if asyncio.run(
                read_relation_exists(migrated_test_database_url, f"public.{name}")
            )
        ]

    try:
        # Act
        command.downgrade(alembic_configuration, PREVIOUS_MIGRATION_REVISION_ID)
        relations_after_downgrade = read_existing_relations()
    finally:
        # The other tests need the newest version.
        command.upgrade(alembic_configuration, "head")

    # Assert
    assert relations_after_downgrade == []
    assert read_existing_relations() == relation_names
