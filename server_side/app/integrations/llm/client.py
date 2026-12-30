"""The one entry point to the AI models: choose, limit, try again, count.

Only services call this client (RULES §7). It does four things:

1. It chooses the model for a step: one model reads the pages of a letter,
   another one does all steps with text (RAG §11).
2. It stops a call that takes too long, and all calls of a step together, so a
   slow provider never blocks a worker.
3. It decides what follows a failure (RAG §8.1): a second try, the fallback
   model or the end. A step never makes more than three calls.
4. It returns every call with its tokens, because we pay for each one.

The check of the answer belongs to a try. So the caller gives the function that
reads the answer of its step.

A mistake in our own code and a cancelled task go through at once. The calls
before them are then lost for the cost list.
"""

import asyncio
import logging
import math
import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import partial
from types import MappingProxyType
from typing import Final

from app.core.config import InvalidSettingsError, Settings
from app.integrations.google_cloud import (
    get_google_cloud_client,
    read_google_cloud_access,
)
from app.integrations.llm.answers import LlmAnswerInvalidError, LlmAnswerProblem
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmAssistantMessage,
    LlmMessage,
    LlmProvider,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmRequestRefusedError,
    LlmResult,
    LlmToolCall,
)
from app.integrations.llm.call_results import (
    LlmCallUsage,
    LlmClientResult,
    LlmStepAnswerInvalidError,
    LlmStepUnavailableError,
    TemporaryLlmStepUnavailableError,
)
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.providers.fake import FakeLlmProvider
from app.integrations.llm.providers.vertex_gemini import VertexGeminiLlmProvider


class LlmModelPurpose(StrEnum):
    """What a model is for. Each purpose has its own setting."""

    # `LLM_MODEL_VISION`: reads images.
    VISION = "vision"
    # `LLM_MODEL_TEXT`: works only with text.
    TEXT = "text"


# Every step has its own line. So a new step gets a model only by a decision,
# and a test fails when its line is missing. `None` means that the step makes
# no model call: the app of the user runs that prompt (RAG §7.10).
MODEL_PURPOSE_BY_PROMPT_STEP: Final[Mapping[PromptStep, LlmModelPurpose | None]] = (
    MappingProxyType(
        {
            PromptStep.LETTER_READING: LlmModelPurpose.VISION,
            PromptStep.TRANSLATION: LlmModelPurpose.TEXT,
            PromptStep.AUTHORITY_RECOGNITION: LlmModelPurpose.TEXT,
            PromptStep.EXPLANATION: LlmModelPurpose.TEXT,
            PromptStep.REPLY_PREVIEW: LlmModelPurpose.TEXT,
            PromptStep.REPLY_CHAT_ANSWER: LlmModelPurpose.TEXT,
            PromptStep.EXPLANATION_CHAT: LlmModelPurpose.TEXT,
            PromptStep.GERMAN_LETTER: LlmModelPurpose.TEXT,
            PromptStep.MCP_EXPLAIN_OFFICIAL_TOPIC: None,
        }
    )
)


# All calls of a step together get this many times the limit of one call.
WHOLE_TIME_LIMIT_FACTOR: Final = 2
# With less time, a call would probably be paid and then stopped.
MIN_SECONDS_FOR_A_CALL: Final = 30.0
# A busy provider needs a moment, from the first to the second number of
# seconds. The random part separates steps that have failed together.
RETRY_PAUSE_SECONDS: Final = (1.0, 2.0)

logger = logging.getLogger(__name__)


class LlmCallFailure(StrEnum):
    """Why one call gave nothing that we can use. The value is for log lines."""

    # Busy, broken or not reached. The same call can work a moment later.
    UNAVAILABLE = "unavailable"
    TIME_LIMIT = "time_limit"
    # A wrong key, an unknown model or an invalid request.
    REQUEST_REFUSED = "request_refused"
    # The model did not want to answer, or it reached the output limit. The
    # same model would do it again.
    ANSWER_STOPPED = "answer_stopped"
    # The answer is broken, or the check of the step refused it.
    ANSWER_INVALID = "answer_invalid"


