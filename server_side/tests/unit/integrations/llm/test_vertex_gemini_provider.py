"""Unit tests: the Gemini provider for text and images (T-149, T-150).

The real package of Google builds every request; only the network is fake. All
texts are invented.
"""

import base64
import dataclasses
from collections.abc import Mapping

import allure
import httpx
import pytest

from app.features.letters.schemas import (
    AuthorityRecognitionAnswer,
    LetterExplanationAnswer,
    LetterReadingAnswer,
    LetterTranslationAnswer,
)
from app.features.replies.schemas import (
    GermanLetterAnswer,
    ReplyChatAnswer,
    ReplyPreviewAnswer,
)
from app.integrations.google_cloud import GoogleCloudClient
from app.integrations.llm import client as client_module
from app.integrations.llm.answers import LlmAnswer, build_answer_json_schema
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmAssistantMessage,
    LlmImagePart,
    LlmImageType,
    LlmProvider,
    LlmProviderError,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmRequestRefusedError,
    LlmResult,
    LlmTextPart,
    LlmThinkingEffort,
    LlmToolResultsMessage,
    LlmUserMessage,
)
from app.integrations.llm.call_results import LlmStepFailedError
from app.integrations.llm.client import LlmClient, LlmModels
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.providers.vertex_gemini import (
    THINKING_LEVEL_BY_EFFORT,
    VertexGeminiLlmProvider,
)
from app.tool_registry import TOOL_NAMES_BY_STEP, tool_registry
from tests.support.fake_google_cloud import (
    LETTER_TEXT,
    SECRET_MARKER,
    FakeTransport,
    build_error_response,
    create_fake_client,
    read_everything_of,
)
from tests.support.llm_tool_messages import (
    create_tool_call,
    create_tool_request,
    create_tool_result,
    create_user_message,
)

pytestmark = [allure.feature("server")]

PROVIDER_STORY = "RAG §2"
SETTINGS_STORY = "RAG §7.3"
TOOL_STORY = "ARCHITECTURE §7.11"
PRIVACY_STORY = "RULES §8"

MODEL_NAME = "example-model"
COUNTS = {"promptTokenCount": 100, "candidatesTokenCount": 20, "totalTokenCount": 120}


def _build_request(**changes: object) -> LlmRequest:
    request = LlmRequest(
        system_prompt="Erkläre den Brief.",
        messages=(create_user_message(LETTER_TEXT),),
        answer_json_schema=None,
        temperature=0.1,
        max_output_tokens=500,
        thinking_effort=LlmThinkingEffort.LOW,
    )
    return dataclasses.replace(request, **changes)  # type: ignore[arg-type]


def _build_answer(
    *parts: Mapping[str, object],
    finish_reason: str | None = "STOP",
    counts: Mapping[str, int] | None = COUNTS,
) -> httpx.Response:
    candidate: dict[str, object] = {"content": {"role": "model", "parts": list(parts)}}
    if finish_reason is not None:
        candidate["finishReason"] = finish_reason
    answer: dict[str, object] = {"candidates": [candidate]}
    if counts is not None:
        answer["usageMetadata"] = counts
    return httpx.Response(200, json=answer)


def _create_provider(client: GoogleCloudClient) -> LlmProvider:
    return VertexGeminiLlmProvider(get_client=lambda: client.sdk_client)


async def _send(
    answer: httpx.Response | Exception, request: LlmRequest | None = None
) -> tuple[LlmResult, FakeTransport]:
    transport = FakeTransport([answer])
    provider = _create_provider(create_fake_client(transport))
    result = await provider.generate_answer(request or _build_request(), MODEL_NAME)
    return result, transport


async def _read_sent_config(request: LlmRequest) -> dict[str, object]:
    _, transport = await _send(_build_answer({"text": "Ja."}), request)
    config = transport.read_sent_body()["generationConfig"]
    assert isinstance(config, dict)
    return config


# What the model gets.


