"""Integration tests: the service function `record_llm_tool_call` (T-158).

The tests use a real session on the TestDB, because only a real session shows
that the row lives in the caller's transaction (RULES §4.2), and that the
database refuses a text of a model.
"""

from dataclasses import fields, replace
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_database_engine, create_session_factory
from app.features.transactions import repository as transactions_repository
from app.features.transactions.constants import ToolCallerType, ToolCallOperationType
from app.features.transactions.models import LlmToolCall
from app.features.transactions.repository import NewLlmToolCall
from app.features.transactions.service import record_llm_tool_call
from app.integrations.llm.tools import ToolErrorCode
from tests.support.database_rows import (
    add_new_mcp_access_token,
    add_new_transaction,
    count_rows,
)

pytestmark = [allure.feature("transactions")]

# The rules these tests check (RULES §10.3).
RECORDING_STORY = "RULES §6a"
NO_CONTENT_STORY = "SECURITY §10a.1"

# A name that a model could invent, with a text of a letter in it.
INVENTED_SENTENCE = "Erika Beispiel lives in Invented Street 1."


def _build_new_application_call(transaction_id: UUID) -> NewLlmToolCall:
    return NewLlmToolCall(
        caller_type=ToolCallerType.APPLICATION,
        transaction_id=transaction_id,
        mcp_access_token_id=None,
        operation_type=ToolCallOperationType.CHAT_ANSWER,
        tool_name="look_up_topic",
        round_number=2,
        error_code=None,
        duration_milliseconds=35,
    )


async def _record(session: AsyncSession, new_llm_tool_call: NewLlmToolCall) -> None:
    await record_llm_tool_call(
        session,
        llm_tool_call_repository=transactions_repository,
        new_llm_tool_call=new_llm_tool_call,
    )


async def _read_only_llm_tool_call(session: AsyncSession) -> dict[str, object]:
    # `populate_existing` loads the values from the database, not the values
    # the session still holds in memory.
    llm_tool_calls = await session.scalars(
        select(LlmToolCall).execution_options(populate_existing=True)
    )
    llm_tool_call = llm_tool_calls.one()
    return {
        column.name: getattr(llm_tool_call, column.name)
        for column in LlmToolCall.__table__.columns
        if column.name not in {"id", "created_at"}
    }


async def test_record_llm_tool_call_stores_a_call_of_our_own_step(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RECORDING_STORY)

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id

    # Act
    await _record(test_database_session, _build_new_application_call(transaction_id))

    # Assert
    assert await _read_only_llm_tool_call(test_database_session) == {
        "caller_type": "application",
        "transaction_id": transaction_id,
        "mcp_access_token_id": None,
        "operation_type": "chat_answer",
        "tool_name": "look_up_topic",
        "round_number": 2,
        "succeeded": True,
        "error_code": None,
        "duration_milliseconds": 35,
    }


async def test_record_llm_tool_call_stores_the_token_of_mcp_over_http(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RECORDING_STORY)

    # Arrange
    access_token_id = (await add_new_mcp_access_token(test_database_session)).id

    # Act
    await _record(
        test_database_session,
        NewLlmToolCall(
            caller_type=ToolCallerType.MCP_HTTP,
            transaction_id=None,
            mcp_access_token_id=access_token_id,
            operation_type=None,
            tool_name="look_up_topic",
            round_number=None,
            error_code=None,
            duration_milliseconds=12,
        ),
    )

    # Assert
    assert await _read_only_llm_tool_call(test_database_session) == {
        "caller_type": "mcp_http",
        "transaction_id": None,
        "mcp_access_token_id": access_token_id,
        "operation_type": None,
        "tool_name": "look_up_topic",
        "round_number": None,
        "succeeded": True,
        "error_code": None,
        "duration_milliseconds": 12,
    }


