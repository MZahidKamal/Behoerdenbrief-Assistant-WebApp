"""A scripted model and a recorder in memory for the tool-calling loop (T-165).

The model, the recorder, the session and a test's own tools can write into one
list of events. So a test sees the order of everything that happened.
"""

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmProviderError,
    LlmRequest,
    LlmResult,
    LlmToolCall,
)
from app.integrations.llm.call_results import LlmCallUsage
from app.integrations.llm.client import LlmClient, LlmModels
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.tool_calling import (
    CostLimitCheck,
    SuccessfulToolRun,
    ToolLoopRecorder,
    ToolLoopResult,
    run_tool_calling_loop,
)
from app.integrations.llm.tools import (
    StepTools,
    ToolErrorCode,
    ToolResources,
    ToolScope,
)
from tests.support.dummy_tools import create_resources, create_scope
from tests.support.llm_tool_messages import create_tool_call, create_tool_request

MAIN_MODEL = "main-model"
FALLBACK_MODEL = "fallback-model"

type LoopEvent = tuple[object, ...]


@dataclass(frozen=True, kw_only=True)
class ModelStep:
    """What one call of the scripted model does.

    Attributes:
        ending: The answer or the error; `None` for a call that never ends.
        seconds: How long the call takes.
        while_working: What happens elsewhere before the call ends, for example
            a change of the database by somebody else.
    """

    ending: LlmResult | LlmProviderError | None
    seconds: float = 0.0
    while_working: Callable[[], Awaitable[None]] | None = None


def ask_for_tools(*tool_calls: LlmToolCall, seconds: float = 0.0) -> ModelStep:
    """Build a model call that asks for tools.

    Args:
        *tool_calls: The calls; none for one good call of `look_up_topic`.
        seconds: How long the model call takes.

    Returns:
        The step.
    """
    return ModelStep(
        ending=LlmResult(
            text="",
            input_tokens=100,
            output_tokens=10,
            end_reason=LlmAnswerEndReason.TOOL_CALLS_REQUESTED,
            tool_calls=tool_calls or (create_tool_call(),),
        ),
        seconds=seconds,
    )


def give_answer(text: str = "Invented answer") -> ModelStep:
    """Build a model call that gives a final answer.

    Args:
        text: The text of the answer.

    Returns:
        The step.
    """
    return ModelStep(
        ending=LlmResult(
            text=text,
            input_tokens=200,
            output_tokens=20,
            end_reason=LlmAnswerEndReason.COMPLETE,
        )
    )


class ScriptedModel:
    """A provider that follows a list of steps, for the main and fallback model.

    Attributes:
        requests: Every request in its order.
        model_names: The model of each request.
        start_times: The time of the event loop at the start of each call.
    """

    def __init__(
        self, steps: Iterable[ModelStep], events: list[LoopEvent] | None = None
    ) -> None:
        """Create the provider.

        Args:
            steps: One step for each call. One call more fails the test.
            events: The list that gets an event for each call.
        """
        self._steps = deque(steps)
        self._events = events
        self.requests: list[LlmRequest] = []
        self.model_names: list[str] = []
        self.start_times: list[float] = []

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        """Do the next step of the list.

        Args:
            request: The request of the loop.
            model_name: The model that is asked.

        Returns:
            The answer of the step.

        Raises:
            AssertionError: The list has no step left.
            LlmProviderError: The step is this error.
        """
        self.requests.append(request)
        self.model_names.append(model_name)
        self.start_times.append(asyncio.get_running_loop().time())
        if self._events is not None:
            self._events.append(("model", model_name))
        assert self._steps, "The loop made one model call too many."
        step = self._steps.popleft()
        await asyncio.sleep(step.seconds)
        if step.while_working is not None:
            await step.while_working()
        if step.ending is None:
            await asyncio.Event().wait()
        assert step.ending is not None
        if isinstance(step.ending, LlmProviderError):
            raise step.ending
        return step.ending

    @property
    def unused_step_count(self) -> int:
        """How many steps nobody has asked for."""
        return len(self._steps)