# After every other failure, the same model would fail again or cost too much
# time. Then only another model helps (RAG §8.1).
FAILURES_WITH_SECOND_TRY: Final = frozenset(
    {LlmCallFailure.UNAVAILABLE, LlmCallFailure.ANSWER_INVALID}
)
TEMPORARY_FAILURES: Final = frozenset(
    {LlmCallFailure.UNAVAILABLE, LlmCallFailure.TIME_LIMIT}
)
STOPPED_END_REASONS: Final = frozenset(
    {LlmAnswerEndReason.REFUSED, LlmAnswerEndReason.OUTPUT_LIMIT_REACHED}
)


@dataclass(frozen=True, kw_only=True)
class LlmModels:
    """A provider and its two models: the primary ones or the fallback.

    Attributes:
        provider: Makes the calls.
        provider_name: Its name in the settings, for `token_usages`.
        vision_model_name: The model that reads images.
        text_model_name: The model for text.
    """

    provider: LlmProvider
    provider_name: str
    vision_model_name: str
    text_model_name: str


@dataclass(frozen=True, kw_only=True)
class LlmStepLimits:
    """Tighter limits for one step.

    The rounds of a tool-calling loop share their time and their failures
    (MEMORY D-343). A single step only needs `max_seconds`, when its task must
    know the longest time before. The default values change nothing.

    Attributes:
        max_seconds: How long all calls of the step may take together. The
            limit of the client holds too, so the smaller one counts.
        forgiven_failures: After how many failed calls the step may still make
            another one.
        uses_only_fallback: Ask only the fallback model, with at most one
            second try. The primary model is not asked.
    """

    max_seconds: float = math.inf
    forgiven_failures: int = 2
    uses_only_fallback: bool = False


NO_EXTRA_LIMITS: Final = LlmStepLimits()


@dataclass(frozen=True, kw_only=True)
class _ChosenModel:
    provider: LlmProvider
    provider_name: str
    model_name: str
    is_fallback: bool

    @property
    def signer_name(self) -> str:
        return f"{self.provider_name}/{self.model_name}"


@dataclass(frozen=True, kw_only=True)
class _GoodCall[AnswerType]:
    usage: LlmCallUsage
    llm_result: LlmResult
    answer: AnswerType | None


@dataclass(frozen=True, kw_only=True)
class _FailedCall:
    # The problem exists exactly when the model gave an answer.
    usage: LlmCallUsage
    failure: LlmCallFailure
    problem: LlmAnswerProblem | None = None


