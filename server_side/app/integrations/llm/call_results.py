"""How a step with a model ends, and what each of its calls has cost.

One step can need up to three calls (`client.py`). A call that failed can cost
money too. So the list of the calls is a part of the result and of the final
error, and the caller records each one, also a free one (RULES §6).

No error here holds a text of a letter, a prompt, an answer or a provider. The
errors have no first error behind them either, because a log line would show it
(RULES §8).
"""

from dataclasses import dataclass, field
from typing import ClassVar

from app.core.exceptions import TemporaryError
from app.integrations.llm.answers import LlmAnswerProblem
from app.integrations.llm.base import LlmResult


@dataclass(frozen=True, kw_only=True)
class LlmCallUsage:
    """One call that was started, as `token_usages` needs it.

    Attributes:
        provider_name: The provider that was asked.
        model_name: The model that was asked.
        used_fallback: Whether it was the fallback model.
        input_tokens: The tokens that the model read.
        output_tokens: The tokens that the model wrote.
        token_counts_complete: `False` when a count is missing. Then nobody
            knows what the call cost. A call without an answer is complete, with
            0 tokens, only when the provider surely charges nothing for it.
    """

    provider_name: str
    model_name: str
    used_fallback: bool
    input_tokens: int
    output_tokens: int
    token_counts_complete: bool


@dataclass(frozen=True, kw_only=True)
class LlmClientResult[AnswerType]:
    """The good end of a step.

    Attributes:
        answer: The checked answer. `None` when the model asks for tools: that
            is no final answer, so nobody has checked it.
        llm_result: What the model wrote, for the next round of the tools.
        calls: Every call of the step in its order. The last one gave the
            answer.
    """

    answer: AnswerType | None = field(repr=False)
    llm_result: LlmResult
    calls: tuple[LlmCallUsage, ...]


class LlmStepFailedError(Exception):
    """The base of the final errors: no model gave an answer that we can use.

    Attributes:
        code: The error code that failed background work stores.
        calls: Every call of the step in its order, so its cost can be saved.
    """

    code: ClassVar[str]

    def __init__(self, message: str, calls: tuple[LlmCallUsage, ...]) -> None:
        super().__init__(message)
        self.calls = calls


class LlmStepAnswerInvalidError(LlmStepFailedError):
    """The last call gave an answer, but nobody can use it.

    It is not temporary: a background task must not pay for all calls again.

    Attributes:
        problem: Why the last answer was refused, without any text of it.
    """

    code = "invalid_llm_output"

    def __init__(
        self, problem: LlmAnswerProblem, calls: tuple[LlmCallUsage, ...]
    ) -> None:
        super().__init__(
            f"No model gave an answer that can be used: {problem.value}.", calls
        )
        self.problem = problem


class LlmStepUnavailableError(LlmStepFailedError):
    """The last call gave no answer.

    This class itself means that no call failed in a temporary way, for example
    because the key is wrong. The same step would fail again.
    """

    code = "llm_unavailable"

    def __init__(self, calls: tuple[LlmCallUsage, ...]) -> None:
        super().__init__("No model could answer.", calls)


class TemporaryLlmStepUnavailableError(LlmStepUnavailableError, TemporaryError):
    """The same, but at least one model was only busy, too slow or not reached.

    A background task runs its work again later.
    """