@dataclass(kw_only=True)
class RecorderInMemory:
    """Keeps what the loop saves.

    Attributes:
        events: The list for the events `model_saved` and `tool_saved`.
        model_calls: The round and the numbers of each model call.
        tool_calls: The name, the round, the code and the time of each tool.
        error: An error that every save raises instead.
    """

    events: list[LoopEvent] = field(default_factory=list)
    model_calls: list[tuple[int, LlmCallUsage]] = field(default_factory=list)
    tool_calls: list[tuple[str | None, int, ToolErrorCode | None, int]] = field(
        default_factory=list
    )
    error: Exception | None = None

    async def record_model_calls(
        self, calls: tuple[LlmCallUsage, ...], *, round_number: int
    ) -> None:
        """Keep the model calls of a round."""
        if self.error is not None:
            raise self.error
        self.events.append(("model_saved", round_number, len(calls)))
        self.model_calls += [(round_number, call) for call in calls]

    async def record_tool_call(
        self,
        *,
        tool_name: str | None,
        round_number: int,
        error_code: ToolErrorCode | None,
        duration_milliseconds: int,
    ) -> None:
        """Keep one tool call."""
        if self.error is not None:
            raise self.error
        self.events.append(("tool_saved", tool_name))
        self.tool_calls.append(
            (tool_name, round_number, error_code, duration_milliseconds)
        )


class WatchedSession(AsyncSession):
    """A session without a database that writes down each commit and rollback."""

    def __init__(self, events: list[LoopEvent]) -> None:
        """Create the session.

        Args:
            events: The list that gets the events.
        """
        super().__init__()
        self._events = events

    async def commit(self) -> None:
        """Write down the commit."""
        self._events.append(("commit",))

    async def rollback(self) -> None:
        """Write down the rollback."""
        self._events.append(("rollback",))


def create_loop_client(
    model: ScriptedModel, *, has_fallback: bool = True, timeout_seconds: float = 180.0
) -> LlmClient:
    """Create the real client with the scripted model behind both names.

    Args:
        model: Answers every call.
        has_fallback: Whether there is a fallback model.
        timeout_seconds: The limit of one call.

    Returns:
        The client.
    """

    def build_models(provider_name: str, model_name: str) -> LlmModels:
        return LlmModels(
            provider=model,
            provider_name=provider_name,
            vision_model_name="vision-model",
            text_model_name=model_name,
        )

    return LlmClient(
        primary=build_models("main", MAIN_MODEL),
        fallback=build_models("fallback", FALLBACK_MODEL) if has_fallback else None,
        timeout_seconds=timeout_seconds,
    )


def read_text(llm_result: LlmResult, _tool_runs: tuple[SuccessfulToolRun, ...]) -> str:
    """Accept every final answer.

    Args:
        llm_result: The answer of the model.

    Returns:
        Its text.
    """
    return llm_result.text


async def run_loop(
    client: LlmClient,
    step_tools: StepTools,
    recorder: ToolLoopRecorder,
    *,
    read_answer: Callable[[LlmResult, tuple[SuccessfulToolRun, ...]], str] = read_text,
    scope: ToolScope | None = None,
    resources: ToolResources | None = None,
    request: LlmRequest | None = None,
    max_tool_rounds: int = 5,
    is_cost_limit_reached: CostLimitCheck | None = None,
) -> ToolLoopResult[str]:
    """Run the loop of an invented chat answer.

    Args:
        client: Makes the model calls.
        step_tools: The tools of the step.
        recorder: Gets everything that the loop saves.
        read_answer: Checks the final answer.
        scope: For whom the tools work; `None` for an invented user.
        resources: With what they work; `None` for fakes.
        request: The first request; `None` for an invented one.
        max_tool_rounds: The rounds with tools.
        is_cost_limit_reached: Tells whether the money is used up.

    Returns:
        The result of the loop.
    """
    return await run_tool_calling_loop(
        client,
        PromptStep.REPLY_CHAT_ANSWER,
        request or create_tool_request(tools=(), tool_calls_allowed=False),
        read_answer,
        step_tools=step_tools,
        scope=scope or create_scope(),
        resources=resources or create_resources(),
        recorder=recorder,
        max_tool_rounds=max_tool_rounds,
        is_cost_limit_reached=is_cost_limit_reached,
    )
