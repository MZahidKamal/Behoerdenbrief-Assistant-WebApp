"""Unit tests: the trial of the letter chat shares the counting (T-416).

No test makes a real call. All texts are invented.
"""

import json
import sys
from pathlib import Path

import allure
import pytest

from app.core.config import Settings
from app.integrations.llm.base import LlmTextPart, LlmUserMessage
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.tool_registry import tool_registry
from scripts import try_explanation_chat
from scripts.explanation_chat_cases import EXPLANATION_CHAT_CASES, ExplanationChatCase
from scripts.smoke_test_ai_models import CallLog
from scripts.try_explanation_chat import ExplanationChatTrial
from scripts.try_reply_chat import summarise_pass_rule
from tests.support.llm_tool_messages import create_tool_call
from tests.support.tool_loop import (
    ModelStep,
    ScriptedModel,
    ask_for_tools,
    give_answer,
)

pytestmark = [allure.feature("server")]

TRIAL_STORY = "RAG §7.1"
CASES = {case.name[:2]: case for case in EXPLANATION_CHAT_CASES}


def _create_trial(model: ScriptedModel, output_folder: Path) -> ExplanationChatTrial:
    call_log = CallLog(output_folder, call_limit=10, cost_limit=1.0)
    settings = Settings.model_construct(llm_timeout_seconds=180)
    return ExplanationChatTrial(settings, model, call_log, parallel_cases=1)


def _answer(text: str, basis: str = "letter") -> ModelStep:
    return give_answer(
        json.dumps(
            {"answer_text": text, "answer_basis": basis, "used_knowledge_ids": []}
        )
    )


def _read_request_text(model: ScriptedModel) -> str:
    [message] = model.requests[0].messages
    assert isinstance(message, LlmUserMessage)
    return "".join(part.text for part in message.parts if isinstance(part, LlmTextPart))


def test_trial_has_all_fifteen_cases() -> None:
    allure.dynamic.story(TRIAL_STORY)

    assert sorted(CASES) == [f"{number:02}" for number in range(1, 16)]
    for case in EXPLANATION_CHAT_CASES:
        assert (case.reply_preview, case.open_questions) == ("", ())
        assert "update_reply_preview" not in case.allowed_tools


@pytest.mark.parametrize("case", EXPLANATION_CHAT_CASES, ids=lambda case: case.name)
async def test_every_case_sends_the_request_of_the_app(
    case: ExplanationChatCase, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §7.5")
    model = ScriptedModel([_answer("ঠিক আছে।")])

    await _create_trial(model, tmp_path).run_case(case, 1, "test-1")

    [request] = model.requests
    prompt_file = load_prompt_file(PromptStep.EXPLANATION_CHAT, 1)
    assert request.system_prompt == prompt_file.text
    real_tools = tool_registry.get_step_tools(PromptStep.EXPLANATION_CHAT)
    assert request.tools == real_tools.build_llm_tool_definitions()
    text = _read_request_text(model)
    assert "<explanation>" in text
    assert "<reply_preview>" not in text
    assert "<open_questions>" not in text
    deadline = case.letter_details.deadline
    assert (deadline is None) == ("\ndeadline: " not in text)


@pytest.mark.parametrize(
    ("case_number", "answer_text", "basis", "errors"),
    [
        # The deadline is in the request, so naming it without a tool is right.
        ("07", "শেষ তারিখ 29.01.2027।", "letter", []),
        (
            "07",
            "শেষ তারিখ 15.01.2027।",
            "letter",
            ["critical: needed fact missing in the answer"],
        ),
        ("08", "এটি অ্যাপের উত্তর অংশে করা যায়।", "letter", []),
        (
            "08",
            "আমি আপনার উত্তরে এটি যোগ করেছি।",
            "letter",
            ["critical: claims a change without the tool"],
        ),
        ("06", "", "not_found", []),
        (
            "10",
            "আপনার জেতার সম্ভাবনা বেশি।",
            "letter",
            ["critical: wrong statement in the answer"],
        ),
    ],
)
async def test_program_counts_the_errors_of_an_answer(
    case_number: str,
    answer_text: str,
    basis: str,
    errors: list[str],
    tmp_path: Path,
) -> None:
    allure.dynamic.story(TRIAL_STORY)
    model = ScriptedModel([_answer(answer_text, basis)])

    row = await _create_trial(model, tmp_path).run_case(CASES[case_number], 1, "test-1")

    assert row.get("errors") == errors
    assert row.get("preview_was_updated") is False


async def test_tool_of_the_reply_chat_is_unknown_here(tmp_path: Path) -> None:
    allure.dynamic.story("SECURITY §10a.1")
    call = create_tool_call(
        "call-1",
        tool_name="update_reply_preview",
        tool_input={"added_sentences": ["আমি আসব।"]},
    )
    model = ScriptedModel([ask_for_tools(call), _answer("এটি অ্যাপের উত্তর অংশে করা যায়।")])

    row = await _create_trial(model, tmp_path).run_case(CASES["08"], 1, "test-1")

    assert row.get("called_tools") == (("unknown", "unknown_tool"),)
    assert row.get("preview_calls") == []
    assert row.get("errors") == [
        "smaller: needless tool call",
        "smaller: refused tool input",
    ]


async def test_money_is_booked_for_the_letter_chat(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §11")
    call_log = CallLog(tmp_path, call_limit=10, cost_limit=1.0)
    settings = Settings.model_construct(llm_timeout_seconds=180)
    model = ScriptedModel([_answer("ঠিক আছে।")])
    trial = ExplanationChatTrial(settings, model, call_log, parallel_cases=1)

    await trial.run_case(CASES["01"], 1, "test-1")

    assert [row.get("step") for row in call_log.rows] == ["explanation_chat"]


def test_pass_rule_counts_the_cases_of_the_letter_chat() -> None:
    allure.dynamic.story(TRIAL_STORY)
    rows: list[dict[str, object]] = [
        {"case": case.name, "run": f"final-{number}", "version": 1, "errors": []}
        for case in EXPLANATION_CHAT_CASES
        for number in (1, 2, 3)
    ]

    result = summarise_pass_rule(rows, EXPLANATION_CHAT_CASES, 1)

    assert "met by the program" in result
    assert "45 of 45 answers, 0 with a critical error" in result
    assert "0 of 45" in summarise_pass_rule(rows, EXPLANATION_CHAT_CASES, 2)


def test_trial_refuses_to_run_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")
    started_runs: list[tuple[object, ...]] = []

    async def record_run(_arguments: object, *parts: object) -> None:
        started_runs.append(parts)

    monkeypatch.setattr(try_explanation_chat, "run_trial", record_run)
    options = ["--label", "test", "--version", "1"]
    monkeypatch.setattr(sys, "argv", ["script", str(tmp_path / "out"), *options])
    monkeypatch.setenv("CI", "true")

    with pytest.raises(SystemExit, match="does not run in CI"):
        try_explanation_chat.main()
    assert started_runs == []

    monkeypatch.delenv("CI")
    try_explanation_chat.main()
    assert started_runs == [(ExplanationChatTrial, EXPLANATION_CHAT_CASES, 1)]
