"""Integration tests: the tool-calling loop with its real recorder (T-165, T-166).

They need the TestDB: only a real database shows a lock, a commit and a rollback.
The model is scripted, so no test pays for a call.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import timedelta
from typing import Literal, NoReturn
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.knowledge.tools import (
    SEARCH_OFFICIAL_SOURCES_TOOL,
    SearchOfficialSourcesToolOutput,
)
from app.features.transactions import tool_loop_recorder
from app.features.transactions.constants import (
    TOKEN_USAGE_LOCK_TIMEOUT,
    ToolCallOperationType,
)
from app.features.transactions.models import LlmToolCall, TokenUsage, Transaction
from app.features.transactions.tool_loop_recorder import TransactionToolLoopRecorder
from app.integrations.llm.base import (
    LlmProviderUnavailableError,
    LlmRequest,
    LlmResult,
)
from app.integrations.llm.call_results import (
    LlmCallUsage,
    TemporaryLlmStepUnavailableError,
)
from app.integrations.llm.tools import (
    StepTools,
    ToolErrorCode,
    ToolResources,
    ToolScope,
    TransactionTokenPayer,
)
from tests.support.database_rows import (
    add_new_authority,
    add_new_transaction,
    count_rows,
)
from tests.support.dummy_tools import (
    DummyToolOutput,
    LookUpTopicToolInput,
    create_look_up_topic_tool,
    create_resources,
    create_scope,
)
from tests.support.knowledge_search import (
    ANSWER_TOKENS,
    build_arrow_provider,
    create_search_resources,
    get_session_factory,
    save_searchable_source,
)
from tests.support.llm_tool_messages import create_tool_call
from tests.support.tool_loop import (
    ModelStep,
    ScriptedModel,
    ask_for_tools,
    create_loop_client,
    give_answer,
    run_loop,
)

pytestmark = [allure.feature("transactions")]

LOOP_STORY = "ARCHITECTURE §7.11"
COST_STORY = "RULES §6"

GOOD_CALL = LlmCallUsage(
    provider_name="main",
    model_name="main-model",
    used_fallback=False,
    input_tokens=120,
    output_tokens=30,
    token_counts_complete=True,
)
CALL_WITHOUT_COUNTS = LlmCallUsage(
    provider_name="fallback",
    model_name="fallback-model",
    used_fallback=True,
    input_tokens=0,
    output_tokens=0,
    token_counts_complete=False,
)


async def _save_transaction(session: AsyncSession) -> UUID:
    transaction_id = (await add_new_transaction(session)).id
    await session.commit()
    return transaction_id


def _create_recorder(
    session: AsyncSession, transaction_id: UUID
) -> TransactionToolLoopRecorder:
    return TransactionToolLoopRecorder(
        session_factory=get_session_factory(session),
        transaction_id=transaction_id,
        operation_type=ToolCallOperationType.CHAT_ANSWER,
        prompt_version="reply_chat_answer_v2",
    )


async def _read_model_rows(session: AsyncSession) -> list[tuple[object, ...]]:
    rows = await session.execute(
        select(
            TokenUsage.operation_type,
            TokenUsage.tool_round_number,
            TokenUsage.model_name,
            TokenUsage.used_fallback,
            TokenUsage.input_tokens,
            TokenUsage.output_tokens,
            TokenUsage.token_counts_complete,
        ).order_by(TokenUsage.tool_round_number, TokenUsage.input_tokens)
    )
    return [tuple(row) for row in rows]


# The rows.


async def test_recorder_saves_every_model_call_of_a_round(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(COST_STORY)
    transaction_id = await _save_transaction(test_database_session)
    recorder = _create_recorder(test_database_session, transaction_id)

    await recorder.record_model_calls((CALL_WITHOUT_COUNTS, GOOD_CALL), round_number=2)

    assert await _read_model_rows(test_database_session) == [
        ("chat_answer", 2, "fallback-model", True, 0, 0, False),
        ("chat_answer", 2, "main-model", False, 120, 30, True),
    ]
    rows = (await test_database_session.scalars(select(TokenUsage))).all()
    assert {row.transaction_id for row in rows} == {transaction_id}
    assert {row.prompt_version for row in rows} == {"reply_chat_answer_v2"}
    assert {row.provider_name for row in rows} == {"main", "fallback"}


async def test_recorder_saves_known_and_unknown_tools(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(COST_STORY)
    transaction_id = await _save_transaction(test_database_session)
    recorder = _create_recorder(test_database_session, transaction_id)

    for tool_name, round_number, error_code in (
        ("look_up_topic", 1, None),
        (None, 2, ToolErrorCode.UNKNOWN_TOOL),
    ):
        await recorder.record_tool_call(
            tool_name=tool_name,
            round_number=round_number,
            error_code=error_code,
            duration_milliseconds=25,
        )

    rows = await test_database_session.scalars(
        select(LlmToolCall).order_by(LlmToolCall.round_number)
    )
    assert [
        (
            row.caller_type,
            row.transaction_id,
            row.operation_type,
            row.tool_name,
            row.round_number,
            row.succeeded,
            row.error_code,
            row.duration_milliseconds,
        )
        for row in rows
    ] == [
        (
            "application",
            transaction_id,
            "chat_answer",
            "look_up_topic",
            1,
            True,
            None,
            25,
        ),
        (
            "application",
            transaction_id,
            "chat_answer",
            "unknown_tool",
            2,
            False,
            "unknown_tool",
            25,
        ),
    ]


# A lock on the transaction row, and other errors while saving.


async def _record_model_calls(recorder: TransactionToolLoopRecorder) -> None:
    await recorder.record_model_calls((GOOD_CALL, CALL_WITHOUT_COUNTS), round_number=3)


async def _record_tool_call(recorder: TransactionToolLoopRecorder) -> None:
    await recorder.record_tool_call(
        tool_name="look_up_topic",
        round_number=3,
        error_code=None,
        duration_milliseconds=25,
    )


EACH_SAVE = pytest.mark.parametrize(
    ("save", "expected_numbers"),
    [
        (
            _record_model_calls,
            {
                "model_calls": 2,
                "input_tokens": 120,
                "output_tokens": 30,
                "token_counts_complete": False,
            },
        ),
        (
            _record_tool_call,
            {"tool_name": "look_up_topic", "duration_milliseconds": 25},
        ),
    ],
    ids=["model_calls", "tool_call"],
)


@EACH_SAVE
async def test_lock_on_the_transaction_row_ends_the_save_with_a_log_line(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    save: Callable[[TransactionToolLoopRecorder], Awaitable[None]],
    expected_numbers: dict[str, object],
) -> None:
    allure.dynamic.story(COST_STORY)

    # Arrange: the same rule as in the search tool, but a shorter time.
    assert TOKEN_USAGE_LOCK_TIMEOUT == timedelta(seconds=5)
    monkeypatch.setattr(
        tool_loop_recorder, "TOKEN_USAGE_LOCK_TIMEOUT", timedelta(milliseconds=200)
    )
    transaction_id = await _save_transaction(test_database_session)
    recorder = _create_recorder(test_database_session, transaction_id)
    await test_database_session.execute(
        select(Transaction.id).where(Transaction.id == transaction_id).with_for_update()
    )

    # Act: without the limit, this would wait for ever.
    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(DBAPIError, match="lock timeout"),
    ):
        async with asyncio.timeout(30):
            await save(recorder)
    await test_database_session.rollback()

    # Assert
    [record] = caplog.records
    values = vars(record)
    assert {name: values.get(name) for name in expected_numbers} == expected_numbers
    assert values.get("transaction_id") == transaction_id
    assert values.get("tool_round_number") == 3
    assert values.get("exc_info") is None
    assert await count_rows(test_database_session, TokenUsage) == 0
    assert await count_rows(test_database_session, LlmToolCall) == 0


@EACH_SAVE
async def test_save_that_is_cancelled_keeps_its_numbers_in_the_log(
    test_database_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    save: Callable[[TransactionToolLoopRecorder], Awaitable[None]],
    expected_numbers: dict[str, object],
) -> None:
    allure.dynamic.story(COST_STORY)

    async def stop(*arguments: object, **values: object) -> NoReturn:
        raise asyncio.CancelledError

    monkeypatch.setattr(tool_loop_recorder, "record_token_usage", stop)
    monkeypatch.setattr(tool_loop_recorder, "record_llm_tool_call", stop)
    recorder = _create_recorder(test_database_session, uuid4())

    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(asyncio.CancelledError),
    ):
        await save(recorder)

    [record] = caplog.records
    values = vars(record)
    assert {name: values.get(name) for name in expected_numbers} == expected_numbers


# The loop on the TestDB.


async def _complete_transaction(resources: ToolResources, transaction_id: UUID) -> None:
    # What a tool with a write does: it uses the session of the caller.
    await resources.database_session.execute(
        update(Transaction)
        .where(Transaction.id == transaction_id)
        .values(transaction_status="completed", completed_at=func.now())
    )


async def _read_status(session: AsyncSession) -> str | None:
    return await session.scalar(select(Transaction.transaction_status))


async def test_tool_cannot_write_with_the_session_of_the_loop(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story("SECURITY §10a.1")
    transaction_id = await _save_transaction(test_database_session)
    session_factory = get_session_factory(test_database_session)

    async with session_factory() as loop_session:

        async def look_up_topic(
            tool_input: LookUpTopicToolInput, scope: ToolScope, resources: ToolResources
        ) -> DummyToolOutput:
            await _complete_transaction(resources, transaction_id)
            return DummyToolOutput(text="Invented rule")

        tool = replace(create_look_up_topic_tool(), handler=look_up_topic)
        with pytest.raises(DBAPIError, match="read-only transaction"):
            await run_loop(
                create_loop_client(ScriptedModel([ask_for_tools(), give_answer()])),
                StepTools(tools=(tool,)),
                _create_recorder(test_database_session, transaction_id),
                resources=create_resources(database_session=loop_session),
            )

    assert await _read_status(test_database_session) == "started"


@pytest.mark.parametrize("has_error_code", [False, True], ids=["success", "not_found"])
async def test_tool_reads_in_a_transaction_that_ends_with_it(
    test_database_session: AsyncSession, has_error_code: bool
) -> None:
    allure.dynamic.story(LOOP_STORY)
    transaction_id = await _save_transaction(test_database_session)
    session_factory = get_session_factory(test_database_session)
    recorder = _create_recorder(test_database_session, transaction_id)
    open_transactions: list[bool] = []

    async with session_factory() as loop_session:

        async def look_up_topic(
            tool_input: LookUpTopicToolInput, scope: ToolScope, resources: ToolResources
        ) -> DummyToolOutput | Literal[ToolErrorCode.NOT_FOUND]:
            assert await _read_status(resources.database_session) == "started"
            if has_error_code:
                return ToolErrorCode.NOT_FOUND
            return DummyToolOutput(text="Invented rule")

        class WatchingModel(ScriptedModel):
            async def generate_answer(
                self, request: LlmRequest, model_name: str
            ) -> LlmResult:
                open_transactions.append(loop_session.in_transaction())
                return await super().generate_answer(request, model_name)

        tool = replace(create_look_up_topic_tool(), handler=look_up_topic)
        await run_loop(
            create_loop_client(WatchingModel([ask_for_tools(), give_answer()])),
            StepTools(tools=(tool,)),
            recorder,
            resources=create_resources(
                database_session=loop_session, session_factory=session_factory
            ),
        )
        # The caller saves its answer with the same session after the loop.
        await _complete_transaction(
            create_resources(database_session=loop_session), transaction_id
        )
        await loop_session.commit()

    assert await _read_status(test_database_session) == "completed"
    assert open_transactions == [False, False]
    assert await count_rows(test_database_session, TokenUsage) == 2
    assert await count_rows(test_database_session, LlmToolCall) == 1


async def test_failed_loop_keeps_every_paid_call(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(COST_STORY)
    transaction_id = await _save_transaction(test_database_session)
    busy = ModelStep(ending=LlmProviderUnavailableError("invented problem"))
    # The same id, so the pause of the second try is the only waiting.
    model = ScriptedModel([ask_for_tools(), busy, busy])
    session_factory = get_session_factory(test_database_session)

    async with session_factory() as loop_session:
        with pytest.raises(TemporaryLlmStepUnavailableError):
            await run_loop(
                create_loop_client(model, has_fallback=False),
                StepTools(tools=(create_look_up_topic_tool(),)),
                _create_recorder(test_database_session, transaction_id),
                resources=create_resources(database_session=loop_session),
            )

    assert await _read_model_rows(test_database_session) == [
        ("chat_answer", 1, "main-model", False, 100, 10, True),
        ("chat_answer", 2, "main-model", False, 0, 0, False),
        ("chat_answer", 2, "main-model", False, 0, 0, False),
    ]


async def test_loop_with_the_real_search_tool_saves_its_tokens_once(
    test_database_session: AsyncSession,
) -> None:
    allure.dynamic.story(COST_STORY)

    # Arrange
    authority = await add_new_authority(test_database_session)
    _, [chunk] = await save_searchable_source(
        test_database_session, authority.id, [("Die Frist ist ein Monat.", 0.0)]
    )
    authority_id, chunk_id = authority.id, chunk.id
    transaction_id = await _save_transaction(test_database_session)
    model = ScriptedModel(
        [
            ask_for_tools(
                create_tool_call(
                    tool_name="search_official_sources", tool_input={"query": "Frist"}
                )
            ),
            give_answer(),
        ]
    )

    # Act
    async with get_session_factory(test_database_session)() as loop_session:
        result = await run_loop(
            create_loop_client(model),
            StepTools(tools=(SEARCH_OFFICIAL_SOURCES_TOOL,)),
            _create_recorder(test_database_session, transaction_id),
            scope=create_scope(
                authority_id=authority_id,
                token_payer=TransactionTokenPayer(transaction_id=transaction_id),
            ),
            resources=create_search_resources(loop_session, build_arrow_provider(0.0)),
        )

    # Assert: the ids of the found chunks come back (T-256).
    [tool_run] = result.tool_runs
    assert isinstance(tool_run.output, SearchOfficialSourcesToolOutput)
    assert [found.id for found in tool_run.output.chunks] == [chunk_id]
    # One row for the search, from the tool itself, and one for each round.
    rows = await test_database_session.scalars(select(TokenUsage))
    assert sorted(
        (row.operation_type, row.tool_round_number or 0, row.input_tokens)
        for row in rows
    ) == [
        ("chat_answer", 1, 100),
        ("chat_answer", 2, 200),
        ("retrieval_query", 0, ANSWER_TOKENS),
    ]
    [tool_row] = await test_database_session.scalars(select(LlmToolCall))
    assert (tool_row.tool_name, tool_row.round_number) == ("search_official_sources", 1)
