"""Integration test: the costs of a step without tools (RULES §6)."""

import allure
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.transactions.constants import TokenUsageOperationType
from app.features.transactions.model_call_recorder import record_model_calls_of_step
from app.features.transactions.models import TokenUsage
from app.integrations.llm.call_results import LlmCallUsage
from tests.support.database_rows import add_new_transaction
from tests.support.knowledge_search import get_session_factory

pytestmark = [allure.feature("transactions")]


async def test_every_call_of_a_step_is_saved_with_its_own_numbers(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RULES §6")

    # Arrange: no two calls have the same value anywhere.
    transaction_id = (await add_new_transaction(test_database_session)).id
    await test_database_session.commit()
    calls = [
        LlmCallUsage(
            provider_name="main",
            model_name="main-model",
            used_fallback=False,
            input_tokens=120,
            output_tokens=30,
            token_counts_complete=True,
        ),
        LlmCallUsage(
            provider_name="fallback",
            model_name="fallback-model",
            used_fallback=True,
            input_tokens=450,
            output_tokens=70,
            token_counts_complete=False,
        ),
    ]

    # Act
    await record_model_calls_of_step(
        get_session_factory(test_database_session),
        transaction_id=transaction_id,
        operation_type=TokenUsageOperationType.REPLY_PREVIEW,
        prompt_version="reply_preview_v2",
        calls=calls,
    )

    # Assert
    rows = await test_database_session.scalars(
        select(TokenUsage).order_by(TokenUsage.input_tokens)
    )
    saved_rows = [
        (
            row.transaction_id,
            row.operation_type,
            row.prompt_version,
            row.tool_round_number,
            row.provider_name,
            row.model_name,
            row.used_fallback,
            row.input_tokens,
            row.output_tokens,
            row.token_counts_complete,
        )
        for row in rows
    ]
    step_values = (transaction_id, "reply_preview", "reply_preview_v2", None)
    assert saved_rows == [
        (*step_values, "main", "main-model", False, 120, 30, True),
        (*step_values, "fallback", "fallback-model", True, 450, 70, False),
    ]
