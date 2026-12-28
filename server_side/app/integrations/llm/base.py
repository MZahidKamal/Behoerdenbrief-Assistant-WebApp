"""The provider-independent interface for LLM requests and results.

An LLM (large language model) reads a text and writes an answer. One call has
three main parts:

- The system prompt: our fixed instructions for one step.
- The messages: the data that the model works on, for example a letter.
- The settings: how freely the model writes, and how long the answer may be.

Models count text in tokens. A token is a short piece of a word. We pay for
the tokens that the model reads and for the tokens that it writes.

A model can also ask for a tool. It never runs the tool itself; our code does:

1. The request has the tool definitions and one user message.
2. The model answers with tool calls: "run this tool with this input".
3. Our code runs the tools. The next request has the same user message, then
   the tool calls of the model, then our tool results in the same order.
4. The model asks for more tools, or it writes its final answer.

Every provider (`providers/`) has the method of `LlmProvider`. No error type
of a provider leaves its file (RULES §7). Error messages and log lines never
hold a prompt, an answer or the error text of the provider (RULES §8).

The texts and images hold letter content, so `repr` hides them. The same is
true for everything that the model writes in a tool call. A printed object can
end up in a log line or in an error report (SECURITY §15).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import zip_longest
from typing import Final, Protocol, runtime_checkable

from app.core.exceptions import TemporaryError

# Our steps use values from 0.1 to 0.4 (RAG §7.3). Some models accept no
# temperature at all; for them the provider must leave the value out.
MIN_TEMPERATURE: Final = 0.0
MAX_TEMPERATURE: Final = 1.0


class LlmImageType(StrEnum):
    """The image types that a request can hold (SECURITY §8)."""

    JPEG = "image/jpeg"
    PNG = "image/png"


class LlmAnswerEndReason(StrEnum):
    """Why the model stopped writing."""

    # The model finished its answer.
    COMPLETE = "complete"
    # The answer reached `max_output_tokens`, so its end is missing.
    OUTPUT_LIMIT_REACHED = "output_limit_reached"
    # The provider or the model did not want to answer this content.
    REFUSED = "refused"
    # The model waits for the results of its tool calls.
    TOOL_CALLS_REQUESTED = "tool_calls_requested"
    # Nobody can use the answer: it is empty or broken, or the provider gave a
    # reason that we do not know.
    UNUSABLE = "unusable"


class LlmThinkingEffort(StrEnum):
    """How much a model may think before it answers.

    The thinking is hidden, but we pay for it. The names are our own: every
    provider translates them into its own setting.
    """

    LOW = "low"
    MEDIUM = "medium"


class LlmProviderError(Exception):
    """The base of every error that an LLM provider raises.

    Attributes:
        is_free: Whether the provider surely charges nothing for the failed
            call. Without a clear statement of the provider it is `False`.
    """

    def __init__(self, message: str = "", *, is_free: bool = False) -> None:
        """Create the error.

        Args:
            message: What happened, without one word of the provider.
            is_free: Whether the call surely cost nothing.
        """
        super().__init__(message)
        self.is_free = is_free


class LlmProviderUnavailableError(LlmProviderError, TemporaryError):
    """The provider cannot be reached, is too slow, fails or is too busy.

    Network problems, timeouts, 5xx answers and 429. The same request can
    work a moment later.
    """


class LlmRequestRefusedError(LlmProviderError):
    """The provider does not accept the request itself.

    A wrong key, an unknown model or an invalid request. The same request
    would be refused again, so it is not temporary.
    """


@dataclass(frozen=True, kw_only=True)
class LlmTextPart:
    """A text inside a message.

    Attributes:
        text: The text for the model.
    """

    text: str = field(repr=False)


@dataclass(frozen=True, kw_only=True)
class LlmImagePart:
    """An image inside a message, for example one page of a letter.

    Attributes:
        image_type: The type of the image.
        image_content: The bytes of the image file.
    """

    image_type: LlmImageType
    image_content: bytes = field(repr=False)

    def __post_init__(self) -> None:
        # A plain text from outside can pass the type check, so check it here.
        if self.image_type not in LlmImageType:
            raise ValueError("The image must be a JPEG or PNG image.")


@dataclass(frozen=True, kw_only=True)
class LlmUserMessage:
    """What our code sends to the model.

    Attributes:
        parts: Texts and images. The model reads them in this order, so the
            pages of a letter stay in the right order.
    """

    parts: tuple[LlmTextPart | LlmImagePart, ...]

    def __post_init__(self) -> None:
        if not self.parts:
            raise ValueError("A user message needs at least one part.")


@dataclass(frozen=True, kw_only=True)
class LlmToolDefinition:
    """What the model knows about a tool.

    Attributes:
        name: The name that the model uses to ask for the tool.
        description: What the tool does. The model reads it to decide when it
            needs the tool.
        input_json_schema: The form of the input as a JSON schema.
    """

    name: str
    description: str
    input_json_schema: Mapping[str, object]


@dataclass(frozen=True, kw_only=True)
class LlmToolCall:
    """The wish of the model to run one tool.

    All values come from the model and can hold text of a letter, so `repr`
    hides them.

    Attributes:
        call_id: Connects the call with its result. It is unique in a request.
        tool_name: The tool that the model wants. It can be an invented name.
        tool_input: The input that the model wrote. Nobody has checked it yet.
        provider_signature: Some models sign a call and want the signature back
            with it in the next request. Our code never reads it.
        signed_by: The provider and the model that signed the call. `LlmClient`
            sets it, and it never sends a signature to another model.
    """

    call_id: str = field(repr=False)
    tool_name: str = field(repr=False)
    tool_input: Mapping[str, object] = field(repr=False)
    provider_signature: bytes | None = field(default=None, repr=False)
    signed_by: str | None = field(default=None, repr=False)


@dataclass(frozen=True, kw_only=True)
class LlmToolResult:
    """The result of one tool call, for the model.

    The id and the name are copies from the call, so `repr` hides them too.

    Attributes:
        call_id: The id of the call that this result belongs to.
        tool_name: The name from the same call.
        content: The result as text. The model must read it as data.
        is_error: Whether the tool could not do its work.
    """

    call_id: str = field(repr=False)
    tool_name: str = field(repr=False)
    content: str = field(repr=False)
    is_error: bool


@dataclass(frozen=True, kw_only=True)
class LlmAssistantMessage:
    """An earlier answer of the model in which it asked for tools.

    Attributes:
        text: What the model wrote next to its calls. It is often empty.
        tool_calls: The calls in the order of the model.
    """

    text: str = field(repr=False)
    tool_calls: tuple[LlmToolCall, ...]

    def __post_init__(self) -> None:
        if not self.tool_calls:
            raise ValueError("An assistant message needs at least one tool call.")


@dataclass(frozen=True, kw_only=True)
class LlmToolResultsMessage:
    """Our answer to one assistant message.

    Attributes:
        tool_results: One result for each call, in the order of the calls.
    """

    tool_results: tuple[LlmToolResult, ...]


type LlmMessage = LlmUserMessage | LlmAssistantMessage | LlmToolResultsMessage


@dataclass(frozen=True, kw_only=True)
class LlmRequest:
    """One call of a model, without the name of the model.

    The name is not here, so the same request can go to the fallback model.

    Attributes:
        system_prompt: Our fixed instructions, from a prompt file (RAG §7.1).
        messages: First exactly one user message. After it come only pairs: an
            assistant message with tool calls, then the results of these calls.
        answer_json_schema: The form of the answer as a JSON schema; `None`
            for a free text.
        temperature: How freely the model chooses its words, from 0 to 1. Low
            values give nearly the same answer each time.
        max_output_tokens: The largest number of tokens that the model may
            write, its hidden thinking included. It limits the cost.
        thinking_effort: How much the model may think before it answers.
        tools: The tools of the step. They stay in the request in the last
            round, because the earlier calls name them.
        tool_calls_allowed: Whether the model may ask for a tool now. `False`
            in the last round: the model must answer.
    """

    system_prompt: str = field(repr=False)
    messages: tuple[LlmMessage, ...]
    answer_json_schema: Mapping[str, object] | None
    temperature: float
    max_output_tokens: int
    thinking_effort: LlmThinkingEffort = LlmThinkingEffort.LOW
    tools: tuple[LlmToolDefinition, ...] = ()
    tool_calls_allowed: bool = False

    def __post_init__(self) -> None:
        _check_messages(self.messages)
        # Written this way, the check also refuses "not a number".
        if not MIN_TEMPERATURE <= self.temperature <= MAX_TEMPERATURE:
            raise ValueError("The temperature must be from 0 to 1.")
        if self.max_output_tokens < 1:
            raise ValueError("The largest number of output tokens must be at least 1.")

        # With one name twice, nobody knows which tool the model wants.
        tool_names = [tool.name for tool in self.tools]
        if len(tool_names) != len(set(tool_names)):
            raise ValueError("Each tool name can be used only once in a request.")
        if self.tool_calls_allowed and not self.tools:
            raise ValueError("Tool calls are allowed only with tools.")
        if len(self.messages) > 1 and not self.tools:
            raise ValueError("A request with tool messages needs tools.")


def _check_messages(messages: tuple[LlmMessage, ...]) -> None:
    # The error texts never repeat a value: ids and names come from the model.
    user_message_count = sum(isinstance(item, LlmUserMessage) for item in messages)
    if user_message_count != 1 or not isinstance(messages[0], LlmUserMessage):
        raise ValueError("A request needs exactly one user message, as the first one.")

    # Walk through the other messages in steps of two. `None` stands for the
    # missing results of the last calls.
    used_call_ids: list[str] = []
    for calls_message, results_message in zip_longest(messages[1::2], messages[2::2]):
        if not isinstance(calls_message, LlmAssistantMessage) or not isinstance(
            results_message, LlmToolResultsMessage
        ):
            raise ValueError(
                "After the user message come only pairs of tool calls and tool results."
            )

        # A result under a wrong call would be a wrong fact for the model.
        expected_results = [
            (tool_call.call_id, tool_call.tool_name)
            for tool_call in calls_message.tool_calls
        ]
        given_results = [
            (tool_result.call_id, tool_result.tool_name)
            for tool_result in results_message.tool_results
        ]
        if given_results != expected_results:
            raise ValueError("The tool results must fit the tool calls before them.")
        used_call_ids.extend(call_id for call_id, _ in expected_results)

    if len(used_call_ids) != len(set(used_call_ids)):
        raise ValueError("Each call id can be used only once in a request.")


@dataclass(frozen=True, kw_only=True)
class LlmResult:
    """The answer of a model.

    An answer that is not complete is also a result and no error. It cost
    money, so the caller must be able to record its tokens.

    Attributes:
        text: What the model wrote. It can be empty or cut off when
            `end_reason` is not `COMPLETE`.
        input_tokens: The tokens that the model read.
        output_tokens: The tokens that the model wrote. They include the
            tokens of its hidden thinking, because we pay for them too.
        end_reason: Why the model stopped writing.
        tool_calls: The tools that the model asks for. Filled exactly when
            `end_reason` is `TOOL_CALLS_REQUESTED`. A provider never returns a
            call that the output limit cut off: its input could be half.
        token_counts_complete: `False` when the provider left out a count or
            its counts do not fit together. Then the real number can be higher
            than the two counts here, and a missing count is 0.
    """

    text: str = field(repr=False)
    input_tokens: int
    output_tokens: int
    end_reason: LlmAnswerEndReason
    tool_calls: tuple[LlmToolCall, ...] = ()
    token_counts_complete: bool = True

    def __post_init__(self) -> None:
        tool_calls_expected = self.end_reason == LlmAnswerEndReason.TOOL_CALLS_REQUESTED
        if bool(self.tool_calls) != tool_calls_expected:
            raise ValueError(
                "A result has tool calls exactly with the end reason for tool calls."
            )


@runtime_checkable
class LlmProvider(Protocol):
    """What the backend needs from an LLM provider."""

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        """Send one request to a model and wait for its answer.

        Args:
            request: The instructions, the data and the settings.
            model_name: The model of this provider that must answer.

        Returns:
            The answer with its token counts, also when it is not complete.

        Raises:
            LlmProviderUnavailableError: The provider cannot answer now.
            LlmRequestRefusedError: The provider does not accept the request.
        """
        ...
