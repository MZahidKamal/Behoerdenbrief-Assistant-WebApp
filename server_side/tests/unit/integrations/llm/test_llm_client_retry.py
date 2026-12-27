"""Unit tests: second try, fallback model and time limit of a step (T-153).

Every call of a model costs money, so the number of calls is checked in each
test. The clock is virtual: no test waits in real time. All texts are invented.
"""

import asyncio
import dataclasses
import itertools
import threading
from collections import deque
from collections.abc import Callable, Coroutine, Sequence
from enum import StrEnum

import allure
import pytest

from app.core.background_work import MAXIMUM_WORK_STARTS
from app.core.exceptions import TemporaryError
from app.features.letters.constants import LetterErrorCode
from app.integrations.llm.answers import LlmAnswerInvalidError, LlmAnswerProblem
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmAssistantMessage,
    LlmProvider,
    LlmProviderError,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmRequestRefusedError,
    LlmResult,
    LlmToolResultsMessage,
)
from app.integrations.llm.call_results import (
    LlmCallUsage,
    LlmClientResult,
    LlmStepAnswerInvalidError,
    LlmStepFailedError,
    LlmStepUnavailableError,
    TemporaryLlmStepUnavailableError,
)
from app.integrations.llm.client import LlmClient, LlmModels
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.providers.fake import FakeLlmProvider
from app.worker.background_tasks import DEFAULT_RETRY_DELAYS_SECONDS
from tests.support.fake_google_cloud import SECRET_MARKER, read_everything_of
from tests.support.llm_tool_messages import (
    create_tool_call,
    create_tool_request,
    create_tool_result,
)
from tests.support.virtual_time import get_virtual_time_loop, run_in_virtual_time

pytestmark = [allure.feature("server")]

RETRY_STORY = "RAG §8.1"
TIME_LIMIT_STORY = "ARCHITECTURE §8"
COST_STORY = "RULES §6"
PRIVACY_STORY = "RULES §8"
TOOL_STORY = "ARCHITECTURE §7.11"

MAIN_MODEL = "main-model"
FALLBACK_MODEL = "fallback-model"
OWN_LIMIT = 180.0
WHOLE_LIMIT = 360.0


class Outcome(StrEnum):
    """How one call of a model ends."""

    GOOD = "good"
    TOOL_CALLS = "tool_calls"
    UNAVAILABLE = "unavailable"
    TIME_LIMIT = "time_limit"
    REQUEST_REFUSED = "request_refused"
    ANSWER_REFUSED = "answer_refused"
    ANSWER_CUT = "answer_cut"
    ANSWER_UNUSABLE = "answer_unusable"
    CHECK_FAILED = "check_failed"


ENDS_THE_STEP = {Outcome.GOOD, Outcome.TOOL_CALLS}
HAS_SECOND_TRY = {Outcome.UNAVAILABLE, Outcome.ANSWER_UNUSABLE, Outcome.CHECK_FAILED}
HAS_NO_COUNTS = {Outcome.UNAVAILABLE, Outcome.TIME_LIMIT, Outcome.REQUEST_REFUSED}
IS_TEMPORARY = {Outcome.UNAVAILABLE, Outcome.TIME_LIMIT}


def _build_answer(outcome: Outcome, number: int) -> LlmResult | LlmProviderError:
    # Every call has other counts, so a wrong order in the cost list is seen.
    if outcome == Outcome.UNAVAILABLE:
        return LlmProviderUnavailableError(f"busy {SECRET_MARKER}")
    if outcome == Outcome.REQUEST_REFUSED:
        return LlmRequestRefusedError(f"wrong key {SECRET_MARKER}")
    end_reason = {
        Outcome.TOOL_CALLS: LlmAnswerEndReason.TOOL_CALLS_REQUESTED,
        Outcome.ANSWER_REFUSED: LlmAnswerEndReason.REFUSED,
        Outcome.ANSWER_CUT: LlmAnswerEndReason.OUTPUT_LIMIT_REACHED,
        Outcome.ANSWER_UNUSABLE: LlmAnswerEndReason.UNUSABLE,
    }.get(outcome, LlmAnswerEndReason.COMPLETE)
    is_wrong = outcome == Outcome.CHECK_FAILED
    return LlmResult(
        text=f"{'wrong' if is_wrong else 'right'} {number} {SECRET_MARKER}",
        input_tokens=100 + number,
        output_tokens=10 + number,
        end_reason=end_reason,
        tool_calls=(
            (create_tool_call(f"call-{number}"),)
            if outcome == Outcome.TOOL_CALLS
            else ()
        ),
    )