class LlmClient:
    """Sends the request of one step to the right model."""

    def __init__(
        self, *, primary: LlmModels, fallback: LlmModels | None, timeout_seconds: float
    ) -> None:
        """Create the client.

        Args:
            primary: The models that are asked first.
            fallback: The models for the last try, or `None` without a fallback.
            timeout_seconds: How long one call may take. All calls of a step
                together may take twice as long.
        """
        self._primary = primary
        self._fallback = fallback
        self._timeout_seconds = timeout_seconds

    async def generate_answer[AnswerType](
        self,
        prompt_step: PromptStep,
        request: LlmRequest,
        read_answer: Callable[[LlmResult], AnswerType],
        limits: LlmStepLimits = NO_EXTRA_LIMITS,
    ) -> LlmClientResult[AnswerType]:
        """Get the checked answer of a step, with at most three paid calls.

        The first model gets one call and at most one second try, then the
        fallback model gets one call (RAG §8.1). An answer with tool calls ends
        the step without the check, because it is no final answer.

        Args:
            prompt_step: The step that needs the answer. It decides the model.
            request: The instructions, the data and the settings.
            read_answer: Reads and checks the answer. It runs in a thread,
                because it can take seconds. It raises `LlmAnswerInvalidError`
                for an answer that the step cannot use.
            limits: What a tool-calling loop allows this round, or a fixed
                longest time for a step in a background task.

        Returns:
            The checked answer and every call that was made for it.

        Raises:
            LlmStepAnswerInvalidError: The last call gave an unusable answer.
            LlmStepUnavailableError: The last call gave no answer. It is a
                `TemporaryLlmStepUnavailableError` when a later run can work.
            ValueError: The step makes no model call, or only the fallback may
                answer and there is none.
        """
        chosen_models = self._choose_models(
            prompt_step, uses_only_fallback=limits.uses_only_fallback
        )
        # The clock of the loop never goes back, and `asyncio.timeout` uses it too.
        clock = asyncio.get_running_loop().time
        end_time = clock() + min(
            WHOLE_TIME_LIMIT_FACTOR * self._timeout_seconds, limits.max_seconds
        )

        failed_calls: list[_FailedCall] = []
        previous_model: _ChosenModel | None = None
        for chosen_model in chosen_models:
            if len(failed_calls) > limits.forgiven_failures:
                break
            is_second_try = chosen_model is previous_model
            previous_model = chosen_model
            pause_seconds = 0.0
            if is_second_try:
                if failed_calls[-1].failure not in FAILURES_WITH_SECOND_TRY:
                    continue
                if failed_calls[-1].failure == LlmCallFailure.UNAVAILABLE:
                    pause_seconds = random.uniform(*RETRY_PAUSE_SECONDS)  # noqa: S311
            # The first call always starts, also with a very small limit in the
            # settings. The fallback has no pause, so it can still have time.
            seconds_left = end_time - clock() - pause_seconds
            if failed_calls and seconds_left < MIN_SECONDS_FOR_A_CALL:
                continue

            await asyncio.sleep(pause_seconds)
            call = await _make_call(
                chosen_model,
                request,
                read_answer,
                time_limit_seconds=min(self._timeout_seconds, end_time - clock()),
            )
            if isinstance(call, _GoodCall):
                return LlmClientResult(
                    answer=call.answer,
                    llm_result=call.llm_result,
                    calls=(*(failed.usage for failed in failed_calls), call.usage),
                )
            _log_failed_call(prompt_step, call)
            failed_calls.append(call)

        # Raised here and not in an `except`, so no first error is behind it.
        usages = tuple(failed.usage for failed in failed_calls)
        if failed_calls[-1].problem is not None:
            raise LlmStepAnswerInvalidError(failed_calls[-1].problem, usages)
        if any(failed.failure in TEMPORARY_FAILURES for failed in failed_calls):
            raise TemporaryLlmStepUnavailableError(usages)
        raise LlmStepUnavailableError(usages)

    async def send_single_request(
        self, prompt_step: PromptStep, request: LlmRequest
    ) -> LlmResult:
        """Make exactly one call of the first model, without a check.

        Only for the scripts that count their own money: they must know the
        number of calls before. A step of the app uses `generate_answer`.

        Args:
            prompt_step: The step that needs the answer. It decides the model.
            request: The instructions, the data and the settings.

        Returns:
            The answer, also when it is not complete.

        Raises:
            LlmProviderUnavailableError: The provider cannot answer now, or
                the call was longer than the time limit.
            LlmRequestRefusedError: The provider does not accept the request.
            ValueError: The step makes no model call.
        """
        first_model = self._choose_models(prompt_step)[0]
        try:
            return await _send_request(first_model, request, self._timeout_seconds)
        except TimeoutError:
            # `from None`: the first error can come from deep inside a
            # provider, so its text must not reach a log line (RULES §8).
            raise LlmProviderUnavailableError(
                "The LLM call was longer than its time limit."
            ) from None

    def _choose_models(
        self, prompt_step: PromptStep, *, uses_only_fallback: bool = False
    ) -> tuple[_ChosenModel, ...]:
        # The whole order of the calls. A call can be left out, but never added.
        model_purpose = MODEL_PURPOSE_BY_PROMPT_STEP[prompt_step]
        if model_purpose is None:
            raise ValueError(f"The step {prompt_step} makes no model call.")
        primary = _choose_model(self._primary, model_purpose, is_fallback=False)
        if self._fallback is None:
            if uses_only_fallback:
                raise ValueError("There is no fallback model.")
            return primary, primary
        fallback = _choose_model(self._fallback, model_purpose, is_fallback=True)
        if uses_only_fallback:
            return fallback, fallback
        return primary, primary, fallback


