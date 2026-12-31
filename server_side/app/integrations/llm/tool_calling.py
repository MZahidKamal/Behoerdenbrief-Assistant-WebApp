"""The tool-calling loop: ask the model, run its tools, ask again, until it answers.

The model decides here how often we pay and which of our code runs. So every
number has a fixed limit (ARCHITECTURE §7.11, MEMORY D-343):

- `LLM_MAX_TOOL_ROUNDS` rounds with tools (5), then one round without them.
- Three failed model calls in all rounds together. So one loop never makes more
  than 6 + 3 = 9 paid model calls.
- Five tool runs for one answer of the model, one after the other.
- 60,000 characters of tool results. After that, the model must answer.
- Ten minutes for everything.
- A cost limit of the caller, when it has one. It is asked before every further
  round with tools. When it is reached, the model must answer (MEMORY D-346).

The same call does not run twice: after a run with an output, the model only
hears that it already has the result. A tool whose result depends on its earlier
calls has a mark, and only such a tool runs again.

An integration imports no feature. So the caller gives a recorder that saves
every model call and every tool call at once: a later error or a rollback of the
caller never loses the cost.

No transaction is open while a model works. The loop refuses a session that is
already in a transaction. A tool can only read with this session, and the loop
rolls it back after each tool. What a tool wants to change, it gives back as its
output, and the caller saves it together with the answer.

A cancelled task goes through at once. The model calls of the round that was
running are then not saved.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import Final, Literal, Protocol, cast
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import allow_only_reading, discard_after_commit_callbacks
from app.integrations.embeddings.base import EmbeddingProviderUnavailableError
from app.integrations.llm.base import (
    LlmAssistantMessage,
    LlmRequest,
    LlmResult,
    LlmToolCall,
    LlmToolResult,
    LlmToolResultsMessage,
)
from app.integrations.llm.call_results import (
    LlmCallUsage,
    LlmClientResult,
    LlmStepFailedError,
    LlmStepUnavailableError,
)
from app.integrations.llm.client import (
    MIN_SECONDS_FOR_A_CALL,
    LlmClient,
    LlmStepLimits,
)
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.tools import (
    AnyToolDefinition,
    StepTools,
    ToolErrorCode,
    ToolOutput,
    ToolResources,
    ToolRunResult,
    ToolScope,
    run_tool,
)

# The setting `LLM_MAX_TOOL_ROUNDS` can be smaller, never larger.
MAX_TOOL_ROUNDS: Final = 5
# In all rounds together. One more failed call ends the loop.
FORGIVEN_FAILED_CALLS: Final = 3
MAX_TOOL_RUNS_PER_ANSWER: Final = 5
# The text of all tool results together. It is counted after each round, so the
# results of one round can go above it. RAG §7.8 has the largest sum.
MAX_TOOL_RESULT_CHARACTERS: Final = 60_000

# Everything together: model calls, pauses, tools and saving.
TOOL_LOOP_TIME_LIMIT_SECONDS: Final = 600.0
# With less time, the model must answer now: a short answer is better than none.
MIN_SECONDS_FOR_A_ROUND_WITH_TOOLS: Final = 60.0
# A slow database must not use up the time of the answer.
COST_LIMIT_CHECK_SECONDS: Final = 5.0

# Tells whether the cost limit of the caller is reached. An integration knows no
# limit and no prices, so the caller gives this function.
type CostLimitCheck = Callable[[], Awaitable[bool]]

logger = logging.getLogger(__name__)


class ToolLoopSessionInUseError(Exception):
    """The session of the caller is already in a transaction.

    This is a mistake in our code: the transaction, and maybe a lock, would
    stay open for minutes while the model works.
    """


class RepeatedToolCallOutput(ToolOutput):
    """What the model gets when it already has the result of the same call."""

    already_answered: Literal[True] = True
    note: str = "You already have the result of this call. Use it."


class ToolLoopRecorder(Protocol):
    """Saves what the loop did. Each method commits before it returns."""

    async def record_model_calls(
        self, calls: tuple[LlmCallUsage, ...], *, round_number: int
    ) -> None:
        """Save the model calls of one round, the failed ones included.

        Args:
            calls: The calls in their order.
            round_number: The round, counted from 1.
        """
        ...

    async def record_tool_call(
        self,
        *,
        tool_name: str | None,
        round_number: int,
        error_code: ToolErrorCode | None,
        duration_milliseconds: int,
    ) -> None:
        """Save one tool call after it ran.

        Args:
            tool_name: Our own name of the tool; `None` when the step does not
                have the tool. The name from the model never comes here.
            round_number: The round, counted from 1.
            error_code: Why the tool gave no result, or `None`.
            duration_milliseconds: How long the tool worked.
        """
        ...


@dataclass(frozen=True, kw_only=True)
class SuccessfulToolRun:
    """One tool that gave a result in this loop.

    Attributes:
        tool_name: Our own name of the tool.
        output: What the tool gave. It can hold text of a letter.
    """

    tool_name: str
    output: ToolOutput = field(repr=False)


@dataclass(frozen=True, kw_only=True)
class ToolLoopResult[AnswerType]:
    """The final answer and the tools behind it.

    Attributes:
        answer: The checked answer.
        tool_runs: Every tool that gave a result, in the order of the runs.
        failed_tool_names: Our own name of every tool of the step that the model
            called without getting a result, for example with a wrong input.
    """

    answer: AnswerType = field(repr=False)
    tool_runs: tuple[SuccessfulToolRun, ...]
    failed_tool_names: frozenset[str]


async def run_tool_calling_loop[AnswerType](
    llm_client: LlmClient,
    prompt_step: PromptStep,
    first_request: LlmRequest,
    read_answer: Callable[[LlmResult, tuple[SuccessfulToolRun, ...]], AnswerType],
    *,
    step_tools: StepTools,
    scope: ToolScope,
    resources: ToolResources,
    recorder: ToolLoopRecorder,
    max_tool_rounds: int,
    is_cost_limit_reached: CostLimitCheck | None,
) -> ToolLoopResult[AnswerType]:
    """Let the model work with its tools until it gives the final answer.

    Args:
        llm_client: Makes the model calls.
        prompt_step: The step that needs the answer. It decides the model.
        first_request: The instructions and the data, with one user message.
            The loop itself sets the tools.
        read_answer: Reads and checks the final answer. It also gets the tools
            that ran with success, because an answer may use only what a tool
            has shown. It runs in a thread, and it raises
            `LlmAnswerInvalidError` for an answer that the step cannot use.
        step_tools: The tools of the step, at least one.
        scope: For whom the tools work, set by our code.
        resources: With what the tools work. The session must not be in a
            transaction. The tools only read with it.
        recorder: Saves every model call and every tool call. Nobody saves
            them a second time: a final error comes without its saved calls.
        max_tool_rounds: The setting `LLM_MAX_TOOL_ROUNDS`.
        is_cost_limit_reached: Asked before every round with tools after the
            first one; `None` for a step without a cost limit. The first round
            is the business of the caller, because it can still start nothing.

    Returns:
        The checked answer and the successful tool runs.

    Raises:
        LlmStepAnswerInvalidError: The last call gave an unusable answer, also
            when it asked for a tool in the last round.
        LlmStepUnavailableError: The last call gave no answer, or the time of
            the loop is over.
        ToolLoopSessionInUseError: The session is already in a transaction.
        ValueError: The step has no tools, the request already has tool
            messages, or the number of rounds is wrong.
    """
    if resources.database_session.in_transaction():
        raise ToolLoopSessionInUseError(
            "The tool-calling loop needs a session without an open transaction."
        )
    if not 1 <= max_tool_rounds <= MAX_TOOL_ROUNDS:
        raise ValueError(f"The number of tool rounds must be 1 to {MAX_TOOL_ROUNDS}.")
    if len(first_request.messages) != 1:
        raise ValueError("The first request of a loop has only the user message.")

    clock = asyncio.get_running_loop().time
    end_time = clock() + TOOL_LOOP_TIME_LIMIT_SECONDS
    tool_runner = _ToolRunner(
        step_tools=step_tools,
        scope=scope,
        resources=resources,
        recorder=recorder,
        end_time=end_time,
    )
    request = replace(first_request, tools=step_tools.build_llm_tool_definitions())
    used_call_ids: set[str] = set()
    forgiven_failures = FORGIVEN_FAILED_CALLS
    uses_only_fallback = False
    round_number = 0

    # It ends: after the last round with tools comes one in which the client
    # accepts only an answer.
    while True:
        round_number += 1
        # Only when a round with tools is still possible: the last round comes
        # in every case, so its answer would change nothing.
        must_save_costs = (
            is_cost_limit_reached is not None
            and 1 < round_number <= max_tool_rounds
            and await _ask_cost_limit(is_cost_limit_reached, round_number)
        )
        seconds_left = end_time - clock()
        _require_time_for_a_call(seconds_left)
        request = replace(
            request,
            tool_calls_allowed=(
                round_number <= max_tool_rounds
                and not must_save_costs
                and seconds_left >= MIN_SECONDS_FOR_A_ROUND_WITH_TOOLS
                and tool_runner.result_characters < MAX_TOOL_RESULT_CHARACTERS
            ),
        )
        successful_runs = tuple(tool_runner.successful_runs)
        client_result = await _ask_model(
            llm_client,
            prompt_step,
            request,
            read_answer,
            successful_runs=successful_runs,
            limits=LlmStepLimits(
                max_seconds=seconds_left,
                forgiven_failures=forgiven_failures,
                uses_only_fallback=uses_only_fallback,
            ),
            recorder=recorder,
            round_number=round_number,
        )
        llm_result = client_result.llm_result
        if not llm_result.tool_calls:
            # Without tool calls, the client has always run `read_answer`.
            return ToolLoopResult(
                answer=cast(AnswerType, client_result.answer),
                tool_runs=successful_runs,
                failed_tool_names=frozenset(tool_runner.failed_tool_names),
            )

        # Every call before the last one has failed.
        forgiven_failures -= len(client_result.calls) - 1
        uses_only_fallback = client_result.calls[-1].used_fallback

        tool_calls = _give_each_call_its_own_id(llm_result.tool_calls, used_call_ids)
        tool_results = await tool_runner.run_tools(tool_calls, round_number)
        request = replace(
            request,
            messages=(
                *request.messages,
                LlmAssistantMessage(text=llm_result.text, tool_calls=tool_calls),
                LlmToolResultsMessage(tool_results=tool_results),
            ),
        )


async def _ask_cost_limit(
    is_cost_limit_reached: CostLimitCheck, round_number: int
) -> bool:
    try:
        async with asyncio.timeout(COST_LIMIT_CHECK_SECONDS):
            return await is_cost_limit_reached()
    except Exception as error:
        # The rounds before are paid. So a short answer now is better than an
        # error, and better than more costs that nobody checks.
        logger.warning(
            "The cost limit could not be checked, so the model must answer now",
            extra={
                "tool_round_number": round_number,
                "error_type": type(error).__name__,
            },
        )
        return True


async def _ask_model[AnswerType](
    llm_client: LlmClient,
    prompt_step: PromptStep,
    request: LlmRequest,
    read_answer: Callable[[LlmResult, tuple[SuccessfulToolRun, ...]], AnswerType],
    *,
    successful_runs: tuple[SuccessfulToolRun, ...],
    limits: LlmStepLimits,
    recorder: ToolLoopRecorder,
    round_number: int,
) -> LlmClientResult[AnswerType]:
    try:
        client_result = await llm_client.generate_answer(
            prompt_step,
            request,
            lambda llm_result: read_answer(llm_result, successful_runs),
            limits,
        )
    except LlmStepFailedError as error:
        final_error = error
    else:
        # Before the tools run: they can fail, and the calls are paid already.
        await recorder.record_model_calls(
            client_result.calls, round_number=round_number
        )
        return client_result

    # An error while saving must not hide the final error. The recorder has
    # written its log line. After saving, nobody can save the calls again.
    with contextlib.suppress(Exception):
        await recorder.record_model_calls(final_error.calls, round_number=round_number)
        final_error.calls = ()
    raise final_error


@dataclass(kw_only=True)
class _ToolRunner:
    step_tools: StepTools
    scope: ToolScope
    resources: ToolResources
    recorder: ToolLoopRecorder
    end_time: float
    successful_runs: list[SuccessfulToolRun] = field(default_factory=list, repr=False)
    # Each successful run by its tool name and its input as JSON.
    runs_by_call: dict[tuple[str, str], SuccessfulToolRun] = field(
        default_factory=dict, repr=False
    )
    failed_tool_names: set[str] = field(default_factory=set)
    result_characters: int = 0

    async def run_tools(
        self, tool_calls: tuple[LlmToolCall, ...], round_number: int
    ) -> tuple[LlmToolResult, ...]:
        # One after the other: they share one session, and their order is the
        # order of the model.
        run_results = [
            await self._run_one_tool(tool_call, round_number)
            for tool_call in tool_calls[:MAX_TOOL_RUNS_PER_ANSWER]
        ]

        # The model must get a result for each call, also for these.
        refused_count = len(tool_calls) - len(run_results)
        if refused_count:
            logger.warning(
                "The model asked for too many tools in one answer",
                extra={
                    "refused_tool_calls": refused_count,
                    "tool_round_number": round_number,
                },
            )
            run_results += [
                ToolRunResult(output=None, error_code=ToolErrorCode.INVALID_TOOL_INPUT)
            ] * refused_count
            refused_tools = (
                self.step_tools.find_tool(tool_call.tool_name)
                for tool_call in tool_calls[MAX_TOOL_RUNS_PER_ANSWER:]
            )
            self.failed_tool_names |= {
                tool.name for tool in refused_tools if tool is not None
            }

        tool_results = tuple(
            LlmToolResult(
                call_id=tool_call.call_id,
                tool_name=tool_call.tool_name,
                content=run_result.build_text_for_model(),
                is_error=run_result.error_code is not None,
            )
            for tool_call, run_result in zip(tool_calls, run_results, strict=True)
        )
        self.result_characters += sum(
            len(tool_result.content) for tool_result in tool_results
        )
        return tool_results

    async def _run_one_tool(
        self, tool_call: LlmToolCall, round_number: int
    ) -> ToolRunResult:
        clock = asyncio.get_running_loop().time
        start_time = clock()
        # Without time for one more round, nobody could use the result.
        _require_time_for_a_call(self.end_time - start_time)

        # Only a tool of ours can be in `runs_by_call`, never an invented name.
        call_key = (
            tool_call.tool_name,
            json.dumps(dict(tool_call.tool_input), sort_keys=True),
        )
        earlier_run = self.runs_by_call.get(call_key)
        if earlier_run is not None:
            logger.info(
                "The model repeated a tool call",
                extra={
                    "tool_name": earlier_run.tool_name,
                    "tool_round_number": round_number,
                },
            )
            # The model wants this result now, so it is the newest one again.
            self.successful_runs.append(earlier_run)
            return ToolRunResult(output=RepeatedToolCallOutput(), error_code=None)

        tool = self.step_tools.find_tool(tool_call.tool_name)
        if tool is None:
            run_result = ToolRunResult(
                output=None, error_code=ToolErrorCode.UNKNOWN_TOOL
            )
        else:
            run_result = await self._run_known_tool(tool, tool_call, round_number)
        await self.recorder.record_tool_call(
            # Never the name from the model: it can be text of a letter.
            tool_name=None if tool is None else tool.name,
            round_number=round_number,
            error_code=run_result.error_code,
            duration_milliseconds=_count_milliseconds(start_time),
        )
        if tool is not None and run_result.output is None:
            self.failed_tool_names.add(tool.name)
        if tool is not None and run_result.output is not None:
            successful_run = SuccessfulToolRun(
                tool_name=tool.name, output=run_result.output
            )
            self.successful_runs.append(successful_run)
            if not tool.runs_again_when_repeated:
                self.runs_by_call[call_key] = successful_run
        return run_result

    async def _run_known_tool(
        self, tool: AnyToolDefinition, tool_call: LlmToolCall, round_number: int
    ) -> ToolRunResult:
        session = self.resources.database_session
        start_time = asyncio.get_running_loop().time()
        time_limit = asyncio.timeout_at(self.end_time)
        try:
            async with time_limit:
                with allow_only_reading(session):
                    run_result = await run_tool(
                        tool, tool_call.tool_input, self.scope, self.resources
                    )
            await _roll_back(session)
        except Exception as error:
            # A tool can also raise a `TimeoutError` of its own. That one is an
            # unexpected error like every other, and it is never sent to the
            # model.
            is_over_time_limit = time_limit.expired() and isinstance(
                error, TimeoutError
            )
            # Nobody has to act when the time is over or the provider is busy
            # for a moment. Only an `ERROR` line sends an error report.
            is_expected = is_over_time_limit or isinstance(
                error, EmbeddingProviderUnavailableError
            )
            # `llm_tool_calls` has no code for this case, so this line is all
            # that is left. It has no error text and no traceback.
            logger.log(
                logging.WARNING if is_expected else logging.ERROR,
                "A tool of the tool-calling loop failed",
                extra={
                    "tool_name": tool.name,
                    "tool_round_number": round_number,
                    "duration_milliseconds": _count_milliseconds(start_time),
                    "error_type": type(error).__name__,
                },
            )
            await _roll_back(session)
            if not is_over_time_limit:
                raise
        else:
            return run_result
        # Raised here and not in the `except`, so no first error is behind it.
        raise LlmStepUnavailableError(())


async def _roll_back(session: AsyncSession) -> None:
    discard_after_commit_callbacks(session)
    await session.rollback()


def _require_time_for_a_call(seconds_left: float) -> None:
    # Not temporary: a task that starts again would pay for a whole loop again.
    if seconds_left < MIN_SECONDS_FOR_A_CALL:
        raise LlmStepUnavailableError(())


def _count_milliseconds(start_time: float) -> int:
    return round((asyncio.get_running_loop().time() - start_time) * 1000)


def _give_each_call_its_own_id(
    tool_calls: tuple[LlmToolCall, ...], used_call_ids: set[str]
) -> tuple[LlmToolCall, ...]:
    # A request refuses the same id twice, so a model that repeats an id could
    # crash the loop.
    own_calls = []
    for tool_call in tool_calls:
        if tool_call.call_id in used_call_ids:
            tool_call = replace(tool_call, call_id=f"call_{uuid4().hex}")
        used_call_ids.add(tool_call.call_id)
        own_calls.append(tool_call)
    return tuple(own_calls)