class _TimedFakeProvider(FakeLlmProvider):
    """The fake provider with a time for each call.

    Both models of a test use the same object, so one list shows the order.
    """

    def __init__(
        self, outcomes: Sequence[Outcome], seconds: Sequence[float] = ()
    ) -> None:
        super().__init__(
            _build_answer(outcome, number) for number, outcome in enumerate(outcomes)
        )
        self._seconds = deque(
            100_000.0 if outcome == Outcome.TIME_LIMIT else given
            for outcome, given in itertools.zip_longest(
                outcomes, seconds[: len(outcomes)], fillvalue=0.0
            )
        )
        self.start_times: list[float] = []

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        self.start_times.append(get_virtual_time_loop().time())
        try:
            return await super().generate_answer(request, model_name)
        finally:
            await asyncio.sleep(self._seconds.popleft())


def _create_client(
    provider: LlmProvider,
    *,
    has_fallback: bool = True,
    fallback_provider_name: str = "fallback",
    timeout_seconds: float = OWN_LIMIT,
) -> LlmClient:
    def build_models(provider_name: str, model_name: str) -> LlmModels:
        return LlmModels(
            provider=provider,
            provider_name=provider_name,
            vision_model_name="vision-model",
            text_model_name=model_name,
        )

    fallback = build_models(fallback_provider_name, FALLBACK_MODEL)
    return LlmClient(
        primary=build_models("main", MAIN_MODEL),
        fallback=fallback if has_fallback else None,
        timeout_seconds=timeout_seconds,
    )


def _check_answer(llm_result: LlmResult) -> str:
    if llm_result.text.startswith("wrong"):
        # As a careless check could do it: the first error holds the answer.
        try:
            raise ValueError(llm_result.text)
        except ValueError as error:
            raise LlmAnswerInvalidError(LlmAnswerProblem.NOT_BENGALI) from error
    return f"checked: {llm_result.text}"


async def _ask(
    client: LlmClient,
    *,
    request: LlmRequest | None = None,
    read_answer: Callable[[LlmResult], str] = _check_answer,
) -> LlmClientResult[str] | LlmStepFailedError:
    try:
        return await client.generate_answer(
            PromptStep.TRANSLATION, request or create_tool_request(), read_answer
        )
    except LlmStepFailedError as error:
        return error


def _run(
    outcomes: Sequence[Outcome],
    seconds: Sequence[float] = (),
    *,
    has_fallback: bool = True,
    timeout_seconds: float = OWN_LIMIT,
) -> tuple[LlmClientResult[str] | LlmStepFailedError, _TimedFakeProvider, float]:
    provider = _TimedFakeProvider(outcomes, seconds)
    client = _create_client(
        provider, has_fallback=has_fallback, timeout_seconds=timeout_seconds
    )

    async def ask() -> tuple[LlmClientResult[str] | LlmStepFailedError, float]:
        return await _ask(client), get_virtual_time_loop().time()

    ending, end_time = run_in_virtual_time(ask())
    return ending, provider, end_time