def _choose_model(
    models: LlmModels, model_purpose: LlmModelPurpose, *, is_fallback: bool
) -> _ChosenModel:
    is_vision = model_purpose == LlmModelPurpose.VISION
    return _ChosenModel(
        provider=models.provider,
        provider_name=models.provider_name,
        model_name=models.vision_model_name if is_vision else models.text_model_name,
        is_fallback=is_fallback,
    )


async def _make_call[AnswerType](
    chosen_model: _ChosenModel,
    request: LlmRequest,
    read_answer: Callable[[LlmResult], AnswerType],
    *,
    time_limit_seconds: float,
) -> _GoodCall[AnswerType] | _FailedCall:
    is_free = False
    try:
        llm_result = await _send_request(chosen_model, request, time_limit_seconds)
    except TimeoutError:
        failure = LlmCallFailure.TIME_LIMIT
    except LlmProviderUnavailableError as error:
        failure = LlmCallFailure.UNAVAILABLE
        is_free = error.is_free
    except LlmRequestRefusedError as error:
        failure = LlmCallFailure.REQUEST_REFUSED
        is_free = error.is_free
    else:
        return await _check_result(chosen_model, request, llm_result, read_answer)
    return _FailedCall(
        usage=_build_usage(chosen_model, None, is_free=is_free), failure=failure
    )


async def _check_result[AnswerType](
    chosen_model: _ChosenModel,
    request: LlmRequest,
    llm_result: LlmResult,
    read_answer: Callable[[LlmResult], AnswerType],
) -> _GoodCall[AnswerType] | _FailedCall:
    usage = _build_usage(chosen_model, llm_result)
    end_reason = llm_result.end_reason
    if (
        end_reason == LlmAnswerEndReason.TOOL_CALLS_REQUESTED
        and request.tool_calls_allowed
    ):
        return _GoodCall(usage=usage, llm_result=llm_result, answer=None)
    if end_reason != LlmAnswerEndReason.COMPLETE:
        return _FailedCall(
            usage=usage,
            failure=(
                LlmCallFailure.ANSWER_STOPPED
                if end_reason in STOPPED_END_REASONS
                else LlmCallFailure.ANSWER_INVALID
            ),
            problem=LlmAnswerProblem.NOT_COMPLETE,
        )

    # No time limit here: the answer is paid, so a slow check never loses it.
    try:
        answer = await asyncio.to_thread(read_answer, llm_result)
    except LlmAnswerInvalidError as error:
        problem = error.problem
    else:
        return _GoodCall(usage=usage, llm_result=llm_result, answer=answer)
    return _FailedCall(
        usage=usage, failure=LlmCallFailure.ANSWER_INVALID, problem=problem
    )


async def _send_request(
    chosen_model: _ChosenModel, request: LlmRequest, time_limit_seconds: float
) -> LlmResult:
    # `asyncio.timeout` raises `TimeoutError` only for its own limit. A
    # cancellation from outside stays a `CancelledError`.
    async with asyncio.timeout(time_limit_seconds):
        llm_result = await chosen_model.provider.generate_answer(
            _remove_foreign_signatures(request, chosen_model.signer_name),
            chosen_model.model_name,
        )
    return replace(
        llm_result,
        tool_calls=tuple(
            replace(tool_call, signed_by=chosen_model.signer_name)
            for tool_call in llm_result.tool_calls
        ),
    )


def _remove_foreign_signatures(request: LlmRequest, signer_name: str) -> LlmRequest:
    def clean_call(tool_call: LlmToolCall) -> LlmToolCall:
        # Also a signature of an unknown model goes to nobody.
        if tool_call.signed_by == signer_name:
            return tool_call
        return replace(tool_call, provider_signature=None)

    def clean_message(message: LlmMessage) -> LlmMessage:
        if not isinstance(message, LlmAssistantMessage):
            return message
        return replace(message, tool_calls=tuple(map(clean_call, message.tool_calls)))

    return replace(request, messages=tuple(map(clean_message, request.messages)))


