"""Integration tests: the table `llm_tool_calls` (T-157) on the TestDB.

Most tests write rows through the model `LlmToolCall` with a real session, so
the model and the migration are checked together. A wrong row breaks exactly one
rule and must name its constraint, so a test can never pass because of another
error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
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
from app.features.transactions.constants import ToolCallerType, ToolCallOperationType
from app.features.transactions.models import LlmToolCall
from app.integrations.llm.tools import ToolErrorCode
from tests.factories.transactions import build_llm_tool_call_column_values
from tests.support.database_cleanup import empty_application_tables
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import (
    add_and_flush,
    add_new_mcp_access_token,
    add_new_transaction,
    count_rows,
)
from tests.support.default_rights import DATA_API_ROLE_NAMES, read_table_rights
from tests.support.migrations import (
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

pytestmark = [allure.feature("transactions")]

# The rules these tests check (RULES §10.3).
TABLE_STORY = "DATA_MODEL §3.4"
RETENTION_STORY = "DATA_MODEL §5"
NO_CONTENT_STORY = "SECURITY §10a.1"

# The migration just before `add_llm_tool_calls_table`.
PREVIOUS_MIGRATION_REVISION_ID = "ff86ca8780a8"

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_LLM_TOOL_CALLS_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_llm_tool_calls_created_at "
    "ON public.llm_tool_calls USING btree (created_at)",
    "CREATE INDEX ix_llm_tool_calls_mcp_access_token_id_created_at "
    "ON public.llm_tool_calls USING btree (mcp_access_token_id, created_at)",
    "CREATE INDEX ix_llm_tool_calls_tool_name_created_at "
    "ON public.llm_tool_calls USING btree (tool_name, created_at)",
    "CREATE INDEX ix_llm_tool_calls_transaction_id "
    "ON public.llm_tool_calls USING btree (transaction_id)",
    "CREATE UNIQUE INDEX pk_llm_tool_calls ON public.llm_tool_calls USING btree (id)",
]


async def _build_valid_column_values(
    session: AsyncSession, caller_type: str = ToolCallerType.APPLICATION
) -> dict[str, object]:
    transaction = await add_new_transaction(session)
    mcp_access_token = await add_new_mcp_access_token(session)
    return build_llm_tool_call_column_values(
        caller_type,
        transaction_id=transaction.id,
        mcp_access_token_id=mcp_access_token.id,
    )


async def _add_llm_tool_call(
    session: AsyncSession,
    caller_type: str = ToolCallerType.APPLICATION,
    **changed_values: object,
) -> LlmToolCall:
    column_values = await _build_valid_column_values(session, caller_type)
    llm_tool_call = LlmToolCall(**(column_values | changed_values))
    await add_and_flush(session, llm_tool_call)
    return llm_tool_call


async def _add_llm_tool_call_with_age(session: AsyncSession, age: str) -> None:
    # The age is counted from `now()` of the database, so it is exact. The
    # inner CAST keeps the age a text for the database driver.
    column_values = await _build_valid_column_values(session)
    created_at = text("now() - CAST(CAST(:age AS text) AS interval)").bindparams(
        age=age
    )
    await session.execute(
        insert(LlmToolCall).values(column_values | {"created_at": created_at})
    )


async def test_llm_tool_call_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act
    llm_tool_call = await _add_llm_tool_call(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(llm_tool_call.id, UUID)
    assert llm_tool_call.created_at == current_time


@pytest.mark.parametrize(
    "missing_column_name",
    ["caller_type", "tool_name", "succeeded", "duration_milliseconds"],
)
async def test_insert_llm_tool_call_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: a plain INSERT without the column.
    column_values = await _build_valid_column_values(test_database_session)
    del column_values[missing_column_name]
    llm_tool_calls_table = Base.metadata.tables["llm_tool_calls"]

    # Act and assert: none of these columns has a default.
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(llm_tool_calls_table).values(column_values)
        )


# --- Rows that are allowed ---


@pytest.mark.parametrize("caller_type", list(ToolCallerType))
async def test_llm_tool_call_accepts_every_caller_in_its_valid_form(
    test_database_session: AsyncSession, caller_type: ToolCallerType
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    column_values = await _build_valid_column_values(test_database_session, caller_type)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, insert(LlmToolCall).values(column_values)
    )

    # Assert
    assert sqlstate is None


@pytest.mark.parametrize(
    "changed_values",
    [
        pytest.param({"operation_type": "authority_recognition"}, id="recognition"),
        pytest.param({"operation_type": "chat_answer"}, id="chat"),
        pytest.param({"round_number": 1}, id="first round"),
        pytest.param({"duration_milliseconds": 0}, id="no duration"),
        pytest.param({"tool_name": "a" * 64}, id="name with 64 characters"),
        pytest.param({"tool_name": "look_up_2_topics"}, id="name with a number"),
        pytest.param(
            {"succeeded": False, "error_code": "invalid_tool_input"},
            id="invalid_tool_input",
        ),
        pytest.param({"succeeded": False, "error_code": "not_found"}, id="not_found"),
        pytest.param(
            {
                "succeeded": False,
                "error_code": "unknown_tool",
                "tool_name": "unknown_tool",
            },
            id="unknown_tool",
        ),
    ],
)
async def test_llm_tool_call_accepts_every_allowed_value(
    test_database_session: AsyncSession, changed_values: dict[str, object]
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    column_values = await _build_valid_column_values(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        insert(LlmToolCall).values(column_values | changed_values),
    )

    # Assert
    assert sqlstate is None


# --- Rows that are refused ---


@pytest.mark.parametrize("caller_type", list(ToolCallerType))
async def test_llm_tool_call_rejects_wrong_transaction_for_caller(
    test_database_session: AsyncSession, caller_type: ToolCallerType
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: turn the rule around. Our own step gets no transaction, and the
    # two MCP callers get one.
    transaction_id = (await add_new_transaction(test_database_session)).id
    wrong_transaction_id = None if caller_type == "application" else transaction_id

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="ck_llm_tool_calls_transaction_id_set_exactly_for_application",
    ):
        await _add_llm_tool_call(
            test_database_session, caller_type, transaction_id=wrong_transaction_id
        )


@pytest.mark.parametrize("caller_type", list(ToolCallerType))
async def test_llm_tool_call_rejects_wrong_access_token_for_caller(
    test_database_session: AsyncSession, caller_type: ToolCallerType
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange: only MCP over HTTP has a token, so turn this around.
    access_token_id = (await add_new_mcp_access_token(test_database_session)).id
    wrong_access_token_id = None if caller_type == "mcp_http" else access_token_id

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="ck_llm_tool_calls_mcp_access_token_id_set_exactly_for_mcp_http",
    ):
        await _add_llm_tool_call(
            test_database_session,
            caller_type,
            mcp_access_token_id=wrong_access_token_id,
        )


@pytest.mark.parametrize("caller_type", list(ToolCallerType))
async def test_llm_tool_call_rejects_wrong_operation_for_caller(
    test_database_session: AsyncSession, caller_type: ToolCallerType
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    wrong_operation_type = None if caller_type == "application" else "chat_answer"

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="ck_llm_tool_calls_operation_type_set_exactly_for_application",
    ):
        await _add_llm_tool_call(
            test_database_session, caller_type, operation_type=wrong_operation_type
        )


@pytest.mark.parametrize("caller_type", list(ToolCallerType))
async def test_llm_tool_call_rejects_wrong_round_number_for_caller(
    test_database_session: AsyncSession, caller_type: ToolCallerType
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Arrange
    wrong_round_number = None if caller_type == "application" else 1

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="ck_llm_tool_calls_round_number_set_exactly_for_application",
    ):
        await _add_llm_tool_call(
            test_database_session, caller_type, round_number=wrong_round_number
        )


@pytest.mark.parametrize(
    ("changed_values", "check_name"),
    [
        pytest.param(
            {"operation_type": "explanation"},
            "operation_type_allowed_values",
            id="operation without tools",
        ),
        pytest.param(
            {"round_number": 0}, "round_number_at_least_one", id="round number 0"
        ),
        pytest.param(
            {"duration_milliseconds": -1},
            "duration_milliseconds_not_negative",
            id="negative duration",
        ),
        pytest.param(
            {"error_code": "not_found"},
            "succeeded_exactly_without_error_code",
            id="success with an error code",
        ),
        pytest.param(
            {"succeeded": False},
            "succeeded_exactly_without_error_code",
            id="failure without an error code",
        ),
    ],
)
async def test_llm_tool_call_rejects_wrong_value(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    check_name: str,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(IntegrityError, match=f"ck_llm_tool_calls_{check_name}"):
        await _add_llm_tool_call(test_database_session, "application", **changed_values)


async def test_insert_llm_tool_call_fails_when_caller_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(TABLE_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_llm_tool_calls_caller_type_allowed_values"
    ):
        await _add_llm_tool_call(test_database_session, "unknown")


# --- No text of a model or a user (SECURITY §10a.1) ---


@pytest.mark.parametrize(
    "tool_name",
    [
        "",
        "LookUpTopic",
        "look-up",
        "look up",
        "look__up",
        "_look",
        "look_",
        "1_look",
        "look_up\n",
        "lösche_alles",
        "Erika Beispiel lives in Invented Street 1.",
    ],
)
async def test_llm_tool_call_rejects_tool_name_that_is_not_snake_case(
    test_database_session: AsyncSession, tool_name: str
) -> None:
    allure.dynamic.story(NO_CONTENT_STORY)

    # Act and assert
    with pytest.raises(IntegrityError, match="ck_llm_tool_calls_tool_name_format"):
        await _add_llm_tool_call(test_database_session, tool_name=tool_name)


async def test_llm_tool_call_rejects_tool_name_with_65_characters(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(NO_CONTENT_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_llm_tool_calls_tool_name_at_most_64_characters"
    ):
        await _add_llm_tool_call(test_database_session, tool_name="a" * 65)


@pytest.mark.parametrize("error_code", ["", "timeout", "Erika Beispiel is missing."])
async def test_llm_tool_call_rejects_error_code_that_is_not_in_the_list(
    test_database_session: AsyncSession, error_code: str
) -> None:
    allure.dynamic.story(NO_CONTENT_STORY)

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_llm_tool_calls_error_code_allowed_values"
    ):
        await _add_llm_tool_call(
            test_database_session, succeeded=False, error_code=error_code
        )


@pytest.mark.parametrize(
    "changed_values",
    [
        pytest.param({"tool_name": "unknown_tool"}, id="name after success"),
        pytest.param(
            {
                "tool_name": "unknown_tool",
                "succeeded": False,
                "error_code": "not_found",
            },
            id="name with another code",
        ),
        pytest.param(
            {"succeeded": False, "error_code": "unknown_tool"},
            id="code with another name",
        ),
    ],
)
async def test_llm_tool_call_rejects_unknown_tool_in_only_one_column(
    test_database_session: AsyncSession, changed_values: dict[str, object]
) -> None:
    allure.dynamic.story(NO_CONTENT_STORY)

    # Act and assert: so an invented name can never stand next to this code.
    with pytest.raises(
        IntegrityError,
        match="ck_llm_tool_calls_tool_name_unknown_exactly_for_unknown_tool",
    ):
        await _add_llm_tool_call(test_database_session, "application", **changed_values)


@pytest.mark.parametrize(
    ("column_name", "expected_values"),
    [
        ("caller_type", list(ToolCallerType)),
        ("operation_type", list(ToolCallOperationType)),
        ("error_code", list(ToolErrorCode)),
    ],
    ids=["caller_type", "operation_type", "error_code"],
)
async def test_allowed_values_of_database_match_the_constants(
    test_database_session: AsyncSession, column_name: str, expected_values: list[str]
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, f"ck_llm_tool_calls_{column_name}_allowed_values"
    )

    # Assert
    assert database_values == sorted(expected_values)


# --- Foreign keys ---


@pytest.mark.parametrize(
    ("caller_type", "column_name", "referred_table_name"),
    [
        (ToolCallerType.APPLICATION, "transaction_id", "transactions"),
        (ToolCallerType.MCP_HTTP, "mcp_access_token_id", "mcp_access_tokens"),
    ],
    ids=["transaction_id", "mcp_access_token_id"],
)
async def test_insert_llm_tool_call_fails_when_parent_row_is_unknown(
    test_database_session: AsyncSession,
    caller_type: ToolCallerType,
    column_name: str,
    referred_table_name: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no row of the other table has.
    with pytest.raises(
        IntegrityError, match=f"fk_llm_tool_calls_{column_name}_{referred_table_name}"
    ):
        await _add_llm_tool_call(
            test_database_session, caller_type, **{column_name: uuid4()}
        )


@pytest.mark.parametrize(
    ("column_name", "referred_table_name"),
    [
        ("transaction_id", "transactions"),
        ("mcp_access_token_id", "mcp_access_tokens"),
    ],
    ids=["transaction_id", "mcp_access_token_id"],
)
async def test_foreign_keys_of_llm_tool_calls_use_restrict(
    test_database_session: AsyncSession, column_name: str, referred_table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act: the parent rows can never be deleted, because their own trigger
    # refuses it first. So the test reads the rule from the catalog.
    foreign_key_definition = await read_constraint_definition(
        test_database_session, f"fk_llm_tool_calls_{column_name}_{referred_table_name}"
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == (
        f"FOREIGN KEY ({column_name}) REFERENCES {referred_table_name}(id) "
        "ON DELETE RESTRICT"
    )


# --- Kept for 1 year, never changed ---


async def test_delete_is_rejected_for_row_younger_than_one_year(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange
    await _add_llm_tool_call_with_age(test_database_session, "11 months")

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.llm_tool_calls")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, LlmToolCall) == 1


@pytest.mark.parametrize("age", ["1 year", "13 months"])
async def test_delete_is_allowed_for_row_of_one_year_or_older(
    test_database_session: AsyncSession, age: str
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange: `now()` is the same in the whole database transaction, so the
    # first row is exactly 1 year old when it is deleted.
    await _add_llm_tool_call_with_age(test_database_session, age)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.llm_tool_calls")
    )

    # Assert: the job `purge_old_tool_calls` (T-347) needs this.
    assert sqlstate is None
    assert await count_rows(test_database_session, LlmToolCall) == 0


async def test_delete_error_names_the_table_and_the_period(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange
    await _add_llm_tool_call(test_database_session)

    # Act and assert
    with pytest.raises(DBAPIError, match="llm_tool_calls rows are kept for 1 year"):
        await test_database_session.execute(text("DELETE FROM public.llm_tool_calls"))


@pytest.mark.parametrize("age", ["0 months", "2 years"])
@pytest.mark.parametrize(
    "changed_column",
    [
        "tool_name = 'other_tool'",
        "duration_milliseconds = 1",
        # An older date would open the way to an early delete.
        "created_at = now() - interval '2 years'",
    ],
    ids=["tool_name", "duration_milliseconds", "created_at"],
)
async def test_update_is_rejected_for_young_and_old_rows(
    test_database_session: AsyncSession, changed_column: str, age: str
) -> None:
    allure.dynamic.story(RETENTION_STORY)

    # Arrange
    await _add_llm_tool_call_with_age(test_database_session, age)

    # Act: the text comes from the list above, never from a user.
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        text(f"UPDATE public.llm_tool_calls SET {changed_column}"),  # noqa: S608
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE


async def test_cleanup_empties_llm_tool_calls(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("ARCHITECTURE §9.2")

    # Arrange
    await _add_llm_tool_call(test_database_session)
    connection = await test_database_session.connection()

    # Act: the cleanup uses TRUNCATE, which fires no DELETE trigger.
    await empty_application_tables(connection)

    # Assert
    assert await count_rows(test_database_session, LlmToolCall) == 0


# --- What the migration built ---


async def test_llm_tool_calls_table_has_both_triggers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "llm_tool_calls"
    )

    # Assert
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_before_retention_period_on_llm_tool_calls "
        "BEFORE DELETE ON public.llm_tool_calls FOR EACH ROW "
        "EXECUTE FUNCTION reject_delete_before_retention_period('1 year')",
        "CREATE TRIGGER reject_update_on_llm_tool_calls "
        "BEFORE UPDATE ON public.llm_tool_calls "
        "FOR EACH ROW EXECUTE FUNCTION reject_update()",
    ]


async def test_llm_tool_calls_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "llm_tool_calls"
    )

    # Assert
    assert index_definitions == EXPECTED_LLM_TOOL_CALLS_INDEX_DEFINITIONS


async def test_llm_tool_calls_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "llm_tool_calls"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_llm_tool_calls_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(
        test_database_session, "llm_tool_calls"
    )

    # Assert
    assert database_check_names == read_model_check_names("llm_tool_calls")


def test_upgrade_revokes_tool_call_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.llm_tool_calls")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_llm_tool_calls_and_upgrade_creates_it_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(migrated_test_database_url, "public.llm_tool_calls")
        )

    # Act and assert: `admin_audit_logs` still uses both trigger functions, so
    # a downgrade that dropped one of them would fail here.
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True
