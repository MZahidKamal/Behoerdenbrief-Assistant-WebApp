"""Unit tests: the LLM client chooses the model and limits the time (T-152)."""

import asyncio

import allure
import pytest
from pydantic import SecretStr

from app.core.config import InvalidSettingsError, Settings, load_settings
from app.integrations.google_cloud import GoogleCloudAccess
from app.integrations.llm import client as client_module
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmProvider,
    LlmProviderError,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmRequestRefusedError,
    LlmResult,
)
from app.integrations.llm.call_results import LlmStepUnavailableError
from app.integrations.llm.client import (
    MODEL_PURPOSE_BY_PROMPT_STEP,
    LlmClient,
    LlmModels,
    build_llm_client,
)
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.providers.fake import FakeLlmProvider
from tests.support.fake_google_cloud import (
    PROJECT_ID,
    build_access,
    build_credentials_text,
)
from tests.support.llm_tool_messages import create_tool_request

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
MODEL_CHOICE_STORY = "RAG §11"
TIME_LIMIT_STORY = "RULES §7"
PRIVACY_STORY = "RULES §8"
SETTINGS_STORY = "ARCHITECTURE §11"

VISION_MODEL_NAME = "example-vision-model"
TEXT_MODEL_NAME = "example-text-model"

INVENTED_TEXT = "Invented letter to Erika Beispiel"
LLM_RESULT = LlmResult(
    text=INVENTED_TEXT,
    input_tokens=12,
    output_tokens=34,
    end_reason=LlmAnswerEndReason.COMPLETE,
)


class _SlowProvider:
    # Answers only after one second, so a missing time limit fails a test and
    # does not block it. `call_started` tells a test that the call is running.
    def __init__(self) -> None:
        self.call_started = asyncio.Event()

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        self.call_started.set()
        await asyncio.sleep(1)
        return LLM_RESULT


def _create_client(provider: LlmProvider, *, timeout_seconds: float = 60) -> LlmClient:
    return LlmClient(
        primary=LlmModels(
            provider=provider,
            provider_name="example_provider",
            vision_model_name=VISION_MODEL_NAME,
            text_model_name=TEXT_MODEL_NAME,
        ),
        fallback=None,
        timeout_seconds=timeout_seconds,
    )


def _build_settings(**changed_values: object) -> Settings:
    # These values are always set here, so the environment of this computer
    # cannot change a test.
    llm_values: dict[str, object] = {
        "llm_provider": "fake",
        "llm_model_vision": VISION_MODEL_NAME,
        "llm_model_text": TEXT_MODEL_NAME,
        "llm_fallback_provider": None,
        "llm_fallback_model_vision": None,
        "llm_fallback_model_text": None,
        "llm_timeout_seconds": 60,
        "google_cloud_project": None,
        "google_cloud_location": None,
        "google_cloud_credentials_json": None,
    }
    return load_settings(environment_file=None).model_copy(
        update=llm_values | changed_values
    )


def test_every_prompt_step_has_a_choice_of_model() -> None:
    allure.dynamic.story(MODEL_CHOICE_STORY)

    # A new step without a choice fails here, not at the first real call.
    assert set(MODEL_PURPOSE_BY_PROMPT_STEP) == set(PromptStep)