async def test_provider_sends_prompt_text_and_settings() -> None:
    allure.dynamic.story(SETTINGS_STORY)

    _, transport = await _send(_build_answer({"text": "Ja."}))

    (request,) = transport.requests
    assert request.url.path.endswith(f"/models/{MODEL_NAME}:generateContent")
    body = transport.read_sent_body()
    assert body["contents"] == [{"role": "user", "parts": [{"text": LETTER_TEXT}]}]
    # Nothing else goes to the provider, such as a tool or a schema.
    assert body["systemInstruction"] == {
        "role": "user",
        "parts": [{"text": "Erkläre den Brief."}],
    }
    # The package writes some names with an underscore. Google reads both forms.
    assert body["generationConfig"] == {
        "temperature": 0.1,
        "maxOutputTokens": 500,
        "thinkingConfig": {"thinking_level": "LOW"},
    }
    assert set(body) == {"contents", "systemInstruction", "generationConfig"}


async def test_provider_never_goes_on_with_an_answer_by_itself() -> None:
    allure.dynamic.story(PROVIDER_STORY)
    # With this token, the package itself could send a second paid request.
    unfinished_answer = {
        "candidates": [
            {
                "content": {"role": "model", "parts": [{"text": "Ja"}]},
                "finishReason": "CONTINUATION",
                "continuationToken": base64.b64encode(b"next").decode(),
            }
        ],
        "usageMetadata": COUNTS,
    }
    transport = FakeTransport(
        [httpx.Response(200, json=unfinished_answer), _build_answer({"text": " Ende"})]
    )
    provider = _create_provider(create_fake_client(transport))

    result = await provider.generate_answer(_build_request(), MODEL_NAME)

    assert len(transport.requests) == 1
    assert result.end_reason == LlmAnswerEndReason.OUTPUT_LIMIT_REACHED


@pytest.mark.parametrize(
    ("effort", "expected_level"),
    [(LlmThinkingEffort.LOW, "LOW"), (LlmThinkingEffort.MEDIUM, "MEDIUM")],
)
async def test_provider_translates_the_thinking_effort(
    effort: LlmThinkingEffort, expected_level: str
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    config = await _read_sent_config(_build_request(thinking_effort=effort))

    assert config["thinkingConfig"] == {"thinking_level": expected_level}


def test_every_thinking_effort_has_a_level() -> None:
    allure.dynamic.story(SETTINGS_STORY)

    assert set(THINKING_LEVEL_BY_EFFORT) == set(LlmThinkingEffort)


async def test_provider_sends_images_in_the_order_of_the_pages() -> None:
    allure.dynamic.story("RAG §7.7")
    pages = [
        (LlmImageType.JPEG, b"first page"),
        (LlmImageType.PNG, b"second page"),
        (LlmImageType.JPEG, b"third page"),
    ]
    message = LlmUserMessage(
        parts=(
            LlmTextPart(text="Lies."),
            *(
                LlmImagePart(image_type=image_type, image_content=image_content)
                for image_type, image_content in pages
            ),
        )
    )

    _, transport = await _send(
        _build_answer({"text": "Ja."}), _build_request(messages=(message,))
    )

    sent_images = [
        {
            "inlineData": {
                "data": base64.urlsafe_b64encode(image_content).decode(),
                "mime_type": image_type.value,
            }
        }
        for image_type, image_content in pages
    ]
    assert transport.read_sent_body()["contents"] == [
        {"role": "user", "parts": [{"text": "Lies."}, *sent_images]}
    ]


@pytest.mark.parametrize(
    "answer_class",
    [
        LetterReadingAnswer,
        LetterTranslationAnswer,
        AuthorityRecognitionAnswer,
        LetterExplanationAnswer,
        ReplyPreviewAnswer,
        ReplyChatAnswer,
        GermanLetterAnswer,
    ],
)
async def test_provider_sends_our_json_schema_unchanged(
    answer_class: type[LlmAnswer],
) -> None:
    allure.dynamic.story("RAG §7.5")
    json_schema = build_answer_json_schema(answer_class)

    config = await _read_sent_config(_build_request(answer_json_schema=json_schema))

    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == json_schema


@pytest.mark.parametrize("prompt_step", TOOL_NAMES_BY_STEP)
async def test_provider_sends_our_tool_definitions_unchanged(
    prompt_step: PromptStep,
) -> None:
    allure.dynamic.story("RAG §7.8")
    tools = tool_registry.get_step_tools(prompt_step).build_llm_tool_definitions()

    _, transport = await _send(
        _build_answer({"text": "Ja."}), create_tool_request(tools=tools)
    )

    assert transport.read_sent_body()["tools"] == [
        {
            "functionDeclarations": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters_json_schema": tool.input_json_schema,
                }
                for tool in tools
            ]
        }
    ]