def _build_usage(
    chosen_model: _ChosenModel, llm_result: LlmResult | None, *, is_free: bool = False
) -> LlmCallUsage:
    # Without an answer there are no counts, but the call can have cost money.
    # Only when the provider surely charges nothing, 0 is the real number.
    return LlmCallUsage(
        provider_name=chosen_model.provider_name,
        model_name=chosen_model.model_name,
        used_fallback=chosen_model.is_fallback,
        input_tokens=llm_result.input_tokens if llm_result else 0,
        output_tokens=llm_result.output_tokens if llm_result else 0,
        token_counts_complete=(
            llm_result.token_counts_complete if llm_result else is_free
        ),
    )


def _log_failed_call(prompt_step: PromptStep, call: _FailedCall) -> None:
    # A refused request probably means that our settings are wrong, so somebody
    # must look at it. No text of the provider is here.
    is_our_mistake = call.failure == LlmCallFailure.REQUEST_REFUSED
    logger.log(
        logging.ERROR if is_our_mistake else logging.WARNING,
        "A call of an AI model failed",
        # The line counts for `generate_answer`, which raises the error of the
        # step. So the error reports see that both are one failure.
        stacklevel=2,
        extra={
            "prompt_step": prompt_step.value,
            "failure": call.failure.value,
            "problem": call.problem.value if call.problem else None,
            "provider_name": call.usage.provider_name,
            "model_name": call.usage.model_name,
            "used_fallback": call.usage.used_fallback,
        },
    )


def build_llm_client(settings: Settings) -> LlmClient:
    """Build the client from the settings.

    The LLM settings are optional at the start of the app, so this function
    checks them.

    Args:
        settings: The app settings.

    Returns:
        The client for the primary models and, when its settings are set, for
        the fallback models.

    Raises:
        InvalidSettingsError: A needed setting is missing or cannot be used.
            The message names only the variables.
    """
    provider_name = settings.llm_provider
    vision_model_name = settings.llm_model_vision
    text_model_name = settings.llm_model_text
    if provider_name is None or vision_model_name is None or text_model_name is None:
        needed_values = {
            "LLM_PROVIDER": provider_name,
            "LLM_MODEL_VISION": vision_model_name,
            "LLM_MODEL_TEXT": text_model_name,
        }
        missing_names = [name for name, value in needed_values.items() if value is None]
        raise InvalidSettingsError(f"Missing settings: {', '.join(missing_names)}.")

    # The start of the app has checked that all three are set or none.
    fallback = None
    if (
        settings.llm_fallback_provider is not None
        and settings.llm_fallback_model_vision is not None
        and settings.llm_fallback_model_text is not None
    ):
        fallback = LlmModels(
            provider=_build_provider(settings, settings.llm_fallback_provider),
            provider_name=settings.llm_fallback_provider,
            vision_model_name=settings.llm_fallback_model_vision,
            text_model_name=settings.llm_fallback_model_text,
        )

    return LlmClient(
        primary=LlmModels(
            provider=_build_provider(settings, provider_name),
            provider_name=provider_name,
            vision_model_name=vision_model_name,
            text_model_name=text_model_name,
        ),
        fallback=fallback,
        timeout_seconds=settings.llm_timeout_seconds,
    )


def _build_provider(settings: Settings, provider_name: str) -> LlmProvider:
    # Only the real provider needs the settings of Google Cloud.
    if provider_name == "vertex_gemini":
        access = read_google_cloud_access(settings, settings.google_cloud_location)
        return VertexGeminiLlmProvider(
            get_client=partial(get_google_cloud_client, access)
        )
    # The settings refuse it too. This is the second lock, because a user would
    # get invented answers about a real letter.
    if settings.app_env == "production":
        raise InvalidSettingsError(
            "The fake AI provider must not be used when APP_ENV is production."
        )
    return FakeLlmProvider()
