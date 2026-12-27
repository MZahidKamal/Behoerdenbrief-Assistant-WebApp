"""Unit tests: the script with real AI calls cannot cost money by mistake (T-149).

No test makes a call.
"""

import json
import sys
from pathlib import Path

import allure
import pytest

from app.core.config import load_settings
from app.integrations.llm.base import LlmRequest, LlmResult
from app.integrations.llm.prompt_files import PromptFile, PromptStep, load_prompt_file
from scripts import smoke_test_ai_models
from scripts.smoke_test_ai_models import (
    MAX_CALLS,
    MAX_COST_IN_EUR,
    CallLog,
    SmokeTest,
)
from tests.support.german_letter_answers import build_german_letter_answer
from tests.support.letter_answers import build_letter_answer, build_page_image
from tests.support.letter_step_answers import (
    build_explanation_answer,
    build_segment,
    send_to_fake_model,
)
from tests.support.reply_step_answers import INVENTED_PREVIEW_TEXT

pytestmark = [allure.feature("server")]


def test_script_refuses_to_run_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")

    # Arrange: GitHub sets this variable. A real start would read the settings.
    started_runs: list[object] = []

    async def record_run(arguments: object) -> None:
        started_runs.append(arguments)

    monkeypatch.setattr(smoke_test_ai_models, "run_smoke_test", record_run)
    monkeypatch.setattr(sys, "argv", ["script", str(tmp_path), str(tmp_path / "out")])
    monkeypatch.setenv("CI", "true")

    # Act and assert
    with pytest.raises(SystemExit, match="does not run in CI"):
        smoke_test_ai_models.main()
    assert started_runs == []

    # The same command starts without the variable, so it was the reason.
    monkeypatch.delenv("CI")
    smoke_test_ai_models.main()
    assert len(started_runs) == 1


@pytest.mark.parametrize(
    ("spent_calls", "spent_cost"),
    [(MAX_CALLS, 0.0), (0, MAX_COST_IN_EUR - 0.01)],
    ids=["calls", "cost"],
)
async def test_script_sends_nothing_over_its_limits(
    spent_calls: int, spent_cost: float, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")

    # Arrange: earlier runs with the same folder have used the budget.
    state = {"call_count": spent_calls, "cost": spent_cost}
    (tmp_path / "budget.json").write_text(json.dumps(state), encoding="utf-8")
    sent_calls: list[str] = []

    async def send() -> str:
        sent_calls.append("sent")
        return "answer"

    # Act and assert
    with pytest.raises(SystemExit, match="limit of calls or cost"):
        await CallLog(tmp_path).run(
            "step", send, highest_cost=0.02, read_cost=lambda _answer: 0.02
        )
    assert sent_calls == []


async def test_every_step_uses_the_prompt_version_of_the_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §7.1")

    # Arrange: an own number for each step, so a fixed or a mixed-up one shows.
    asked_versions: dict[str, int] = {}
    answers: dict[str, object] = {
        "letter_reading": build_letter_answer(),
        "translation": {"paragraphs": [{"segments": [build_segment("একটি চিঠি।")]}]},
        "authority_recognition": {},
        "explanation": build_explanation_answer(),
        "reply_preview": {"preview_text": INVENTED_PREVIEW_TEXT, "open_questions": []},
        "german_letter": build_german_letter_answer(),
    }

    def record_version(step: PromptStep, version_number: int) -> PromptFile:
        asked_versions[step.value] = version_number
        return load_prompt_file(step, 1)

    async def answer(
        _smoke_test: SmokeTest, _name: str, step: PromptStep, request: LlmRequest
    ) -> LlmResult:
        return await send_to_fake_model(request, answers[step.value])

    monkeypatch.setattr(smoke_test_ai_models, "load_prompt_file", record_version)
    monkeypatch.setattr(SmokeTest, "ask", answer)
    expected_versions = {step: 11 + number for number, step in enumerate(answers)}
    settings = load_settings(environment_file=None).model_copy(
        update={
            "llm_provider": "fake",
            "llm_model_vision": "invented-model",
            "llm_model_text": "invented-model",
            "embedding_model": "invented-model",
        }
        | {
            f"prompt_version_{step}": version
            for step, version in expected_versions.items()
        }
    )
    smoke_test = SmokeTest(settings, CallLog(tmp_path))

    # Act
    letter = await smoke_test.read_letter([build_page_image()])
    await smoke_test.translate(letter.extracted_text)
    await smoke_test.recognise_authority(letter)
    await smoke_test.write_reply(letter, await smoke_test.explain(letter))

    # Assert
    assert asked_versions == expected_versions