def _build_usage(outcome: Outcome, number: int, *, is_fallback: bool) -> LlmCallUsage:
    has_counts = outcome not in HAS_NO_COUNTS
    return LlmCallUsage(
        provider_name="fallback" if is_fallback else "main",
        model_name=FALLBACK_MODEL if is_fallback else MAIN_MODEL,
        used_fallback=is_fallback,
        input_tokens=100 + number if has_counts else 0,
        output_tokens=10 + number if has_counts else 0,
        token_counts_complete=has_counts,
    )


# What leads to what.


@pytest.mark.parametrize("has_fallback", [True, False], ids=["fallback", "alone"])
@pytest.mark.parametrize(
    ("first_outcome", "main_call_count", "has_pause"),
    [
        (Outcome.UNAVAILABLE, 2, True),
        (Outcome.TIME_LIMIT, 1, False),
        (Outcome.REQUEST_REFUSED, 1, False),
        (Outcome.ANSWER_REFUSED, 1, False),
        (Outcome.ANSWER_CUT, 1, False),
        (Outcome.ANSWER_UNUSABLE, 2, False),
        (Outcome.CHECK_FAILED, 2, False),
    ],
)
def test_first_failure_decides_about_the_next_call(
    first_outcome: Outcome, main_call_count: int, has_pause: bool, has_fallback: bool
) -> None:
    allure.dynamic.story(RETRY_STORY)
    expected_models = [MAIN_MODEL] * main_call_count + [FALLBACK_MODEL] * has_fallback

    _, provider, _ = _run([first_outcome] * 3, has_fallback=has_fallback)

    assert provider.received_model_names == expected_models
    if main_call_count == 2:
        pause = provider.start_times[1] - provider.start_times[0]
        assert 1 <= pause <= 2 if has_pause else pause == 0


def _expect_calls(
    outcomes: Sequence[Outcome], *, has_fallback: bool
) -> tuple[list[Outcome], int | None]:
    # The rules once more, written without a look at the client. The number is
    # the position of the fallback call.
    used = [outcomes[0]]
    if outcomes[0] in HAS_SECOND_TRY:
        used.append(outcomes[1])
    if used[-1] in ENDS_THE_STEP or not has_fallback:
        return used, None
    return [*used, outcomes[len(used)]], len(used)


def _expect_error(used: Sequence[Outcome]) -> type[LlmStepFailedError]:
    if used[-1] not in HAS_NO_COUNTS:
        return LlmStepAnswerInvalidError
    if IS_TEMPORARY & set(used):
        return TemporaryLlmStepUnavailableError
    return LlmStepUnavailableError


@pytest.mark.parametrize("has_fallback", [True, False], ids=["fallback", "alone"])
def test_every_sequence_has_the_right_calls_cost_and_end(has_fallback: bool) -> None:
    allure.dynamic.story(RETRY_STORY)

    async def check_sequence(outcomes: Sequence[Outcome]) -> None:
        provider = _TimedFakeProvider(outcomes)
        ending = await _ask(_create_client(provider, has_fallback=has_fallback))

        used, fallback_position = _expect_calls(outcomes, has_fallback=has_fallback)
        usages = tuple(
            _build_usage(outcome, number, is_fallback=number == fallback_position)
            for number, outcome in enumerate(used)
        )
        assert ending.calls == usages, outcomes
        assert provider.received_model_names == [call.model_name for call in usages]
        if used[-1] in ENDS_THE_STEP:
            assert isinstance(ending, LlmClientResult), outcomes
            is_answer = used[-1] == Outcome.GOOD
            expected_text = f"right {len(used) - 1} {SECRET_MARKER}"
            assert ending.llm_result.text == expected_text
            assert ending.answer == (f"checked: {expected_text}" if is_answer else None)
        else:
            assert type(ending) is _expect_error(used), outcomes

    async def check_all_sequences() -> int:
        # One loop for all: on Windows each new loop opens a local connection,
        # and with thousands of them a run sometimes waits forever.
        checked_count = 0
        for outcomes in itertools.product(Outcome, repeat=3):
            await check_sequence(outcomes)
            checked_count += 1
        return checked_count

    assert run_in_virtual_time(check_all_sequences()) == len(Outcome) ** 3