async def test_record_llm_tool_call_stores_a_local_mcp_call_without_ids(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(RECORDING_STORY)

    # Act
    await _record(
        test_database_session,
        NewLlmToolCall(
            caller_type=ToolCallerType.MCP_LOCAL,
            transaction_id=None,
            mcp_access_token_id=None,
            operation_type=None,
            tool_name="look_up_topic",
            round_number=None,
            error_code=None,
            duration_milliseconds=0,
        ),
    )

    # Assert
    assert await _read_only_llm_tool_call(test_database_session) == {
        "caller_type": "mcp_local",
        "transaction_id": None,
        "mcp_access_token_id": None,
        "operation_type": None,
        "tool_name": "look_up_topic",
        "round_number": None,
        "succeeded": True,
        "error_code": None,
        "duration_milliseconds": 0,
    }


@pytest.mark.parametrize(
    ("tool_name", "error_code", "stored_tool_name"),
    [
        ("look_up_topic", ToolErrorCode.INVALID_TOOL_INPUT, "look_up_topic"),
        ("look_up_topic", ToolErrorCode.NOT_FOUND, "look_up_topic"),
        # The step does not know the tool, so the caller gives no name.
        (None, ToolErrorCode.UNKNOWN_TOOL, "unknown_tool"),
    ],
    ids=["invalid_tool_input", "not_found", "unknown_tool"],
)
async def test_record_llm_tool_call_stores_every_error_code(
    test_database_session: AsyncSession,
    tool_name: str | None,
    error_code: ToolErrorCode,
    stored_tool_name: str,
) -> None:
    allure.dynamic.story(RECORDING_STORY)

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id

    # Act
    await _record(
        test_database_session,
        replace(
            _build_new_application_call(transaction_id),
            tool_name=tool_name,
            error_code=error_code,
        ),
    )

    # Assert
    stored_values = await _read_only_llm_tool_call(test_database_session)
    assert stored_values.get("tool_name") == stored_tool_name
    assert stored_values.get("error_code") == error_code
    assert stored_values.get("succeeded") is False


@pytest.mark.parametrize("error_code", [None, *ToolErrorCode])
async def test_record_llm_tool_call_refuses_an_invented_sentence_as_name(
    test_database_session: AsyncSession, error_code: ToolErrorCode | None
) -> None:
    allure.dynamic.story(NO_CONTENT_STORY)

    # Arrange: a mistake of a later caller, who passes on the invented name.
    transaction_id = (await add_new_transaction(test_database_session)).id
    new_llm_tool_call = replace(
        _build_new_application_call(transaction_id),
        tool_name=INVENTED_SENTENCE,
        error_code=error_code,
    )

    # Act and assert: two CHECKs refuse it when the code is `unknown_tool`.
    with pytest.raises(IntegrityError, match="ck_llm_tool_calls_tool_name_") as raised:
        await _record(test_database_session, new_llm_tool_call)
    assert INVENTED_SENTENCE not in str(raised.value)


async def test_record_llm_tool_call_refuses_an_invented_name_in_snake_case(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(NO_CONTENT_STORY)

    # Arrange: this name has the right form, but the tool does not exist.
    transaction_id = (await add_new_transaction(test_database_session)).id
    new_llm_tool_call = replace(
        _build_new_application_call(transaction_id),
        tool_name="erika_beispiel_lives_here",
        error_code=ToolErrorCode.UNKNOWN_TOOL,
    )

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="ck_llm_tool_calls_tool_name_unknown_exactly_for_unknown_tool",
    ):
        await _record(test_database_session, new_llm_tool_call)


@pytest.mark.parametrize("error_code", [None, ToolErrorCode.NOT_FOUND])
async def test_record_llm_tool_call_refuses_a_missing_name_with_another_code(
    test_database_session: AsyncSession, error_code: ToolErrorCode | None
) -> None:
    allure.dynamic.story(RECORDING_STORY)

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id
    new_llm_tool_call = replace(
        _build_new_application_call(transaction_id),
        tool_name=None,
        error_code=error_code,
    )

    # Act and assert
    with pytest.raises(
        IntegrityError,
        match="ck_llm_tool_calls_tool_name_unknown_exactly_for_unknown_tool",
    ):
        await _record(test_database_session, new_llm_tool_call)


def test_new_llm_tool_call_has_no_field_for_content() -> None:
    allure.dynamic.story(NO_CONTENT_STORY)

    # Act
    field_names = {field.name for field in fields(NewLlmToolCall)}

    # Assert: no input, no result, no free error text and no `succeeded`. A
    # new field must be checked here before it can be stored.
    assert field_names == {
        "caller_type",
        "transaction_id",
        "mcp_access_token_id",
        "operation_type",
        "tool_name",
        "round_number",
        "error_code",
        "duration_milliseconds",
    }


async def test_record_llm_tool_call_row_is_gone_after_rollback(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("RULES §4.2")

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id
    await _record(test_database_session, _build_new_application_call(transaction_id))

    # Act: the work of the caller fails, so its transaction is rolled back.
    await test_database_session.rollback()

    # Assert
    assert await count_rows(test_database_session, LlmToolCall) == 0


async def test_record_llm_tool_call_row_is_not_visible_before_commit(
    test_database_session: AsyncSession, migrated_test_database_url: SecretStr
) -> None:
    allure.dynamic.story("RULES §4.2")

    # Arrange
    transaction_id = (await add_new_transaction(test_database_session)).id
    await _record(test_database_session, _build_new_application_call(transaction_id))
    second_engine = create_database_engine(migrated_test_database_url)

    # Act: a second session counts before and after the caller's commit.
    try:
        async with create_session_factory(second_engine)() as second_session:
            count_before_commit = await count_rows(second_session, LlmToolCall)
            await test_database_session.commit()
            count_after_commit = await count_rows(second_session, LlmToolCall)
    finally:
        await second_engine.dispose()

    # Assert: the count after the commit shows the second session can see it.
    assert count_before_commit == 0
    assert count_after_commit == 1


async def test_record_llm_tool_call_fails_at_once_for_unknown_transaction(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("DATA_MODEL §4")

    # Act and assert: the flush sends the INSERT inside the call, so the error
    # comes before any commit.
    with pytest.raises(
        IntegrityError, match="fk_llm_tool_calls_transaction_id_transactions"
    ):
        await _record(test_database_session, _build_new_application_call(uuid4()))
