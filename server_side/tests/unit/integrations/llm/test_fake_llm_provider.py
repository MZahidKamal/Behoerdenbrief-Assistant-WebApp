"""Unit tests for the fake LLM provider."""

import allure
import pytest

from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmProvider,
    LlmProviderError,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmRequestRefusedError,
    LlmResult,
    LlmTextPart,
    LlmUserMessage,
)
from app.integrations.llm.providers.fake import FakeLlmProvider

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
FAKE_STORY = "ARCHITECTURE §8"

MODEL_NAME = "invented-model"


def _create_request(text: str = "Invented text") -> LlmRequest:
    return LlmRequest(
        system_prompt="Invented instructions",
        messages=(LlmUserMessage(parts=(LlmTextPart(text=text),)),),
        answer_json_schema=None,
        temperature=0.2,
        max_output_tokens=1000,
    )


def _create_result(text: str) -> LlmResult:
    return LlmResult(
        text=text,
        input_tokens=12,
        output_tokens=34,
        end_reason=LlmAnswerEndReason.COMPLETE,
    )


def test_fake_provider_has_the_method_of_the_interface() -> None:
    allure.dynamic.story(FAKE_STORY)

    assert isinstance(FakeLlmProvider(), LlmProvider)


async def test_fake_provider_gives_its_answers_in_order() -> None:
    allure.dynamic.story(FAKE_STORY)
    first_result = _create_result("first")
    second_result = _create_result("second")
    fake_provider = FakeLlmProvider([first_result, second_result])

    received_results = [
        await fake_provider.generate_answer(_create_request(), MODEL_NAME)
        for _ in range(2)
    ]

    assert received_results == [first_result, second_result]


@pytest.mark.parametrize(
    "error",
    [
        LlmProviderUnavailableError("invented problem"),
        LlmRequestRefusedError("invented problem"),
    ],
)
async def test_fake_provider_raises_an_error_between_two_answers(
    error: LlmProviderError,
) -> None:
    allure.dynamic.story(FAKE_STORY)
    first_result = _create_result("first")
    last_result = _create_result("last")
    fake_provider = FakeLlmProvider([first_result, error, last_result])

    received_first = await fake_provider.generate_answer(_create_request(), MODEL_NAME)
    with pytest.raises(type(error)) as raised:
        await fake_provider.generate_answer(_create_request(), MODEL_NAME)
    received_last = await fake_provider.generate_answer(_create_request(), MODEL_NAME)

    assert raised.value is error
    assert (received_first, received_last) == (first_result, last_result)


async def test_fake_provider_fails_the_test_when_no_answer_is_left() -> None:
    allure.dynamic.story(FAKE_STORY)
    fake_provider = FakeLlmProvider([_create_result("only")])
    await fake_provider.generate_answer(_create_request(), MODEL_NAME)

    # Not an `LlmProviderError`: code that handles provider errors, such as
    # the fallback, must never hide a mistake in a test.
    with pytest.raises(AssertionError, match="no answer for call number 2"):
        await fake_provider.generate_answer(_create_request(), MODEL_NAME)


async def test_fake_provider_keeps_the_requests_and_model_names() -> None:
    allure.dynamic.story(FAKE_STORY)
    first_request = _create_request("first")
    second_request = _create_request("second")
    fake_provider = FakeLlmProvider(
        [LlmProviderUnavailableError("invented problem"), _create_result("answer")]
    )

    # A call that fails was still sent, so the fake keeps it too.
    with pytest.raises(LlmProviderUnavailableError):
        await fake_provider.generate_answer(first_request, "first-model")
    await fake_provider.generate_answer(second_request, "second-model")

    assert fake_provider.received_requests == [first_request, second_request]
    assert fake_provider.received_model_names == ["first-model", "second-model"]