@pytest.mark.parametrize(
    ("prompt_step", "expected_model_name"),
    [
        (PromptStep.LETTER_READING, VISION_MODEL_NAME),
        (PromptStep.TRANSLATION, TEXT_MODEL_NAME),
        (PromptStep.AUTHORITY_RECOGNITION, TEXT_MODEL_NAME),
        (PromptStep.EXPLANATION, TEXT_MODEL_NAME),
        (PromptStep.REPLY_PREVIEW, TEXT_MODEL_NAME),
        (PromptStep.REPLY_CHAT_ANSWER, TEXT_MODEL_NAME),
        (PromptStep.EXPLANATION_CHAT, TEXT_MODEL_NAME),
        (PromptStep.GERMAN_LETTER, TEXT_MODEL_NAME),
    ],
)
async def test_client_sends_request_to_the_model_of_the_step(
    prompt_step: PromptStep, expected_model_name: str
) -> None:
    allure.dynamic.story(MODEL_CHOICE_STORY)

    # Arrange: the first model refuses, so the fallback gets the same request.
    primary_provider = FakeLlmProvider([LlmRequestRefusedError("Refused."), LLM_RESULT])
    fallback_provider = FakeLlmProvider([LLM_RESULT])
    client = LlmClient(
        primary=LlmModels(
            provider=primary_provider,
            provider_name="example_provider",
            vision_model_name=VISION_MODEL_NAME,
            text_model_name=TEXT_MODEL_NAME,
        ),
        fallback=LlmModels(
            provider=fallback_provider,
            provider_name="fallback_provider",
            vision_model_name=f"fallback-{VISION_MODEL_NAME}",
            text_model_name=f"fallback-{TEXT_MODEL_NAME}",
        ),
        timeout_seconds=60,
    )
    request = create_tool_request()

    # Act
    client_result = await client.generate_answer(
        prompt_step, request, lambda llm_result: llm_result.text
    )
    single_result = await client.send_single_request(prompt_step, request)

    # Assert: the result names who was asked, for `token_usages`.
    assert client_result.answer == INVENTED_TEXT
    assert [(call.provider_name, call.model_name) for call in client_result.calls] == [
        ("example_provider", expected_model_name),
        ("fallback_provider", f"fallback-{expected_model_name}"),
    ]
    assert fallback_provider.received_requests == [request]
    assert fallback_provider.received_model_names == [f"fallback-{expected_model_name}"]
    # The single call goes only to the first model.
    assert single_result == LLM_RESULT
    assert primary_provider.received_requests == [request, request]
    assert primary_provider.received_model_names == [expected_model_name] * 2


async def test_client_refuses_the_step_that_makes_no_model_call() -> None:
    allure.dynamic.story("RAG §7.10")
    provider = FakeLlmProvider([LLM_RESULT])
    client = _create_client(provider)
    step = PromptStep.MCP_EXPLAIN_OFFICIAL_TOPIC

    with pytest.raises(ValueError, match="mcp_explain_official_topic makes no model"):
        await client.send_single_request(step, create_tool_request())
    with pytest.raises(ValueError, match="mcp_explain_official_topic makes no model"):
        await client.generate_answer(step, create_tool_request(), lambda _: "")

    assert provider.received_requests == []


async def test_client_raises_unavailable_error_when_the_call_takes_too_long() -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)
    client = _create_client(_SlowProvider(), timeout_seconds=0.01)

    with pytest.raises(LlmProviderUnavailableError, match="time limit"):
        await client.send_single_request(PromptStep.TRANSLATION, create_tool_request())


async def test_client_passes_on_a_cancellation_from_outside() -> None:
    allure.dynamic.story(TIME_LIMIT_STORY)

    # Arrange: the call is running and is far away from its time limit.
    provider = _SlowProvider()
    running_call = asyncio.create_task(
        _create_client(provider).send_single_request(
            PromptStep.TRANSLATION, create_tool_request()
        )
    )
    await provider.call_started.wait()

    # Act: for example, the worker stops.
    running_call.cancel()
    outcomes = await asyncio.gather(running_call, return_exceptions=True)

    # Assert
    assert [type(outcome) for outcome in outcomes] == [asyncio.CancelledError]


@pytest.mark.parametrize(
    "provider_error",
    [
        LlmProviderUnavailableError("The provider is busy."),
        LlmRequestRefusedError("The provider refused the request."),
    ],
    ids=["unavailable", "refused"],
)
async def test_client_passes_on_errors_of_the_provider_unchanged(
    provider_error: LlmProviderError,
) -> None:
    allure.dynamic.story("RULES §7")
    client = _create_client(FakeLlmProvider([provider_error]))

    with pytest.raises(LlmProviderError) as raised:
        await client.send_single_request(PromptStep.TRANSLATION, create_tool_request())

    assert raised.value is provider_error


async def test_printed_client_and_result_show_no_content() -> None:
    allure.dynamic.story(PRIVACY_STORY)
    client = _create_client(FakeLlmProvider([LLM_RESULT]))

    client_result = await client.send_single_request(
        PromptStep.TRANSLATION, create_tool_request()
    )

    printed_objects = repr((client, client_result))
    assert INVENTED_TEXT not in printed_objects
    # The harmless values stay visible, so an error is still easy to find.
    assert "input_tokens=12" in printed_objects


async def test_error_text_of_the_time_limit_shows_no_content() -> None:
    allure.dynamic.story(PRIVACY_STORY)
    client = _create_client(_SlowProvider(), timeout_seconds=0.01)

    with pytest.raises(LlmProviderUnavailableError) as raised:
        await client.send_single_request(PromptStep.TRANSLATION, create_tool_request())

    # The whole text is fixed, so nothing of a request can be in it.
    assert str(raised.value) == "The LLM call was longer than its time limit."