def test_final_errors_have_the_codes_of_the_background_tasks() -> None:
    allure.dynamic.story(RETRY_STORY)

    assert LlmStepAnswerInvalidError.code == LetterErrorCode.INVALID_LLM_OUTPUT
    assert LlmStepUnavailableError.code == LetterErrorCode.LLM_UNAVAILABLE
    assert TemporaryLlmStepUnavailableError.code == LetterErrorCode.LLM_UNAVAILABLE


def test_final_error_names_the_last_problem_of_the_answer() -> None:
    allure.dynamic.story(RETRY_STORY)

    ending, _, _ = _run([Outcome.ANSWER_UNUSABLE, Outcome.CHECK_FAILED, Outcome.GOOD])
    assert isinstance(ending, LlmClientResult)

    ending, _, _ = _run([Outcome.ANSWER_CUT, Outcome.CHECK_FAILED])
    assert isinstance(ending, LlmStepAnswerInvalidError)
    assert ending.problem == LlmAnswerProblem.NOT_BENGALI

    ending, _, _ = _run([Outcome.CHECK_FAILED, Outcome.ANSWER_CUT, Outcome.ANSWER_CUT])
    assert isinstance(ending, LlmStepAnswerInvalidError)
    assert ending.problem == LlmAnswerProblem.NOT_COMPLETE


# How much one step can cost at the worst.


def test_answer_with_a_missing_count_stays_marked() -> None:
    allure.dynamic.story(COST_STORY)
    answer = _build_answer(Outcome.GOOD, 0)
    assert isinstance(answer, LlmResult)
    provider = FakeLlmProvider(
        [dataclasses.replace(answer, input_tokens=0, token_counts_complete=False)]
    )

    ending = run_in_virtual_time(_ask(_create_client(provider)))

    # A missing count looks like 0, so only the mark says that it is not free.
    assert ending.calls == (
        LlmCallUsage(
            provider_name="main",
            model_name=MAIN_MODEL,
            used_fallback=False,
            input_tokens=0,
            output_tokens=10,
            token_counts_complete=False,
        ),
    )


def test_worst_case_of_paid_calls_together_with_the_task_retries() -> None:
    allure.dynamic.story(COST_STORY)

    # Only this error starts the task again. A wrong answer never does.
    ending, _, _ = _run([Outcome.UNAVAILABLE] * 3)
    assert isinstance(ending, TemporaryError)
    assert not issubclass(LlmStepAnswerInvalidError, TemporaryError)
    assert not issubclass(LlmStepUnavailableError, TemporaryError)

    calls_per_run = len(ending.calls)
    runs_by_itself = 1 + len(DEFAULT_RETRY_DELAYS_SECONDS)
    assert calls_per_run == 3
    assert calls_per_run * runs_by_itself == 12
    # A killed worker or a lost message can use up all allowed starts.
    assert calls_per_run * MAXIMUM_WORK_STARTS == 18


# The time limit.


def test_two_hanging_calls_end_at_the_whole_time_limit() -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)

    ending, provider, end_time = _run([Outcome.TIME_LIMIT, Outcome.TIME_LIMIT])

    assert provider.start_times == [0, OWN_LIMIT]
    assert end_time == WHOLE_LIMIT
    assert isinstance(ending, TemporaryLlmStepUnavailableError)


def test_last_call_gets_only_the_time_that_is_left() -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)

    # Both calls of the main model use 100 seconds, so 160 are left.
    _, provider, end_time = _run(
        [Outcome.CHECK_FAILED, Outcome.CHECK_FAILED, Outcome.TIME_LIMIT], [100, 100]
    )

    assert provider.start_times == [0, 100, 200]
    assert end_time == WHOLE_LIMIT


