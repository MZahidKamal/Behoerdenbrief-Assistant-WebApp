"""Integration tests: the table `token_usages` (T-145) on the TestDB.

Most tests write rows through the model `TokenUsage` with a real session, so
the model and the migration are checked together. A refused statement must name
its own constraint or give its own error code, so a test can never pass because
of another error.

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
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.knowledge.models import KnowledgeSource
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.models import TokenUsage
from tests.factories.transactions import (
    EMBEDDING_OPERATIONS,
    OPERATIONS_WITHOUT_TRANSACTION,
    build_token_usage,
    build_token_usage_column_values,
)
from tests.support.database_cleanup import empty_application_tables
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import (
    add_and_flush,
    add_new_knowledge_source,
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

# The migration just before `add_token_usages_table`.
PREVIOUS_MIGRATION_REVISION_ID = "297bace54d14"

# The error code of Postgres for RAISE EXCEPTION.
TRIGGER_ERROR_SQLSTATE = "P0001"

# Every index of the table, as Postgres writes it (DATA_MODEL §7).
EXPECTED_TOKEN_USAGES_INDEX_DEFINITIONS = [
    "CREATE INDEX ix_token_usages_knowledge_source_id "
    "ON public.token_usages USING btree (knowledge_source_id)",
    "CREATE INDEX ix_token_usages_mcp_access_token_id "
    "ON public.token_usages USING btree (mcp_access_token_id)",
    "CREATE INDEX ix_token_usages_operation_type_created_at "
    "ON public.token_usages USING btree (operation_type, created_at)",
    "CREATE INDEX ix_token_usages_transaction_id "
    "ON public.token_usages USING btree (transaction_id)",
    "CREATE UNIQUE INDEX pk_token_usages ON public.token_usages USING btree (id)",
]


async def _add_token_usage(
    session: AsyncSession,
    operation_type: str = TokenUsageOperationType.EXPLANATION,
    **column_values: object,
) -> TokenUsage:
    transaction = await add_new_transaction(session)
    token_usage = build_token_usage(transaction.id, operation_type, **column_values)
    await add_and_flush(session, token_usage)
    return token_usage


async def test_token_usage_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Act
    token_usage = await _add_token_usage(test_database_session)

    # Assert: `now()` is the start time of the database transaction.
    current_time = await test_database_session.scalar(select(func.now()))
    assert isinstance(token_usage.id, UUID)
    assert token_usage.created_at == current_time
    assert token_usage.knowledge_source_id is None
    assert token_usage.mcp_access_token_id is None
    assert token_usage.tool_round_number is None


@pytest.mark.parametrize(
    "missing_column_name",
    [
        "operation_type",
        "provider_name",
        "model_name",
        "used_fallback",
        "input_tokens",
        "output_tokens",
        "token_counts_complete",
    ],
)
async def test_insert_token_usage_fails_when_required_value_is_missing(
    test_database_session: AsyncSession, missing_column_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange: a plain INSERT without the column.
    transaction_id = (await add_new_transaction(test_database_session)).id
    column_values = build_token_usage_column_values(transaction_id)
    del column_values[missing_column_name]
    token_usages_table = Base.metadata.tables["token_usages"]

    # Act and assert: none of these columns has a default (MEMORY D-216).
    with pytest.raises(
        IntegrityError, match=f'null value in column "{missing_column_name}"'
    ):
        await test_database_session.execute(
            insert(token_usages_table).values(column_values)
        )


@pytest.mark.parametrize("operation_type", list(TokenUsageOperationType))
async def test_token_usage_accepts_every_operation_in_its_valid_form(
    test_database_session: AsyncSession, operation_type: TokenUsageOperationType
) -> None:
    allure.dynamic.story("RAG §7.1")

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id
    statement = insert(TokenUsage).values(
        build_token_usage_column_values(transaction_id, operation_type)
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate is None


async def test_operation_types_of_database_match_the_constants(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_values = await read_allowed_values_of_check(
        test_database_session, "ck_token_usages_operation_type_allowed_values"
    )

    # Assert
    assert database_values == sorted(TokenUsageOperationType)


async def test_insert_token_usage_fails_when_operation_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_token_usages_operation_type_allowed_values"
    ):
        await _add_token_usage(test_database_session, "unknown")


@pytest.mark.parametrize("operation_type", list(TokenUsageOperationType))
async def test_token_usage_rejects_wrong_transaction_for_operation(
    test_database_session: AsyncSession, operation_type: TokenUsageOperationType
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange: turn the rule around. An operation of a letter gets no
    # transaction, and the two other operations get one.
    transaction_id = (await add_new_transaction(test_database_session)).id
    wrong_transaction_id = (
        transaction_id if operation_type in OPERATIONS_WITHOUT_TRANSACTION else None
    )
    column_values = build_token_usage_column_values(transaction_id, operation_type) | {
        "transaction_id": wrong_transaction_id
    }

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_token_usages_transaction_id_matches_operation_type"
    ):
        await add_and_flush(test_database_session, TokenUsage(**column_values))


@pytest.mark.parametrize("operation_type", list(TokenUsageOperationType))
async def test_token_usage_rejects_wrong_prompt_version_for_operation(
    test_database_session: AsyncSession, operation_type: TokenUsageOperationType
) -> None:
    allure.dynamic.story("RAG §7.1")

    # Arrange: an embedding has no prompt; every other call has one.
    wrong_prompt_version = (
        "invented_v1" if operation_type in EMBEDDING_OPERATIONS else None
    )

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="ck_token_usages_prompt_version_missing_only_for_embeddings",
    ):
        await _add_token_usage(
            test_database_session, operation_type, prompt_version=wrong_prompt_version
        )


async def test_knowledge_source_id_is_accepted_for_knowledge_ingestion(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange
    knowledge_source_id = (await add_new_knowledge_source(test_database_session)).id

    # Act
    token_usage = await _add_token_usage(
        test_database_session,
        TokenUsageOperationType.KNOWLEDGE_INGESTION,
        knowledge_source_id=knowledge_source_id,
    )

    # Assert
    assert token_usage.knowledge_source_id == knowledge_source_id


@pytest.mark.parametrize(
    "operation_type",
    [
        operation_type
        for operation_type in TokenUsageOperationType
        if operation_type != "knowledge_ingestion"
    ],
)
async def test_knowledge_source_id_is_rejected_for_every_other_operation(
    test_database_session: AsyncSession, operation_type: TokenUsageOperationType
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_token_usages_knowledge_source_id_only_for_ingestion"
    ):
        await _add_token_usage(
            test_database_session, operation_type, knowledge_source_id=uuid4()
        )


async def test_token_usage_stays_without_source_when_source_is_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Arrange
    knowledge_source = await add_new_knowledge_source(test_database_session)
    token_usage = await _add_token_usage(
        test_database_session,
        TokenUsageOperationType.KNOWLEDGE_INGESTION,
        knowledge_source_id=knowledge_source.id,
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        delete(KnowledgeSource).where(KnowledgeSource.id == knowledge_source.id),
    )

    # Assert: the cost stays, only the link to the source is gone.
    stored_rows = await test_database_session.execute(
        select(
            TokenUsage.id,
            TokenUsage.knowledge_source_id,
            TokenUsage.input_tokens,
        )
    )
    assert sqlstate is None
    assert [tuple(row) for row in stored_rows] == [
        (token_usage.id, None, token_usage.input_tokens)
    ]


async def test_insert_token_usage_fails_when_knowledge_source_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `knowledge_sources` row has.
    with pytest.raises(
        IntegrityError, match="fk_token_usages_knowledge_source_id_knowledge_sources"
    ):
        await _add_token_usage(
            test_database_session,
            TokenUsageOperationType.KNOWLEDGE_INGESTION,
            knowledge_source_id=uuid4(),
        )


async def test_mcp_access_token_id_is_accepted_for_mcp_query(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange
    mcp_access_token_id = (await add_new_mcp_access_token(test_database_session)).id

    # Act
    token_usage = await _add_token_usage(
        test_database_session,
        TokenUsageOperationType.MCP_QUERY,
        mcp_access_token_id=mcp_access_token_id,
    )

    # Assert
    assert token_usage.mcp_access_token_id == mcp_access_token_id


@pytest.mark.parametrize(
    "operation_type",
    [
        operation_type
        for operation_type in TokenUsageOperationType
        if operation_type != "mcp_query"
    ],
)
async def test_mcp_access_token_id_is_rejected_for_every_other_operation(
    test_database_session: AsyncSession, operation_type: TokenUsageOperationType
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange
    mcp_access_token_id = (await add_new_mcp_access_token(test_database_session)).id

    # Act and assert
    with pytest.raises(
        IntegrityError, match="ck_token_usages_mcp_access_token_id_only_for_mcp_query"
    ):
        await _add_token_usage(
            test_database_session,
            operation_type,
            mcp_access_token_id=mcp_access_token_id,
        )


@pytest.mark.parametrize(
    ("column_name", "smallest_value"),
    [("input_tokens", 0), ("output_tokens", 0), ("tool_round_number", 1)],
    ids=["input_tokens", "output_tokens", "tool_round_number"],
)
async def test_number_columns_accept_their_smallest_value(
    test_database_session: AsyncSession, column_name: str, smallest_value: int
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id
    statement = insert(TokenUsage).values(
        build_token_usage_column_values(transaction_id) | {column_name: smallest_value}
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate is None


@pytest.mark.parametrize(
    ("column_name", "too_small_value", "check_name"),
    [
        ("input_tokens", -1, "ck_token_usages_input_tokens_not_negative"),
        ("output_tokens", -1, "ck_token_usages_output_tokens_not_negative"),
        ("tool_round_number", 0, "ck_token_usages_tool_round_number_at_least_one"),
    ],
    ids=["input_tokens", "output_tokens", "tool_round_number"],
)
async def test_number_columns_reject_a_smaller_value(
    test_database_session: AsyncSession,
    column_name: str,
    too_small_value: int,
    check_name: str,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id
    column_values = build_token_usage_column_values(transaction_id) | {
        column_name: too_small_value
    }

    # Act and assert
    with pytest.raises(IntegrityError, match=check_name):
        await add_and_flush(test_database_session, TokenUsage(**column_values))


async def test_insert_token_usage_fails_when_transaction_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `transactions` row has.
    with pytest.raises(
        IntegrityError, match="fk_token_usages_transaction_id_transactions"
    ):
        await add_and_flush(test_database_session, build_token_usage(uuid4()))


async def test_insert_token_usage_fails_when_mcp_access_token_is_unknown(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: an id that no `mcp_access_tokens` row has.
    with pytest.raises(
        IntegrityError, match="fk_token_usages_mcp_access_token_id_mcp_access_tokens"
    ):
        await _add_token_usage(
            test_database_session,
            TokenUsageOperationType.MCP_QUERY,
            mcp_access_token_id=uuid4(),
        )


@pytest.mark.parametrize(
    ("column_name", "referred_table_name"),
    [
        ("transaction_id", "transactions"),
        ("mcp_access_token_id", "mcp_access_tokens"),
    ],
    ids=["transaction_id", "mcp_access_token_id"],
)
async def test_foreign_keys_of_token_usages_use_restrict(
    test_database_session: AsyncSession, column_name: str, referred_table_name: str
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act: the parent rows can never be deleted, because their own trigger
    # refuses it first. So the test reads the rule from the catalog.
    foreign_key_definition = await read_constraint_definition(
        test_database_session, f"fk_token_usages_{column_name}_{referred_table_name}"
    )

    # Assert: RESTRICT, not the default NO ACTION.
    assert foreign_key_definition == (
        f"FOREIGN KEY ({column_name}) REFERENCES {referred_table_name}(id) "
        "ON DELETE RESTRICT"
    )


async def test_delete_token_usage_is_refused_when_one_row_is_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    token_usage = await _add_token_usage(test_database_session)
    statement = text("DELETE FROM public.token_usages WHERE id = :row_id").bindparams(
        row_id=token_usage.id
    )

    # Act
    sqlstate = await get_sqlstate_of_statement(test_database_session, statement)

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, TokenUsage) == 1


async def test_delete_token_usage_is_refused_when_many_rows_are_deleted(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    for _ in range(3):
        await _add_token_usage(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session, text("DELETE FROM public.token_usages")
    )

    # Assert
    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    assert await count_rows(test_database_session, TokenUsage) == 3


async def test_delete_token_usage_error_names_the_table(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Arrange
    await _add_token_usage(test_database_session)

    # Act and assert
    with pytest.raises(DBAPIError, match="token_usages rows are never deleted"):
        await test_database_session.execute(text("DELETE FROM public.token_usages"))


async def test_cleanup_empties_token_usages(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("ARCHITECTURE §9.2")

    # Arrange
    await _add_token_usage(test_database_session)
    connection = await test_database_session.connection()

    # Act: the cleanup uses TRUNCATE, which fires no DELETE trigger.
    await empty_application_tables(connection)

    # Assert
    assert await count_rows(test_database_session, TokenUsage) == 0


async def test_token_usages_table_has_only_the_delete_trigger(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    # Act
    trigger_definitions = await read_trigger_definitions(
        test_database_session, "token_usages"
    )

    # Assert: no trigger against updates, because `SET NULL` is an update.
    assert trigger_definitions == [
        "CREATE TRIGGER reject_delete_on_token_usages "
        "BEFORE DELETE ON public.token_usages "
        "FOR EACH ROW EXECUTE FUNCTION reject_delete()",
    ]


async def test_token_usages_table_has_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §7")

    # Act
    index_definitions = await read_index_definitions(
        test_database_session, "token_usages"
    )

    # Assert
    assert index_definitions == EXPECTED_TOKEN_USAGES_INDEX_DEFINITIONS


async def test_token_usages_table_has_deny_all_row_level_security(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §8")

    # Act
    row_level_security = await read_row_level_security(
        test_database_session, "token_usages"
    )

    # Assert
    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


async def test_check_names_of_token_usages_match_the_model(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §10")

    # Act
    database_check_names = await read_check_names(test_database_session, "token_usages")

    # Assert
    assert database_check_names == read_model_check_names("token_usages")


def test_upgrade_revokes_token_usages_rights_when_default_rights_are_open(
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
            read_table_rights(migrated_test_database_url, "public.token_usages")
        )
        assert rights_by_role == dict.fromkeys(DATA_API_ROLE_NAMES, False)


def test_downgrade_removes_token_usages_and_upgrade_creates_it_again(
    alembic_configuration_at_head: Config,
    migrated_test_database_url: SecretStr,
) -> None:
    allure.dynamic.story("DATA_MODEL §9")

    def read_table_exists() -> bool:
        return asyncio.run(
            read_relation_exists(migrated_test_database_url, "public.token_usages")
        )

    # Act and assert
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    assert read_table_exists() is False

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert read_table_exists() is True
