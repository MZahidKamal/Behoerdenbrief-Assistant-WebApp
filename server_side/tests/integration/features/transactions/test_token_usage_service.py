"""Integration tests: the service function `record_token_usage` (T-146).

The tests use a real session on the TestDB, because only a real session shows
that the usage row lives in the caller's transaction (RULES §6): a rollback
removes it, and a second session does not see it before the commit.
"""

from dataclasses import asdict, fields
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.models import TokenUsage
from app.features.transactions.repository import NewTokenUsage
from app.features.transactions.service import record_token_usage
from tests.factories.mcp_access_tokens import build_mcp_access_token
from tests.support.database_rows import (
    add_and_flush,
    add_new_knowledge_source,
    add_new_transaction,
    add_new_user,
    count_rows,
)

pytestmark = [allure.feature("transactions")]


def _build_new_explanation_usage(transaction_id: UUID | None) -> NewTokenUsage:
    return NewTokenUsage(
        operation_type=TokenUsageOperationType.EXPLANATION,
        transaction_id=transaction_id,
        knowledge_source_id=None,
        mcp_access_token_id=None,
        provider_name="invented_provider",
        model_name="invented-model-1",
        used_fallback=False,
        prompt_version="explanation_v1",
        tool_round_number=None,
        input_tokens=1200,
        output_tokens=300,
        token_counts_complete=True,
    )


async def _read_only_token_usage(session: AsyncSession) -> dict[str, object]:
    # `populate_existing` loads the values from the database, not the values
    # the session still holds in memory.
    token_usages = await session.scalars(
        select(TokenUsage).execution_options(populate_existing=True)
    )
    token_usage = token_usages.one()
    return {
        field.name: getattr(token_usage, field.name) for field in fields(NewTokenUsage)
    }


async def test_record_token_usage_stores_every_field_of_a_chat_round(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RULES §6")

    # Arrange: the second tool round, answered by the fallback model.
    transaction = await add_new_transaction(test_database_session)
    new_token_usage = NewTokenUsage(
        operation_type=TokenUsageOperationType.CHAT_ANSWER,
        transaction_id=transaction.id,
        knowledge_source_id=None,
        mcp_access_token_id=None,
        provider_name="invented_fallback_provider",
        model_name="invented-model-2",
        used_fallback=True,
        prompt_version="reply_chat_answer_v1",
        tool_round_number=2,
        input_tokens=2500,
        output_tokens=410,
        token_counts_complete=False,
    )

    # Act
    await record_token_usage(
        test_database_session,
        token_usage_repository=transactions_repository,
        new_token_usage=new_token_usage,
    )

    # Assert
    stored_values = await _read_only_token_usage(test_database_session)
    assert stored_values == asdict(new_token_usage)


async def test_record_token_usage_stores_source_of_knowledge_ingestion(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange: an embedding call has no prompt and gives no output tokens.
    knowledge_source = await add_new_knowledge_source(test_database_session)
    new_token_usage = NewTokenUsage(
        operation_type=TokenUsageOperationType.KNOWLEDGE_INGESTION,
        transaction_id=None,
        knowledge_source_id=knowledge_source.id,
        mcp_access_token_id=None,
        provider_name="invented_provider",
        model_name="invented-embedding-model",
        used_fallback=False,
        prompt_version=None,
        tool_round_number=None,
        input_tokens=18000,
        output_tokens=0,
        token_counts_complete=True,
    )

    # Act
    await record_token_usage(
        test_database_session,
        token_usage_repository=transactions_repository,
        new_token_usage=new_token_usage,
    )

    # Assert
    stored_values = await _read_only_token_usage(test_database_session)
    assert stored_values == asdict(new_token_usage)


async def test_record_token_usage_stores_access_token_of_mcp_query(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    # Arrange
    admin_user = await add_new_user(test_database_session)
    mcp_access_token = build_mcp_access_token(admin_user.id)
    await add_and_flush(test_database_session, mcp_access_token)
    new_token_usage = NewTokenUsage(
        operation_type=TokenUsageOperationType.MCP_QUERY,
        transaction_id=None,
        knowledge_source_id=None,
        mcp_access_token_id=mcp_access_token.id,
        provider_name="invented_provider",
        model_name="invented-embedding-model",
        used_fallback=False,
        prompt_version=None,
        tool_round_number=None,
        input_tokens=12,
        output_tokens=0,
        token_counts_complete=True,
    )

    # Act
    await record_token_usage(
        test_database_session,
        token_usage_repository=transactions_repository,
        new_token_usage=new_token_usage,
    )

    # Assert
    stored_values = await _read_only_token_usage(test_database_session)
    assert stored_values == asdict(new_token_usage)


def test_new_token_usage_has_no_field_for_text_of_prompt_or_answer() -> None:
    allure.dynamic.story("SECURITY §15")

    # Act
    field_names = {field.name for field in fields(NewTokenUsage)}

    # Assert: a new field must be checked here before it can be stored.
    assert field_names == {
        "operation_type",
        "transaction_id",
        "knowledge_source_id",
        "mcp_access_token_id",
        "provider_name",
        "model_name",
        "used_fallback",
        "prompt_version",
        "tool_round_number",
        "input_tokens",
        "output_tokens",
        "token_counts_complete",
    }


async def test_record_token_usage_row_is_gone_after_rollback(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RULES §6")

    # Arrange
    transaction = await add_new_transaction(test_database_session)
    await record_token_usage(
        test_database_session,
        token_usage_repository=transactions_repository,
        new_token_usage=_build_new_explanation_usage(transaction.id),
    )

    # Act: the work of the caller fails, so its transaction is rolled back.
    await test_database_session.rollback()

    # Assert
    assert await count_rows(test_database_session, TokenUsage) == 0


async def test_record_token_usage_row_is_not_visible_before_commit(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story("RULES §6")

    # Arrange
    transaction = await add_new_transaction(test_database_session)
    await record_token_usage(
        test_database_session,
        token_usage_repository=transactions_repository,
        new_token_usage=_build_new_explanation_usage(transaction.id),
    )
    second_engine = create_database_engine(migrated_test_database_url)

    # Act: a second session counts before and after the caller's commit.
    try:
        async with create_session_factory(second_engine)() as second_session:
            count_before_commit = await count_rows(second_session, TokenUsage)
            await test_database_session.commit()
            count_after_commit = await count_rows(second_session, TokenUsage)
    finally:
        await second_engine.dispose()

    # Assert: the count after the commit shows the second session can see it.
    assert count_before_commit == 0
    assert count_after_commit == 1


async def test_record_token_usage_fails_at_once_for_unknown_transaction(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: the flush sends the INSERT inside the call, so the error
    # comes before any commit.
    with pytest.raises(
        IntegrityError, match="fk_token_usages_transaction_id_transactions"
    ):
        await record_token_usage(
            test_database_session,
            token_usage_repository=transactions_repository,
            new_token_usage=_build_new_explanation_usage(uuid4()),
        )


async def test_record_token_usage_fails_when_explanation_has_no_transaction(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")

    # Act and assert: the database refuses the combination.
    with pytest.raises(
        IntegrityError, match="ck_token_usages_transaction_id_matches_operation_type"
    ):
        await record_token_usage(
            test_database_session,
            token_usage_repository=transactions_repository,
            new_token_usage=_build_new_explanation_usage(None),
        )