async def test_build_llm_client_uses_the_time_limit_of_the_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    monkeypatch.setattr(client_module, "FakeLlmProvider", _SlowProvider)
    # The real setting is a whole number; the small one saves waiting time.
    client = build_llm_client(_build_settings(llm_timeout_seconds=0.01))

    with pytest.raises(LlmProviderUnavailableError, match="time limit"):
        await client.send_single_request(PromptStep.TRANSLATION, create_tool_request())


async def test_build_llm_client_uses_both_model_names_of_the_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    refusal = LlmRequestRefusedError("The provider refused the request.")
    provider = FakeLlmProvider([refusal, LLM_RESULT, refusal, LLM_RESULT])
    monkeypatch.setattr(client_module, "FakeLlmProvider", lambda: provider)

    client = build_llm_client(
        _build_settings(
            llm_fallback_provider="fake",
            llm_fallback_model_vision="fallback-vision",
            llm_fallback_model_text="fallback-text",
        )
    )
    for prompt_step in (PromptStep.LETTER_READING, PromptStep.EXPLANATION):
        client_result = await client.generate_answer(
            prompt_step, create_tool_request(), lambda llm_result: llm_result.text
        )
        assert [call.provider_name for call in client_result.calls] == ["fake", "fake"]
        assert [call.used_fallback for call in client_result.calls] == [False, True]

    assert provider.received_model_names == [
        VISION_MODEL_NAME,
        "fallback-vision",
        TEXT_MODEL_NAME,
        "fallback-text",
    ]


async def test_build_llm_client_has_no_fallback_without_its_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    provider = FakeLlmProvider([LlmRequestRefusedError("Refused."), LLM_RESULT])
    monkeypatch.setattr(client_module, "FakeLlmProvider", lambda: provider)

    client = build_llm_client(_build_settings())
    with pytest.raises(LlmStepUnavailableError) as raised:
        await client.generate_answer(
            PromptStep.EXPLANATION, create_tool_request(), lambda _: ""
        )

    assert len(raised.value.calls) == 1
    assert provider.received_model_names == [TEXT_MODEL_NAME]


@pytest.mark.parametrize(
    ("missing_fields", "expected_message"),
    [
        (["llm_provider"], "Missing settings: LLM_PROVIDER."),
        (["llm_model_vision"], "Missing settings: LLM_MODEL_VISION."),
        (["llm_model_text"], "Missing settings: LLM_MODEL_TEXT."),
        (
            ["llm_provider", "llm_model_vision", "llm_model_text"],
            "Missing settings: LLM_PROVIDER, LLM_MODEL_VISION, LLM_MODEL_TEXT.",
        ),
    ],
)
def test_build_llm_client_names_only_the_missing_settings(
    missing_fields: list[str], expected_message: str
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    settings = _build_settings(**dict.fromkeys(missing_fields))

    with pytest.raises(InvalidSettingsError) as raised:
        build_llm_client(settings)

    assert str(raised.value) == expected_message


def test_build_llm_client_needs_google_cloud_only_for_the_real_provider() -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # The fake starts without them.
    build_llm_client(_build_settings())

    with pytest.raises(InvalidSettingsError) as raised:
        build_llm_client(_build_settings(llm_provider="vertex_gemini"))

    assert str(raised.value) == (
        "Missing settings: GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, "
        "GOOGLE_CLOUD_CREDENTIALS_JSON."
    )


async def test_build_llm_client_uses_the_location_of_the_text_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §9.2")

    # Arrange: record the access that the provider asks a client for.
    used_accesses: list[GoogleCloudAccess] = []

    def refuse_client(access: GoogleCloudAccess) -> None:
        used_accesses.append(access)
        raise TimeoutError

    monkeypatch.setattr(client_module, "get_google_cloud_client", refuse_client)
    client = build_llm_client(
        _build_settings(
            llm_provider="vertex_gemini",
            google_cloud_project=SecretStr(PROJECT_ID),
            google_cloud_credentials_json=SecretStr(build_credentials_text()),
            google_cloud_location="eu",
            embedding_location="europe-west4",
        )
    )

    # Act
    with pytest.raises(LlmProviderUnavailableError):
        await client.send_single_request(PromptStep.TRANSLATION, create_tool_request())

    # Assert
    assert used_accesses == [build_access("eu")]