@pytest.mark.parametrize(("is_allowed", "mode"), [(True, "AUTO"), (False, "NONE")])
async def test_provider_says_whether_the_model_may_call_a_tool(
    is_allowed: bool, mode: str
) -> None:
    allure.dynamic.story(TOOL_STORY)

    _, transport = await _send(
        _build_answer({"text": "Ja."}),
        create_tool_request(tool_calls_allowed=is_allowed),
    )

    assert transport.read_sent_body()["toolConfig"] == {
        "functionCallingConfig": {"mode": mode}
    }


async def test_provider_sends_the_calls_back_with_signature_and_results() -> None:
    allure.dynamic.story(TOOL_STORY)

    # Arrange: two calls. Only the first one has a signature, and the second
    # tool failed.
    signed_call = dataclasses.replace(
        create_tool_call("call-1"), provider_signature=b"signature"
    )
    request = create_tool_request(
        LlmAssistantMessage(
            text="Ich suche.", tool_calls=(signed_call, create_tool_call("call-2"))
        ),
        LlmToolResultsMessage(
            tool_results=(
                create_tool_result("call-1"),
                dataclasses.replace(create_tool_result("call-2"), is_error=True),
            )
        ),
    )

    # Act
    _, transport = await _send(_build_answer({"text": "Ja."}), request)

    # Assert
    contents = transport.read_sent_body()["contents"]
    assert isinstance(contents, list)
    call = {"name": "look_up_topic", "args": {"topic": "invented"}}
    assert contents[1:] == [
        {
            "role": "model",
            "parts": [
                {"text": "Ich suche."},
                {
                    "functionCall": {"id": "call-1", **call},
                    "thoughtSignature": base64.urlsafe_b64encode(b"signature").decode(),
                },
                {"functionCall": {"id": "call-2", **call}},
            ],
        },
        {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "id": call_id,
                        "name": "look_up_topic",
                        "response": {key: "Invented result"},
                    }
                }
                for call_id, key in (("call-1", "output"), ("call-2", "error"))
            ],
        },
    ]


# The end of an answer.


@pytest.mark.parametrize(
    ("finish_reason", "text", "expected_end"),
    [
        ("STOP", "Ja.", LlmAnswerEndReason.COMPLETE),
        ("STOP", "", LlmAnswerEndReason.UNUSABLE),
        ("STOP", " \n", LlmAnswerEndReason.UNUSABLE),
        ("MAX_TOKENS", "Ja", LlmAnswerEndReason.OUTPUT_LIMIT_REACHED),
        ("MAX_TOKENS", "", LlmAnswerEndReason.OUTPUT_LIMIT_REACHED),
        ("CONTINUATION", "Ja", LlmAnswerEndReason.OUTPUT_LIMIT_REACHED),
        ("SAFETY", "", LlmAnswerEndReason.REFUSED),
        ("RECITATION", "Ja", LlmAnswerEndReason.REFUSED),
        ("LANGUAGE", "", LlmAnswerEndReason.REFUSED),
        ("BLOCKLIST", "", LlmAnswerEndReason.REFUSED),
        ("PROHIBITED_CONTENT", "", LlmAnswerEndReason.REFUSED),
        ("SPII", "", LlmAnswerEndReason.REFUSED),
        ("ESCALATION", "", LlmAnswerEndReason.REFUSED),
        ("MODEL_ARMOR", "", LlmAnswerEndReason.REFUSED),
        ("OTHER", "Ja.", LlmAnswerEndReason.UNUSABLE),
        ("MALFORMED_FUNCTION_CALL", "", LlmAnswerEndReason.UNUSABLE),
        ("UNEXPECTED_TOOL_CALL", "", LlmAnswerEndReason.UNUSABLE),
        ("FINISH_REASON_UNSPECIFIED", "Ja.", LlmAnswerEndReason.UNUSABLE),
        # The model has not said that it finished.
        (None, "Ja.", LlmAnswerEndReason.UNUSABLE),
        # A value that Google invents tomorrow.
        (f"NEW_{SECRET_MARKER}", "Ja.", LlmAnswerEndReason.UNUSABLE),
    ],
)
@pytest.mark.filterwarnings("ignore:NEW_.* is not a valid FinishReason")
async def test_every_finish_reason_has_a_fixed_end(
    finish_reason: str | None,
    text: str,
    expected_end: LlmAnswerEndReason,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PROVIDER_STORY)

    with caplog.at_level("DEBUG", logger="app"):
        result, _ = await _send(
            _build_answer({"text": text}, finish_reason=finish_reason)
        )

    assert result == LlmResult(
        text=text, input_tokens=100, output_tokens=20, end_reason=expected_end
    )
    # An unusable answer leaves a line, but never a text of the provider.
    assert len(caplog.records) == (expected_end == LlmAnswerEndReason.UNUSABLE)
    assert SECRET_MARKER not in str([vars(record) for record in caplog.records])