@pytest.mark.parametrize(
    ("second_call_seconds", "expected_call_count"),
    [(159, 3), (160, 3), (161, 2)],
    ids=["31_left", "30_left", "29_left"],
)
def test_no_call_starts_with_less_than_30_seconds(
    second_call_seconds: float, expected_call_count: int
) -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)

    ending, provider, _ = _run(
        [Outcome.CHECK_FAILED, Outcome.CHECK_FAILED, Outcome.GOOD],
        [170, second_call_seconds],
    )

    assert len(provider.start_times) == expected_call_count
    assert len(ending.calls) == expected_call_count


def test_pause_that_costs_the_last_call_is_left_out() -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)

    # 30 seconds together: after a pause, no model could be called any more.
    ending, provider, _ = _run([Outcome.UNAVAILABLE, Outcome.GOOD], timeout_seconds=15)

    assert provider.received_model_names == [MAIN_MODEL, FALLBACK_MODEL]
    assert provider.start_times == [0, 0]
    assert isinstance(ending, LlmClientResult)


def test_first_call_starts_also_with_a_very_small_time_limit() -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)

    ending, provider, end_time = _run(
        [Outcome.TIME_LIMIT, Outcome.GOOD], timeout_seconds=1
    )

    assert provider.received_model_names == [MAIN_MODEL]
    assert end_time == 1
    assert isinstance(ending, TemporaryLlmStepUnavailableError)


@pytest.mark.parametrize("is_good", [True, False], ids=["good", "wrong"])
def test_slow_check_uses_time_but_never_loses_a_good_answer(is_good: bool) -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)
    first_outcome = Outcome.GOOD if is_good else Outcome.CHECK_FAILED
    provider = _TimedFakeProvider([first_outcome, Outcome.GOOD])

    async def ask() -> LlmClientResult[str] | LlmStepFailedError:
        loop = get_virtual_time_loop()

        def check_slowly(llm_result: LlmResult) -> str:
            loop.advance(1_000)
            return _check_answer(llm_result)

        return await _ask(_create_client(provider), read_answer=check_slowly)

    ending = run_in_virtual_time(ask())

    # The good answer is paid, so it counts. After the wrong one, no time is left.
    assert isinstance(ending, LlmClientResult) == is_good
    assert provider.received_model_names == [MAIN_MODEL]


def test_check_runs_in_a_thread_of_its_own() -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)
    check_threads: list[int] = []

    def check(_llm_result: LlmResult) -> str:
        check_threads.append(threading.get_ident())
        return "checked"

    provider = _TimedFakeProvider([Outcome.GOOD])
    run_in_virtual_time(_ask(_create_client(provider), read_answer=check))

    assert len(check_threads) == 1
    assert check_threads != [threading.get_ident()]


# Our own errors and a stopped task.


def test_error_of_our_own_check_goes_through_at_once() -> None:
    allure.dynamic.story(RETRY_STORY)
    own_error = KeyError("mistake in our code")
    provider = _TimedFakeProvider([Outcome.GOOD] * 3)

    def check(_llm_result: LlmResult) -> str:
        raise own_error

    with pytest.raises(KeyError) as raised:
        run_in_virtual_time(_ask(_create_client(provider), read_answer=check))

    assert raised.value is own_error
    assert provider.received_model_names == [MAIN_MODEL]


class _BrokenProvider:
    # Raises an error that is no error of the interface.
    def __init__(self, error: Exception) -> None:
        self._error = error
        self.called_models: list[str] = []

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        self.called_models.append(model_name)
        raise self._error


def test_unexpected_error_of_a_provider_goes_through_at_once() -> None:
    allure.dynamic.story(RETRY_STORY)
    provider = _BrokenProvider(RuntimeError("mistake in our code"))

    with pytest.raises(RuntimeError, match="mistake in our code"):
        run_in_virtual_time(_ask(_create_client(provider)))

    assert provider.called_models == [MAIN_MODEL]


