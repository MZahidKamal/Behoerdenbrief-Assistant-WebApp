"""Unit tests for the requests, results and errors of the LLM interface."""

from dataclasses import FrozenInstanceError
from typing import cast

import allure
import pytest

from app.core.exceptions import TemporaryError
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmImagePart,
    LlmImageType,
    LlmProviderError,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmRequestRefusedError,
    LlmResult,
    LlmTextPart,
    LlmUserMessage,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
INTERFACE_STORY = "ARCHITECTURE §8"
ERROR_STORY = "RULES §7"
PRIVACY_STORY = "SECURITY §15"

INVENTED_TEXT = "Invented letter to Erika Beispiel"


def _create_message(text: str = "Invented text") -> LlmUserMessage:
    return LlmUserMessage(parts=(LlmTextPart(text=text),))


def _create_request(
    *,
    messages: tuple[LlmUserMessage, ...] | None = None,
    temperature: float = 0.2,
    max_output_tokens: int = 1000,
) -> LlmRequest:
    return LlmRequest(
        system_prompt="Invented instructions",
        messages=(_create_message(),) if messages is None else messages,
        answer_json_schema=None,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )


@pytest.mark.parametrize("temperature", [0, 0.1, 1])
def test_request_accepts_a_temperature_in_the_range(temperature: float) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    assert _create_request(temperature=temperature).temperature == temperature


@pytest.mark.parametrize("temperature", [-0.1, 1.1, float("nan"), float("inf")])
def test_request_refuses_a_temperature_out_of_range(temperature: float) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    with pytest.raises(ValueError, match="temperature must be from 0 to 1"):
        _create_request(temperature=temperature)


def test_request_accepts_an_output_limit_of_one_token() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    assert _create_request(max_output_tokens=1).max_output_tokens == 1


@pytest.mark.parametrize("max_output_tokens", [0, -1])
def test_request_refuses_an_output_limit_below_one(max_output_tokens: int) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    with pytest.raises(ValueError, match="output tokens must be at least 1"):
        _create_request(max_output_tokens=max_output_tokens)


@pytest.mark.parametrize("message_count", [0, 2])
def test_request_refuses_any_number_of_messages_but_one(message_count: int) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    with pytest.raises(ValueError, match="exactly one user message"):
        _create_request(messages=(_create_message(),) * message_count)


def test_user_message_refuses_no_part() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    with pytest.raises(ValueError, match="at least one part"):
        LlmUserMessage(parts=())


def test_user_message_keeps_the_order_of_its_parts() -> None:
    allure.dynamic.story(INTERFACE_STORY)
    first_page = LlmImagePart(image_type=LlmImageType.PNG, image_content=b"page 1")
    text_part = LlmTextPart(text="Invented text")
    second_page = LlmImagePart(image_type=LlmImageType.JPEG, image_content=b"page 2")

    message = LlmUserMessage(parts=(first_page, text_part, second_page))

    assert message.parts == (first_page, text_part, second_page)


@pytest.mark.parametrize("image_type", ["image/webp", "application/pdf", ""])
def test_image_part_refuses_an_unknown_image_type(image_type: str) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # The type check forbids this value, so the test hides it with a cast.
    with pytest.raises(ValueError, match="JPEG or PNG"):
        LlmImagePart(image_type=cast(LlmImageType, image_type), image_content=b"x")


def test_image_types_are_exactly_jpeg_and_png() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    assert set(LlmImageType) == {"image/jpeg", "image/png"}


def test_request_cannot_be_changed() -> None:
    allure.dynamic.story(INTERFACE_STORY)
    request = _create_request()

    with pytest.raises(FrozenInstanceError):
        request.temperature = 0.9  # type: ignore[misc]  # The test needs the error.


def test_printed_request_shows_no_content() -> None:
    allure.dynamic.story(PRIVACY_STORY)
    message = LlmUserMessage(
        parts=(
            LlmTextPart(text=INVENTED_TEXT),
            LlmImagePart(image_type=LlmImageType.PNG, image_content=b"secret pixels"),
        )
    )
    request = LlmRequest(
        system_prompt="Invented instructions",
        messages=(message,),
        answer_json_schema={"title": "InventedSchema"},
        temperature=0.2,
        max_output_tokens=1000,
    )

    printed_request = repr(request)

    assert INVENTED_TEXT not in printed_request
    assert "secret pixels" not in printed_request
    assert "Invented instructions" not in printed_request
    # The harmless values stay visible, so an error is still easy to find.
    assert "max_output_tokens=1000" in printed_request


def test_printed_result_shows_no_answer() -> None:
    allure.dynamic.story(PRIVACY_STORY)
    result = LlmResult(
        text=INVENTED_TEXT,
        input_tokens=12,
        output_tokens=34,
        end_reason=LlmAnswerEndReason.COMPLETE,
    )

    printed_result = repr(result)

    assert INVENTED_TEXT not in printed_result
    assert "output_tokens=34" in printed_result


def test_unavailable_error_is_temporary() -> None:
    allure.dynamic.story(ERROR_STORY)

    # Only then a background task runs its work again (RULES §7).
    assert issubclass(LlmProviderUnavailableError, TemporaryError)
    assert issubclass(LlmProviderUnavailableError, LlmProviderError)


def test_refused_error_is_not_temporary() -> None:
    allure.dynamic.story(ERROR_STORY)

    assert not issubclass(LlmRequestRefusedError, TemporaryError)
    assert issubclass(LlmRequestRefusedError, LlmProviderError)