@pytest.mark.parametrize(
    ("answer", "expected_end"),
    [
        (
            {"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}},
            LlmAnswerEndReason.REFUSED,
        ),
        ({"promptFeedback": {}}, LlmAnswerEndReason.UNUSABLE),
        ({"candidates": []}, LlmAnswerEndReason.UNUSABLE),
        ({"candidates": [{"finishReason": "STOP"}]}, LlmAnswerEndReason.UNUSABLE),
        (
            {"candidates": [{"finishReason": "STOP", "content": {"role": "model"}}]},
            LlmAnswerEndReason.UNUSABLE,
        ),
    ],
    ids=["blocked_prompt", "no_reason", "no_candidate", "no_content", "no_parts"],
)
async def test_an_answer_without_text_has_a_fixed_end(
    answer: dict[str, object], expected_end: LlmAnswerEndReason
) -> None:
    allure.dynamic.story(PROVIDER_STORY)
    # A blocked prompt was read, so it has only this count.
    counts = {"promptTokenCount": 100, "totalTokenCount": 100}

    result, _ = await _send(
        httpx.Response(200, json=answer | {"usageMetadata": counts})
    )

    assert result == LlmResult(
        text="", input_tokens=100, output_tokens=0, end_reason=expected_end
    )


async def test_the_hidden_thinking_is_no_part_of_the_text() -> None:
    allure.dynamic.story(PROVIDER_STORY)

    result, _ = await _send(
        _build_answer(
            {"text": "Ich denke nach.", "thought": True},
            {"text": "Die Frist ist "},
            {"text": "der 4. Januar."},
        )
    )

    assert result.text == "Die Frist ist der 4. Januar."
    assert "Januar" not in repr(result)


# Tool calls.


async def test_provider_reads_tool_calls_with_id_input_and_signature() -> None:
    allure.dynamic.story(TOOL_STORY)
    signature = base64.b64encode(b"signature").decode()

    result, _ = await _send(
        _build_answer(
            {
                "functionCall": {"id": "a", "name": "one", "args": {"query": "Frist"}},
                "thoughtSignature": signature,
            },
            {"functionCall": {"name": "two"}},
            {"functionCall": {"name": "two"}},
        ),
        create_tool_request(),
    )

    assert result.end_reason == LlmAnswerEndReason.TOOL_CALLS_REQUESTED
    assert [call.tool_name for call in result.tool_calls] == ["one", "two", "two"]
    assert [call.tool_input for call in result.tool_calls] == [
        {"query": "Frist"},
        {},
        {},
    ]
    assert [call.provider_signature for call in result.tool_calls] == [
        b"signature",
        None,
        None,
    ]
    # A missing id gets a new one, because the result needs it.
    call_ids = [call.call_id for call in result.tool_calls]
    assert call_ids[0] == "a"
    assert all(call_ids)
    assert len(set(call_ids)) == 3


@pytest.mark.parametrize(
    ("call", "finish_reason", "is_allowed", "expected_end"),
    [
        # The limit can cut off the input of a call in the middle.
        (
            {"name": "one"},
            "MAX_TOKENS",
            True,
            LlmAnswerEndReason.OUTPUT_LIMIT_REACHED,
        ),
        ({"name": "one"}, "SAFETY", True, LlmAnswerEndReason.REFUSED),
        # In the last round the model must answer.
        ({"name": "one"}, "STOP", False, LlmAnswerEndReason.UNUSABLE),
        ({"args": {}}, "STOP", True, LlmAnswerEndReason.UNUSABLE),
    ],
    ids=["cut_off", "refused", "not_allowed", "no_name"],
)
async def test_provider_never_returns_a_tool_call_that_must_not_run(
    call: dict[str, object],
    finish_reason: str,
    is_allowed: bool,
    expected_end: LlmAnswerEndReason,
) -> None:
    allure.dynamic.story(TOOL_STORY)

    result, _ = await _send(
        _build_answer(
            {"text": "Ja."}, {"functionCall": call}, finish_reason=finish_reason
        ),
        create_tool_request(tool_calls_allowed=is_allowed),
    )

    assert result.end_reason == expected_end
    assert result.tool_calls == ()


async def test_two_rounds_with_several_calls_keep_ids_and_signatures() -> None:
    allure.dynamic.story(TOOL_STORY)

    # Arrange: the model gives no ids. The signatures hold every byte, also those
    # that the two forms of base64 write in another way.
    signatures = [bytes(range(256)), b"\xfb\xff\xfe second"]
    rounds = [
        _build_answer(
            {
                "functionCall": {"name": "one", "args": {"round": number}},
                "thoughtSignature": base64.b64encode(signature).decode(),
            },
            {"functionCall": {"name": "two"}},
        )
        for number, signature in enumerate(signatures)
    ]
    transport = FakeTransport([*rounds, _build_answer({"text": "Fertig."})])
    provider = _create_provider(create_fake_client(transport))
    request = create_tool_request()

    # Act: each result goes back with the calls that the provider gave us.
    call_ids: list[str] = []
    for _ in signatures:
        result = await provider.generate_answer(request, MODEL_NAME)
        call_ids += [call.call_id for call in result.tool_calls]
        request = dataclasses.replace(
            request,
            messages=(
                *request.messages,
                LlmAssistantMessage(text=result.text, tool_calls=result.tool_calls),
                LlmToolResultsMessage(
                    tool_results=tuple(
                        create_tool_result(call.call_id, tool_name=call.tool_name)
                        for call in result.tool_calls
                    )
                ),
            ),
        )
    final_result = await provider.generate_answer(request, MODEL_NAME)

    # Assert
    assert final_result.text == "Fertig."
    assert len(call_ids) == 4
    assert len(set(call_ids)) == 4
    contents = transport.read_sent_body(2)["contents"]
    assert isinstance(contents, list)
    sent_calls = [part for content in contents[1::2] for part in content["parts"]]
    sent_results = [part for content in contents[2::2] for part in content["parts"]]
    assert [part["functionCall"]["id"] for part in sent_calls] == call_ids
    assert [part["functionResponse"]["id"] for part in sent_results] == call_ids
    assert [
        base64.urlsafe_b64decode(part["thoughtSignature"])
        for part in sent_calls
        if "thoughtSignature" in part
    ] == signatures


# The tokens.


@pytest.mark.parametrize(
    ("counts", "expected_tokens", "is_complete"),
    [
        (COUNTS, (100, 20), True),
        # We pay for the thinking too.
        (
            COUNTS | {"thoughtsTokenCount": 300, "totalTokenCount": 420},
            (100, 320),
            True,
        ),
        # Everything went into the thinking. A count of 0 is left out.
        (
            {
                "promptTokenCount": 100,
                "thoughtsTokenCount": 16,
                "totalTokenCount": 116,
            },
            (100, 16),
            True,
        ),
        (None, (0, 0), False),
        ({}, (0, 0), False),
        ({"candidatesTokenCount": 20, "totalTokenCount": 120}, (0, 20), False),
        ({"promptTokenCount": 100, "totalTokenCount": 120}, (100, 0), False),
        ({"promptTokenCount": 100, "candidatesTokenCount": 20}, (100, 20), False),
    ],
    ids=[
        "normal",
        "thinking",
        "only_thinking",
        "no_usage",
        "empty_usage",
        "no_input",
        "no_output",
        "no_total",
    ],
)
async def test_provider_marks_missing_token_counts(
    counts: dict[str, int] | None, expected_tokens: tuple[int, int], is_complete: bool
) -> None:
    allure.dynamic.story("RULES §6")

    result, _ = await _send(_build_answer({"text": "Ja."}, counts=counts))

    assert (result.input_tokens, result.output_tokens) == expected_tokens
    assert result.token_counts_complete == is_complete


# The errors.


@pytest.mark.parametrize(
    ("answer", "expected_error", "expected_text"),
    [
        *(
            (build_error_response(status), LlmRequestRefusedError, f"status {status}")
            for status in (400, 401, 403, 404)
        ),
        *(
            (
                build_error_response(status),
                LlmProviderUnavailableError,
                f"status {status}",
            )
            for status in (408, 429, 500, 503)
        ),
        (
            httpx.ConnectError(LETTER_TEXT),
            LlmProviderUnavailableError,
            "ConnectError",
        ),
        (httpx.ReadTimeout(LETTER_TEXT), LlmProviderUnavailableError, "ReadTimeout"),
        # A good status, but the text is no JSON.
        (httpx.Response(200, text=LETTER_TEXT), LlmProviderUnavailableError, ""),
    ],
    ids=lambda value: f"{value.status_code}" if type(value) is httpx.Response else None,
)
async def test_provider_raises_our_error_without_a_word_of_the_provider(
    answer: httpx.Response | Exception,
    expected_error: type[LlmProviderError],
    expected_text: str,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    transport = FakeTransport([answer, _build_answer({"text": "Ja."})])
    provider = _create_provider(create_fake_client(transport))

    with pytest.raises(LlmProviderError) as raised:
        await provider.generate_answer(_build_request(), MODEL_NAME)

    assert type(raised.value) is expected_error
    assert expected_text in str(raised.value)
    # Nothing secret in the text, the traceback or an error behind it.
    assert SECRET_MARKER not in read_everything_of(raised.value)
    assert raised.value.__context__ is None
    # And no second try, which would cost money again.
    assert len(transport.requests) == 1


async def test_provider_raises_our_error_when_the_request_cannot_be_built() -> None:
    allure.dynamic.story(PRIVACY_STORY)

    # The package of Google refuses this schema before it sends anything.
    transport = FakeTransport()
    provider = _create_provider(create_fake_client(transport))
    request = _build_request(answer_json_schema={"type": {LETTER_TEXT}})

    with pytest.raises(LlmRequestRefusedError) as raised:
        await provider.generate_answer(request, MODEL_NAME)

    assert SECRET_MARKER not in read_everything_of(raised.value)
    assert transport.requests == []


@pytest.mark.parametrize(
    ("answer", "is_free"),
    [
        *((build_error_response(status), True) for status in (400, 429, 500, 503)),
        # The model can have worked, so nobody knows the cost.
        *((build_error_response(status), False) for status in (408, 499, 504)),
        (httpx.ConnectError(LETTER_TEXT), False),
        (httpx.ReadTimeout(LETTER_TEXT), False),
        (httpx.Response(200, text=LETTER_TEXT), False),
    ],
    ids=lambda value: f"{value.status_code}" if type(value) is httpx.Response else None,
)
async def test_failed_call_is_complete_only_when_google_charges_nothing(
    answer: httpx.Response | Exception,
    is_free: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("MEMORY D-346 (free errors)")
    monkeypatch.setattr(client_module, "RETRY_PAUSE_SECONDS", (0.0, 0.0))

    # The real client, so this is what `token_usages` gets during an outage.
    provider = _create_provider(create_fake_client(FakeTransport([answer] * 2)))
    client = LlmClient(
        primary=LlmModels(
            provider=provider,
            provider_name="vertex_gemini",
            vision_model_name=MODEL_NAME,
            text_model_name=MODEL_NAME,
        ),
        fallback=None,
        timeout_seconds=180.0,
    )

    with pytest.raises(LlmStepFailedError) as raised:
        await client.generate_answer(
            PromptStep.TRANSLATION, _build_request(), lambda llm_result: llm_result.text
        )

    assert raised.value.calls
    assert {
        (call.input_tokens, call.output_tokens, call.token_counts_complete)
        for call in raised.value.calls
    } == {(0, 0, is_free)}