def test_time_limit_error_of_a_provider_counts_as_a_time_limit() -> None:
    allure.dynamic.story(RETRY_STORY)
    provider = _BrokenProvider(TimeoutError(SECRET_MARKER))

    ending = run_in_virtual_time(_ask(_create_client(provider)))

    assert provider.called_models == [MAIN_MODEL, FALLBACK_MODEL]
    assert isinstance(ending, TemporaryLlmStepUnavailableError)


@pytest.mark.parametrize(
    ("outcomes", "seconds", "cancel_after"),
    [
        # In the middle of the first call.
        ([Outcome.GOOD] * 3, [100], 50),
        # In the pause before the second try.
        ([Outcome.UNAVAILABLE] * 3, [0], 0.5),
    ],
    ids=["call", "pause"],
)
def test_cancelled_step_ends_at_once(
    outcomes: list[Outcome], seconds: list[float], cancel_after: float
) -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)
    provider = _TimedFakeProvider(outcomes, seconds)

    async def cancel_the_step() -> list[object]:
        step = asyncio.create_task(_ask(_create_client(provider)))
        await asyncio.sleep(cancel_after)
        step.cancel()
        return list(await asyncio.gather(step, return_exceptions=True))

    endings = run_in_virtual_time(cancel_the_step())

    assert [type(ending) for ending in endings] == [asyncio.CancelledError]
    assert provider.received_model_names == [MAIN_MODEL]


# No content, and no word of a provider.


@pytest.mark.parametrize("has_fallback", [True, False], ids=["fallback", "alone"])
@pytest.mark.parametrize(
    "outcome", [outcome for outcome in Outcome if outcome not in ENDS_THE_STEP]
)
def test_nothing_secret_is_in_a_final_error_or_a_log_line(
    outcome: Outcome, has_fallback: bool, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    with caplog.at_level("DEBUG", logger="app"):
        ending, _, _ = _run([outcome] * 3, has_fallback=has_fallback)

    assert isinstance(ending, LlmStepFailedError)
    assert SECRET_MARKER not in read_everything_of(ending)
    # The first error would show the text of the provider in a log line.
    assert ending.__cause__ is None
    assert ending.__context__ is None
    assert len(caplog.records) == len(ending.calls)
    assert SECRET_MARKER not in str([vars(record) for record in caplog.records])


def test_printed_result_shows_no_answer() -> None:
    allure.dynamic.story(PRIVACY_STORY)

    ending, _, _ = _run([Outcome.GOOD])

    assert isinstance(ending, LlmClientResult)
    assert SECRET_MARKER in str(ending.answer)
    assert SECRET_MARKER not in repr(ending)
    assert MAIN_MODEL in repr(ending)


def test_only_a_refused_request_is_an_error_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)

    with caplog.at_level("DEBUG", logger="app"):
        _run([Outcome.CHECK_FAILED, Outcome.REQUEST_REFUSED, Outcome.GOOD])

    # Our settings are probably wrong, so somebody must look at this.
    levels = [(record.levelname, vars(record)["failure"]) for record in caplog.records]
    assert levels == [("WARNING", "answer_invalid"), ("ERROR", "request_refused")]
    error_line = vars(caplog.records[1])
    assert error_line["prompt_step"] == PromptStep.TRANSLATION
    assert error_line["provider_name"] == "main"
    assert error_line["model_name"] == MAIN_MODEL
    assert error_line["used_fallback"] is False


# Tool calls and their signatures.


def test_tool_calls_that_nobody_allowed_are_no_answer() -> None:
    allure.dynamic.story(TOOL_STORY)
    provider = _TimedFakeProvider([Outcome.TOOL_CALLS, Outcome.GOOD])

    ending = run_in_virtual_time(
        _ask(
            _create_client(provider),
            request=create_tool_request(tool_calls_allowed=False),
        )
    )

    assert provider.received_model_names == [MAIN_MODEL, MAIN_MODEL]
    assert isinstance(ending, LlmClientResult)
    assert ending.llm_result.end_reason == LlmAnswerEndReason.COMPLETE


