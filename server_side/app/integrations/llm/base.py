"""The provider-independent interface for LLM requests and results.

An LLM (large language model) reads a text and writes an answer. One call has
three main parts:

- The system prompt: our fixed instructions for one step.
- The messages: the data that the model works on, for example a letter.
- The settings: how freely the model writes, and how long the answer may be.

Models count text in tokens. A token is a short piece of a word. We pay for
the tokens that the model reads and for the tokens that it writes.

Every provider (`providers/`) has the method of `LlmProvider`. No error type
of a provider leaves its file (RULES §7). Error messages and log lines never
hold a prompt, an answer or the error text of the provider (RULES §8).

The texts and images hold letter content, so `repr` hides them. A printed
object can end up in a log line or in an error report (SECURITY §15).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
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


class LlmProviderError(Exception):
    """The base of every error that an LLM provider raises."""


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
class LlmRequest:
    """One call of a model, without the name of the model.

    The name is not here, so the same request can go to the fallback model.

    Attributes:
        system_prompt: Our fixed instructions, from a prompt file (RAG §7.1).
        messages: Exactly one user message for now. It is a tuple, because
            tool requests and tool results come after it later.
        answer_json_schema: The form of the answer as a JSON schema; `None`
            for a free text.
        temperature: How freely the model chooses its words, from 0 to 1. Low
            values give nearly the same answer each time.
        max_output_tokens: The largest number of tokens that the model may
            write. It limits the cost.
    """

    system_prompt: str = field(repr=False)
    messages: tuple[LlmUserMessage, ...]
    answer_json_schema: Mapping[str, object] | None
    temperature: float
    max_output_tokens: int

    def __post_init__(self) -> None:
        if len(self.messages) != 1:
            raise ValueError("A request needs exactly one user message.")
        # Written this way, the check also refuses "not a number".
        if not MIN_TEMPERATURE <= self.temperature <= MAX_TEMPERATURE:
            raise ValueError("The temperature must be from 0 to 1.")
        if self.max_output_tokens < 1:
            raise ValueError("The largest number of output tokens must be at least 1.")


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
    """

    text: str = field(repr=False)
    input_tokens: int
    output_tokens: int
    end_reason: LlmAnswerEndReason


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
