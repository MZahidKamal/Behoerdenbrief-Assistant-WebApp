"""Integration tests: the table `mcp_access_tokens` (T-144) on the TestDB.

Most tests write rows through the model `McpAccessToken` with a real session,
so the model and the migration are checked together. A refused statement must
name its own constraint or give its own error code, so a test can never pass
because of another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.mcp_access.models import McpAccessToken
from tests.factories.mcp_access_tokens import (
    build_mcp_access_token,
    build_mcp_access_token_column_values,
)
from tests.support.database_cleanup import empty_application_tables
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import add_and_flush, add_new_user
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_relation_exists,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_model_check_names,
    read_row_level_security,
    read_trigger_definitions,
)

pytestmark = [allure.feature("mcp_access")]

# The migration just before `add_mcp_access_tokens_table`.
PREVIOUS_MIGRATION_REVISION_ID = "146b17adb3ec"

# The name, as the migration writes it.
ADMIN_USER_FOREIGN_KEY_NAME = "fk_mcp_access_tokens_created_by_admin_user_id_users"

# Error codes of Postgres.
TRIGGER_ERROR_SQLSTATE = "P0001"
FOREIGN_KEY_VIOLATION_SQLSTATE = "23503"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_MCP_ACCESS_TOKENS_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_mcp_access_tokens_created_by_admin_user_id "
    "ON public.mcp_access_tokens USING btree (created_by_admin_user_id)",
    "CREATE UNIQUE INDEX pk_mcp_access_tokens "
    "ON public.mcp_access_tokens USING btree (id)",
    "CREATE UNIQUE INDEX uq_mcp_access_tokens_token_hash "
    "ON public.mcp_access_tokens USING btree (token_hash)",
]


async def _add_mcp_access_token(
    session: AsyncSession, **column_values: object
) -> McpAccessToken:
    admin_user = await add_new_user(session)
    mcp_access_token = build_mcp_access_token(admin_user.id, **column_values)
    await add_and_flush(session, mcp_access_token)
    return mcp_access_token


async def _count_mcp_access_tokens(session: AsyncSession) -> int:
    count_result = await session.execute(
        select(func.count()).select_from(McpAccessToken)
    )
    return count_result.scalar_one()


async def test_mcp_access_token_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.11")

    # Act
    mcp_access_token = await _add_mcp_access_token(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(mcp_access_token.id, UUID)
    assert mcp_access_token.created_at == current_time
    assert mcp_access_token.updated_at == current_time
    assert mcp_access_token.expires_at is None
    assert mcp_access_token.revoked_at is None
    assert mcp_access_token.last_used_at is None


@pytest.mark.parametrize(
    "missing_column_name",
    ["partner_name", "token_hash", "token_prefix", "created_by_admin_user_id"],
)
async def test_insert_mcp_access_token_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §3.11")

    # Arrange: a plain INSERT without the column.
    admin_user = await add_new_user(test_database_session)
    column_values = build_mcp_access_token_column_values(admin_user.id)
    del column_values[missing_column_name]
    mcp_access_tokens_table = Base.metadata.tables["mcp_access_tokens"]

    # Act and assert
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(mcp_access_tokens_table).values(column_values)
        )


@pytest.mark.parametrize(
    "token_hash",
    ["a" * 63, "a" * 65, "A" * 64, "g" * 64, "a" * 63 + "\n"],
    ids=["too_short", "too_long", "capital_letters", "not_hexadecimal", "line_break"],
)
async def test_token_hash_rejects_text_that_is_no_sha_256_hash(
    test_database_session: AsyncSession, token_hash: str
) -> None:
    allure.dynamic.story("SECURITY §10a.2")

    # Act and assert: so a full token can never be stored by mistake.
    with pytest.raises(IntegrityError, match="ck_mcp_access_tokens_token_hash_format"):
        await _add_mcp_access_token(test_database_session, token_hash=token_hash)


async def test_insert_mcp_access_token_fails_when_token_hash_is_used(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.11")

    # Arrange
    await _add_mcp_access_token(test_database_session, token_hash="a" * 64)

    # Act and assert
    with pytest.raises(IntegrityError, match="uq_mcp_access_tokens_token_hash"):
        await _add_mcp_access_token(test_database_session, token_hash="a" * 64)


@pytest.mark.parametrize("token_prefix", ["Xk3f9Qa", "Xk3f9QaB7"])
async def test_token_prefix_rejects_text_without_exactly_8_characters(
    test_database_session: AsyncSession, token_prefix: str
) -> None:
    allure.dynamic.story("DATA_MODEL §3.11")

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_mcp_access_tokens_token_prefix_length"
    ):
        await _add_mcp_access_token(test_database_session, token_prefix=token_prefix)


@pytest.mark.parametrize("partner_name", ["P", "P" * 100], ids=["1", "100"])
async def test_partner_name_accepts_1_and_100_characters(
    test_database_session: AsyncSession, partner_name: str
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    statement = insert(McpAccessToken).values(
        build_mcp_access_token_column_values(admin_user.id, partner_name=partner_name)
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate is None


@pytest.mark.parametrize(
    ("partner_name", "check_name"),
    [
        ("", "partner_name_length"),
        ("P" * 101, "partner_name_length"),
        (" Partner", "partner_name_trimmed"),
        ("Partner ", "partner_name_trimmed"),
    ],
    ids=["empty", "101_characters", "space_at_start", "space_at_end"],
)
async def test_partner_name_rejects_wrong_length_and_outer_spaces(
    test_database_session: AsyncSession, partner_name: str, check_name: str
) -> None:
    allure.dynamic.story("API_DESIGN §1.12")

    # Act and assert
    with pytest.raises(IntegrityError, match=f"ck_mcp_access_tokens_{check_name}"):
        await _add_mcp_access_token(test_database_session, partner_name=partner_name)


async def test_insert_mcp_access_token_fails_when_admin_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: a user id that no `users` row has.
    with pytest.raises(IntegrityError, match=ADMIN_USER_FOREIGN_KEY_NAME):
        await add_and_flush(test_database_session, build_mcp_access_token(uuid4()))


async def test_delete_admin_user_is_refused_when_mcp_access_token_exists(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange: the only user created the access token.
    await _add_mcp_access_token(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.users")
    )

    # Assert
    assert sqlstate == FOREIGN_KEY_VIOLATION_SQLSTATE


async def test_admin_user_foreign_key_of_mcp_access_tokens_uses_restrict(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act
    foreign_key_definition = await read_constraint_definition(
        test_database_session, ADMIN_USER_FOREIGN_KEY_NAME
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == (
        "FOREIGN KEY (created_by_admin_user_id) REFERENCES users(id) ON DELETE RESTRICT"
    )


async def test_revoke_mcp_access_token_sets_updated_at_to_current_time(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §1")

    # Arrange: a row with an old time in both columns.
    old_time = datetime(2000, 1, 1, tzinfo=UTC)
    mcp_access_token = await _add_mcp_access_token(
        test_database_session, created_at=old_time, updated_at=old_time
    )

    # Act: the UPDATE does not set `updated_at`; the trigger must do it.
    mcp_access_token.revoked_at = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    await test_database_session.flush()

    # Assert
    current_time = await test_database_session.scalar(select(func.now()))
    assert mcp_access_token.updated_at == current_time
    assert mcp_access_token.created_at == old_time


async def test_delete_mcp_access_token_is_refused_when_one_row_is_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    mcp_access_token = await _add_mcp_access_token(test_database_session)
    statement = text(
        "DELETE FROM public.mcp_access_tokens WHERE id = :row_id"
    ).bindparams(row_id=mcp_access_token.id)

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _count_mcp_access_tokens(test_database_session) == 1


async def test_delete_mcp_access_token_is_refused_when_many_rows_are_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    for _ in range(3):
        await _add_mcp_access_token(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.mcp_access_tokens")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await _count_mcp_access_tokens(test_database_session) == 3


async def test_delete_mcp_access_token_error_names_the_table(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await _add_mcp_access_token(test_database_session)

    # Act and assert
    with pytest.raises(DBAPIError, match="mcp_access_tokens rows are never deleted"):
        await test_database_session.execute(
            text("DELETE FROM public.mcp_access_tokens")
        )


async def test_cleanup_empties_mcp_access_tokens(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("ARCHITECTURE §9.2")

    # Arrange
    await _add_mcp_access_token(test_database_session)
    connection = await test_database_session.connection()

    # Act: the cleanup uses TRUNCATE, which fires no DELETE trigger.
    await empty_application_tables(connection)

    # Assert
    assert await _count_mcp_access_tokens(test_database_session) == 0


async def test_mcp_access_tokens_table_has_the_triggers_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "mcp_access_tokens"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_on_mcp_access_tokens "
        "BEFORE DELETE ON public.mcp_access_tokens "
        "FOR EACH ROW EXECUTE FUNCTION reject_delete()",
        "CREATE TRIGGER set_updated_at_on_mcp_access_tokens "
        "BEFORE UPDATE ON public.mcp_access_tokens "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    ]


async def test_mcp_access_tokens_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "mcp_access_tokens"
    )

    # Assert
    assert index_definitions == EXPECTED_MCP_ACCESS_TOKENS_INDEX_DEFINITIONS


async def test_mcp_access_tokens_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "mcp_access_tokens"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_mcp_access_tokens_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(
        test_database_session, "mcp_access_tokens"
    )

    # Assert
    assert database_check_names == read_model_check_names("mcp_access_tokens")


def test_upgrade_revokes_mcp_access_tokens_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.mcp_access_tokens")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_mcp_access_tokens_and_upgrade_creates_it_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(migrated_test_database_url, "public.mcp_access_tokens")
        )

    # Act and assert
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True
