"""Unit tests for the invented answers of `LLM_PROVIDER=fake` (TASKS T-358).

Each answer goes the way of a real one: through the client, and then through
the reader of its step, which checks it against the letter.
"""

from collections.abc import Callable
from datetime import date

import allure
import pytest

from app.core.config import InvalidSettingsError, Settings, load_settings
from app.features.letters.authority_recognition import read_authority_answer
from app.features.letters.letter_explanation import read_explanation_answer
from app.features.letters.letter_reading import read_letter_answer
from app.features.letters.letter_translation import read_translation_answer
from app.features.letters.schemas import (
    AuthorityRecognitionResult,
    LetterExplanationResult,
    LetterReadingResult,
    LetterTranslationResult,
)
from app.features.replies.german_letter import read_german_letter_answer
from app.features.replies.reply_chat_answer import read_chat_answer
from app.features.replies.reply_preview import read_reply_preview_answer
from app.features.replies.schemas import (
    GermanLetterResult,
    ReplyChatAnswerResult,
    ReplyPreviewResult,
)
from app.integrations.llm.base import (
    LlmProvider,
    LlmRequest,
    LlmResult,
    LlmTextPart,
    LlmUserMessage,
)
from app.integrations.llm.client import (
    MODEL_PURPOSE_BY_PROMPT_STEP,
    build_llm_client,
)
from app.integrations.llm.prompt_files import (
    PROMPT_FILES_DIRECTORY,
    PromptStep,
    load_prompt_file,
)
from app.integrations.llm.providers.fake import FakeLlmProvider
from app.integrations.llm.providers.fake_step_answers import (
    FAKE_LETTER_TEXT,
    FAKE_STEP_ANSWERS,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
FAKE_STORY = "ARCHITECTURE §8"
SETTINGS_STORY = "ARCHITECTURE §11.1"


def _create_request(system_prompt: str) -> LlmRequest:
    return LlmRequest(
        system_prompt=system_prompt,
        messages=(LlmUserMessage(parts=(LlmTextPart(text="Invented text"),)),),
        answer_json_schema=None,
        temperature=0.2,
        max_output_tokens=1000,
    )


def _build_settings(**changed_values: object) -> Settings:
    # These values are always set here, so the environment of this computer
    # cannot change a test.
    llm_values: dict[str, object] = {
        "llm_provider": "fake",
        "llm_model_vision": "invented-vision-model",
        "llm_model_text": "invented-text-model",
        "llm_fallback_provider": None,
        "llm_fallback_model_vision": None,
        "llm_fallback_model_text": None,
    }
    return load_settings(environment_file=None).model_copy(
        update=llm_values | changed_values
    )


def _has_prompt_file(prompt_step: PromptStep) -> bool:
    return any(PROMPT_FILES_DIRECTORY.glob(f"{prompt_step}_v*.md"))


async def _read_step_answer[AnswerType](
    prompt_step: PromptStep,
    read_answer: Callable[[LlmResult], AnswerType],
    version_number: int = 1,
) -> AnswerType:
    # The whole way of the app: settings, client, provider, reader of the step.
    prompt_file = load_prompt_file(prompt_step, version_number)
    client_result = await build_llm_client(_build_settings()).generate_answer(
        prompt_step, _create_request(prompt_file.text), read_answer
    )
    # One call: the first answer was good, so there was no second try.
    assert len(client_result.calls) == 1
    assert client_result.answer is not None
    return client_result.answer


async def _read_preview() -> ReplyPreviewResult:
    return await _read_step_answer(PromptStep.REPLY_PREVIEW, read_reply_preview_answer)


def test_every_step_with_a_model_and_a_prompt_has_an_answer() -> None:
    allure.dynamic.story(FAKE_STORY)
    steps_with_a_model = {
        prompt_step
        for prompt_step, model_purpose in MODEL_PURPOSE_BY_PROMPT_STEP.items()
        if model_purpose is not None and _has_prompt_file(prompt_step)
    }

    # A new step without an answer fails here, not in the full-stack tests.
    assert set(FAKE_STEP_ANSWERS) == steps_with_a_model


async def test_letter_reading_answer_passes_every_check_of_its_step() -> None:
    allure.dynamic.story(FAKE_STORY)

    result: LetterReadingResult = await _read_step_answer(
        PromptStep.LETTER_READING, read_letter_answer
    )

    assert result.extracted_text == FAKE_LETTER_TEXT
    assert len(result.header.deadlines) == 1
    assert len(result.header.reference_numbers) == 1
    assert result.dropped_deadline_count == 0
    assert result.dropped_reference_number_count == 0


async def test_translation_answer_fits_to_the_invented_letter() -> None:
    allure.dynamic.story(FAKE_STORY)

    result: LetterTranslationResult = await _read_step_answer(
        PromptStep.TRANSLATION,
        lambda llm_result: read_translation_answer(llm_result, FAKE_LETTER_TEXT),
    )

    marked_values = [
        segment.reference_value
        for paragraph in result.paragraphs
        for segment in paragraph.segments
        if segment.reference_value is not None
    ]
    assert marked_values == ["K 123 456"]


async def test_authority_answer_names_no_authority() -> None:
    allure.dynamic.story(FAKE_STORY)

    # The ids of the authorities are different in every database, so a fixed
    # answer can name none. The tool call of this step comes with T-361.
    result: AuthorityRecognitionResult = await _read_step_answer(
        PromptStep.AUTHORITY_RECOGNITION,
        lambda llm_result: read_authority_answer(llm_result, ()),
    )

    assert result.authority_id is None


async def test_explanation_answer_keeps_its_deadline_and_its_action() -> None:
    allure.dynamic.story(FAKE_STORY)

    result: LetterExplanationResult = await _read_step_answer(
        PromptStep.EXPLANATION,
        lambda llm_result: read_explanation_answer(
            llm_result, FAKE_LETTER_TEXT, date(2026, 11, 2), ()
        ),
    )

    assert result.deadline is not None
    assert result.is_deadline_dropped is False
    assert result.dropped_due_date_count == 0
    assert result.reply_needed is True
    assert len(result.required_actions) == 1


async def test_reply_preview_answer_passes_every_check_of_its_step() -> None:
    allure.dynamic.story(FAKE_STORY)

    result = await _read_preview()

    assert result.preview_text
    assert result.open_questions == ()


async def test_reply_chat_answer_is_based_on_the_letter() -> None:
    allure.dynamic.story(FAKE_STORY)

    result: ReplyChatAnswerResult = await _read_step_answer(
        PromptStep.REPLY_CHAT_ANSWER,
        lambda llm_result: read_chat_answer(llm_result, (), has_new_preview=False),
    )

    assert result.answer_text
    assert result.used_knowledge_ids == ()


async def test_explanation_chat_answer_names_the_deadline_of_the_letter() -> None:
    allure.dynamic.story(FAKE_STORY)

    result: ReplyChatAnswerResult = await _read_step_answer(
        PromptStep.EXPLANATION_CHAT,
        lambda llm_result: read_chat_answer(llm_result, (), has_new_preview=False),
    )

    assert "03.12.2099" in result.answer_text
    assert result.used_knowledge_ids == ()


async def test_german_letter_answer_fits_to_the_invented_preview() -> None:
    allure.dynamic.story(FAKE_STORY)
    preview = await _read_preview()

    result: GermanLetterResult = await _read_step_answer(
        PromptStep.GERMAN_LETTER,
        lambda llm_result: read_german_letter_answer(
            llm_result,
            reply_preview=preview.preview_text,
            letter_text=FAKE_LETTER_TEXT,
            reference_numbers=("K 123 456",),
        ),
    )

    assert result.subject
    assert result.body_paragraphs


async def test_second_version_of_a_prompt_gets_the_same_answer() -> None:
    allure.dynamic.story(FAKE_STORY)

    result = await _read_step_answer(
        PromptStep.REPLY_PREVIEW, read_reply_preview_answer, version_number=2
    )

    assert result == await _read_preview()


async def test_fake_provider_without_a_script_refuses_an_unknown_prompt() -> None:
    allure.dynamic.story(FAKE_STORY)
    provider: LlmProvider = FakeLlmProvider()

    with pytest.raises(AssertionError) as raised:
        await provider.generate_answer(
            _create_request("Geheime Anweisung"), "invented-model"
        )

    # The gap is loud, and the message never repeats the prompt.
    assert "no invented answer" in str(raised.value)
    assert "Geheime" not in str(raised.value)


async def test_empty_script_gives_no_step_answer() -> None:
    allure.dynamic.story(FAKE_STORY)
    prompt_file = load_prompt_file(PromptStep.EXPLANATION, 1)

    # A test that expects no call must still fail loudly at a call.
    with pytest.raises(AssertionError, match="call number 1"):
        await FakeLlmProvider([]).generate_answer(
            _create_request(prompt_file.text), "invented-model"
        )


@pytest.mark.parametrize("fake_setting", ["llm_provider", "llm_fallback_provider"])
def test_build_llm_client_refuses_fake_answers_in_production(
    fake_setting: str,
) -> None:
    allure.dynamic.story(SETTINGS_STORY)
    # `model_copy` skips the check of the settings, so only the client is left.
    settings = _build_settings(
        app_env="production",
        **{
            "llm_provider": "vertex_gemini",
            "llm_fallback_model_vision": "invented-fallback",
            "llm_fallback_model_text": "invented-fallback",
            fake_setting: "fake",
        },
    )

    with pytest.raises(InvalidSettingsError) as raised:
        build_llm_client(settings)

    assert str(raised.value) == (
        "The fake AI provider must not be used when APP_ENV is production."
    )