class _SigningProvider:
    # Signs its call. A second call of the same model fails, so the fallback
    # gets the request of the second round.
    def __init__(self) -> None:
        self.requests: list[tuple[str, LlmRequest]] = []

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        self.requests.append((model_name, request))
        if len(self.requests) == 2:
            raise LlmRequestRefusedError("Invented refusal.")
        signed_call = dataclasses.replace(
            create_tool_call(f"call-{len(self.requests)}"),
            provider_signature=f"signed by {model_name}".encode(),
        )
        return LlmResult(
            text="",
            input_tokens=1,
            output_tokens=1,
            end_reason=LlmAnswerEndReason.TOOL_CALLS_REQUESTED,
            tool_calls=(signed_call,),
        )


def _read_signatures(request: LlmRequest) -> list[bytes | None]:
    return [
        tool_call.provider_signature
        for message in request.messages
        if isinstance(message, LlmAssistantMessage)
        for tool_call in message.tool_calls
    ]


def _add_round(request: LlmRequest, llm_result: LlmResult) -> LlmRequest:
    return dataclasses.replace(
        request,
        messages=(
            *request.messages,
            LlmAssistantMessage(text="", tool_calls=llm_result.tool_calls),
            LlmToolResultsMessage(
                tool_results=tuple(
                    create_tool_result(tool_call.call_id)
                    for tool_call in llm_result.tool_calls
                )
            ),
        ),
    )


@pytest.mark.parametrize(
    "fallback_provider_name", ["fallback", "main"], ids=["other", "same_provider"]
)
def test_signature_goes_only_to_the_model_that_made_it(
    fallback_provider_name: str,
) -> None:
    allure.dynamic.story(TOOL_STORY)
    provider = _SigningProvider()
    client = _create_client(provider, fallback_provider_name=fallback_provider_name)

    async def run_rounds() -> None:
        request = create_tool_request()
        for _ in range(3):
            ending = await _ask(client, request=request)
            assert isinstance(ending, LlmClientResult)
            request = _add_round(request, ending.llm_result)

    run_in_virtual_time(run_rounds())

    main_signature = b"signed by main-model"
    assert [
        (model_name, _read_signatures(request))
        for model_name, request in provider.requests
    ] == [
        (MAIN_MODEL, []),
        # Round 2: the main model gets its own signature back and refuses. The
        # fallback gets the same call without it.
        (MAIN_MODEL, [main_signature]),
        (FALLBACK_MODEL, [None]),
        # Round 3: the main model never gets the signature of the fallback.
        (MAIN_MODEL, [main_signature, None]),
    ]


def test_signature_without_a_known_model_goes_to_nobody() -> None:
    allure.dynamic.story(TOOL_STORY)
    provider = _TimedFakeProvider([Outcome.GOOD])
    unknown_call = dataclasses.replace(
        create_tool_call("call-1"), provider_signature=b"signed by somebody"
    )
    request = create_tool_request(
        LlmAssistantMessage(text="", tool_calls=(unknown_call,)),
        LlmToolResultsMessage(tool_results=(create_tool_result("call-1"),)),
    )

    run_in_virtual_time(_ask(_create_client(provider), request=request))

    assert _read_signatures(provider.received_requests[0]) == [None]


# One call for the scripts that count their own money.


@pytest.mark.parametrize(
    "outcome", [Outcome.UNAVAILABLE, Outcome.REQUEST_REFUSED, Outcome.TIME_LIMIT]
)
def test_single_request_never_makes_a_second_call(outcome: Outcome) -> None:
    allure.dynamic.story(COST_STORY)
    provider = _TimedFakeProvider([outcome] * 3)
    client = _create_client(provider)

    def send() -> Coroutine[object, object, LlmResult]:
        return client.send_single_request(PromptStep.TRANSLATION, create_tool_request())

    with pytest.raises(LlmProviderError):
        run_in_virtual_time(send())

    assert provider.received_model_names == [MAIN_MODEL]
