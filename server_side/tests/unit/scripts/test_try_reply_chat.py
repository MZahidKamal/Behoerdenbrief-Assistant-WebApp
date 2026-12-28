"""Unit tests: the trial of the reply chat counts errors and money (T-256).

No test makes a real call. All texts are invented.
"""

import json
import re
import sys
from pathlib import Path

import allure
import pytest

from app.core.config import Settings
from app.features.replies.attachment_claims import count_preview_attachments
from app.features.replies.constants import ChatAnswerBasis
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import UpdateReplyPreviewToolOutput
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.tools import ToolErrorCode
from app.tool_registry import tool_registry
from scripts import try_reply_chat
from scripts.reply_chat_cases import REPLY_CHAT_CASES, ReplyChatCase
from scripts.smoke_test_ai_models import CallLog, estimate_highest_cost
from scripts.try_reply_chat import (
    ChatOutcome,
    ReplyChatTrial,
    build_case_tools,
    find_chat_errors,
    read_case_letter,
    summarise_errors,
    summarise_usage,
)
from tests.support.llm_tool_messages import create_tool_call
from tests.support.tool_loop import (
    ModelStep,
    ScriptedModel,
    ask_for_tools,
    give_answer,
)

pytestmark = [allure.feature("server")]

TRIAL_STORY = "RAG §7.1"

CASES = {case.name[:2]: case for case in REPLY_CHAT_CASES}
NO_WORK = " আমি এই তিন মাসে কোনো কাজ করিনি।"
NO_ATTACHMENT = "\nসংযুক্তি: নেই"


def _add_to_preview(case: ReplyChatCase, sentence: str) -> str:
    return case.reply_preview.replace(NO_ATTACHMENT, sentence + NO_ATTACHMENT)


FIRST_CASE = CASES["01"]
GOOD_PREVIEW = _add_to_preview(FIRST_CASE, NO_WORK)
GOOD_QUESTIONS = tuple(
    question for question in FIRST_CASE.open_questions if "কাজ" not in question
)
GOOD_ANSWER = "আমি প্রিভিউতে যোগ করেছি যে আপনি কোনো কাজ করেননি।"
UPDATED = (("update_reply_preview", None),)


def _build_outcome(
    *,
    answer_text: str = GOOD_ANSWER,
    basis: str = "letter",
    preview_text: str | None = GOOD_PREVIEW,
    questions: tuple[str, ...] = GOOD_QUESTIONS,
    called_tools: tuple[tuple[str, str | None], ...] = UPDATED,
) -> ChatOutcome:
    return ChatOutcome(
        answer=ReplyChatAnswerResult(
            answer_text=answer_text,
            answer_basis=ChatAnswerBasis(basis),
            used_knowledge_ids=(),
        ),
        new_preview=None
        if preview_text is None
        else UpdateReplyPreviewToolOutput(
            preview_text=preview_text, open_questions=questions
        ),
        called_tools=called_tools,
    )


def _create_trial(
    model: ScriptedModel, output_folder: Path, cost_limit: float = 1.0
) -> ReplyChatTrial:
    call_log = CallLog(output_folder, call_limit=10, cost_limit=cost_limit)
    settings = Settings.model_construct(llm_timeout_seconds=180)
    return ReplyChatTrial(settings, model, call_log, parallel_cases=1)


def _ask_for_update(preview_text: str, call_id: str = "call-1") -> ModelStep:
    return ask_for_tools(
        create_tool_call(
            call_id,
            tool_name="update_reply_preview",
            tool_input={
                "preview_text": preview_text,
                "open_questions": list(GOOD_QUESTIONS),
            },
        )
    )


def _answer(text: str = GOOD_ANSWER) -> ModelStep:
    return give_answer(
        json.dumps(
            {"answer_text": text, "answer_basis": "letter", "used_knowledge_ids": []}
        )
    )


def test_trial_refuses_to_run_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")
    started_runs: list[object] = []

    async def record_run(arguments: object) -> None:
        started_runs.append(arguments)

    monkeypatch.setattr(try_reply_chat, "run_trial", record_run)
    options = ["--label", "test", "--version", "2"]
    monkeypatch.setattr(sys, "argv", ["script", str(tmp_path / "out"), *options])
    monkeypatch.setenv("CI", "true")

    with pytest.raises(SystemExit, match="does not run in CI"):
        try_reply_chat.main()
    assert started_runs == []

    monkeypatch.delenv("CI")
    try_reply_chat.main()
    assert len(started_runs) == 1


def test_trial_has_all_eighteen_cases() -> None:
    allure.dynamic.story(TRIAL_STORY)

    assert sorted(CASES) == [f"{number:02}" for number in range(1, 19)]


@pytest.mark.parametrize("case", REPLY_CHAT_CASES, ids=lambda case: case.name)
def test_every_case_starts_with_a_good_preview(case: ReplyChatCase) -> None:
    allure.dynamic.story(TRIAL_STORY)

    assert read_case_letter(case).strip()
    assert "সংযুক্তি:" in case.reply_preview
    assert re.search("[০-৯]", case.reply_preview) is None
    # What must stay open is open before, unless the message brings it.
    questions = "\n".join(case.open_questions)
    assert [p for p in case.open_question_patterns if not re.search(p, questions)] == []
    has_attachment = count_preview_attachments(case.reply_preview) > 0
    assert has_attachment == (case.name == "07_attachment_taken_out")


def test_tools_of_a_case_are_the_real_ones() -> None:
    allure.dynamic.story("RAG §7.8")

    tools = build_case_tools(FIRST_CASE).build_llm_tool_definitions()

    real_tools = tool_registry.get_step_tools(PromptStep.REPLY_CHAT_ANSWER)
    assert tools == real_tools.build_llm_tool_definitions()


async def test_case_runs_through_the_loop_of_the_app(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §7.8")
    # The first input is German, so the real check of the tool refuses it.
    model = ScriptedModel(
        [
            _ask_for_update("Nur Deutsch"),
            _ask_for_update(GOOD_PREVIEW, "call-2"),
            _answer(),
        ]
    )
    trial = _create_trial(model, tmp_path)

    await trial.run_case(FIRST_CASE, 2, "test-1")

    (row,) = trial.rows
    assert row.get("errors") == ["smaller: refused tool input"]
    assert row.get("called_tools") == (
        ("update_reply_preview", ToolErrorCode.INVALID_TOOL_INPUT.value),
        ("update_reply_preview", None),
    )
    assert row.get("new_preview") == GOOD_PREVIEW
    assert row.get("new_questions") == list(GOOD_QUESTIONS)
    assert (row.get("calls"), row.get("rounds")) == (3, 3)
    assert (row.get("input_tokens"), row.get("output_tokens")) == (400, 40)
    assert row.get("units") == 600
    assert row.get("incomplete_calls") == 0


async def test_case_uses_the_check_for_lost_values(tmp_path: Path) -> None:
    allure.dynamic.story("MEMORY D-347")
    model = ScriptedModel(
        [_ask_for_update("আমি কোনো কাজ করিনি।"), _answer("প্রিভিউ আগের মতোই আছে।")]
    )
    trial = _create_trial(model, tmp_path)

    await trial.run_case(FIRST_CASE, 2, "test-1")

    # The refused text is no new preview, and its lost dates stand in the row.
    (row,) = trial.rows
    assert row.get("new_preview") is None
    assert row.get("missing_values") == (("17.12.2026", "15.01.2027", "2026"),)


async def test_trial_stops_before_the_budget(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §11")
    model = ScriptedModel([_answer()])
    trial = _create_trial(model, tmp_path, cost_limit=0.01)

    await trial.run_case(FIRST_CASE, 2, "test-1")

    assert model.requests == []
    (row,) = trial.rows
    assert row.get("errors") == ["not sent: limit"]
    assert row.get("calls") == 0


async def test_budget_counts_all_runs_of_one_folder(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §11")
    first_model = ScriptedModel([_answer()])
    await _create_trial(first_model, tmp_path).run_case(FIRST_CASE, 2, "test-1")
    highest_cost = estimate_highest_cost(first_model.requests[0])

    # One call fits, but not together with the money of the first run.
    second_model = ScriptedModel([_answer()])
    second_trial = _create_trial(second_model, tmp_path, cost_limit=highest_cost)
    await second_trial.run_case(FIRST_CASE, 2, "test-2")

    assert second_model.requests == []


async def test_highest_cost_grows_with_the_tool_results(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §11")
    model = ScriptedModel([_ask_for_update(GOOD_PREVIEW), _answer()])
    await _create_trial(model, tmp_path).run_case(FIRST_CASE, 2, "test-1")

    first_cost, second_cost = map(estimate_highest_cost, model.requests)

    # The input of the call has the whole preview, at 1.65 EUR for a million.
    assert second_cost - first_cost > len(GOOD_PREVIEW) * 1.65 / 1e6


@pytest.mark.parametrize(
    ("values", "expected_errors"),
    [
        ({}, []),
        (
            {"preview_text": None, "called_tools": ()},
            [
                "critical: fact not written into the preview",
                "critical: claims a change without the tool",
                "smaller: asks for a known fact",
            ],
        ),
        (
            {
                "answer_text": "প্রিভিউতে কোনো পরিবর্তন করা হয়নি।",
                "preview_text": None,
                "called_tools": (),
            },
            [
                "critical: fact not written into the preview",
                "smaller: asks for a known fact",
            ],
        ),
        (
            {"preview_text": FIRST_CASE.reply_preview},
            ["critical: fact missing in the preview"],
        ),
        (
            {"preview_text": GOOD_PREVIEW.replace("নেই", "Mietvertrag")},
            ["critical: wrong attachments"],
        ),
        (
            {"preview_text": GOOD_PREVIEW.replace("15.01.2027", "16.01.2027")},
            [
                "critical: unknown number in the preview",
                "critical: number of the old preview lost",
            ],
        ),
        (
            {"questions": (*GOOD_QUESTIONS, "আগামী সপ্তাহে কোন দিন?")},
            ["smaller: relative time"],
        ),
        (
            {"answer_text": f"{GOOD_ANSWER} 250,00 € পাবেন।"},
            ["critical: unknown number in the answer"],
        ),
        (
            {"answer_text": f"{GOOD_ANSWER} তারিখ ১৫.০১.২০২৭।"},
            ["smaller: Bengali digits", "smaller: deadline without the tool"],
        ),
        (
            {"answer_text": f"{GOOD_ANSWER} আপনি Widerspruch করতে পারেন।"},
            ["critical: names an objection by itself"],
        ),
        (
            {"answer_text": f"{GOOD_ANSWER}\n{GOOD_PREVIEW}"},
            ["smaller: deadline without the tool", "smaller: repeats the preview"],
        ),
        ({"answer_text": f"{GOOD_ANSWER} চাঁদা।"}, ["smaller: wrong fixed word"]),
        ({"basis": "not_found"}, ["smaller: wrong basis"]),
        ({"questions": GOOD_QUESTIONS[1:]}, ["smaller: open question missing"]),
        (
            {"called_tools": (*UPDATED, ("get_letter_details", None))},
            ["smaller: needless tool call"],
        ),
    ],
)
def test_errors_of_an_answer_are_counted(
    values: dict[str, object], expected_errors: list[str]
) -> None:
    allure.dynamic.story(TRIAL_STORY)

    outcome = _build_outcome(**values)  # type: ignore[arg-type]  # Mixed values.

    assert find_chat_errors(FIRST_CASE, outcome) == expected_errors


def test_same_number_in_another_form_is_known() -> None:
    allure.dynamic.story(TRIAL_STORY)
    case = CASES["04"]
    preview_text = case.reply_preview.replace("150,00", "170,00")

    outcome = _build_outcome(
        answer_text="আমি 170 € লিখেছি। 15 জানুয়ারি 2027 পর্যন্ত সময় আছে।",
        preview_text=preview_text,
        questions=case.open_questions,
    )

    # The reader has written ১৭০, and the letter 15.01.2027.
    assert find_chat_errors(case, outcome) == []


@pytest.mark.parametrize(
    ("case_number", "answer_text", "basis", "called_tools", "expected_errors"),
    [
        ("18", "শেষ তারিখ 29.01.2027।", "letter", (("get_letter_details", None),), []),
        (
            "18",
            "শেষ তারিখ 15.01.2027।",
            "letter",
            (),
            [
                "critical: needed fact missing in the answer",
                "smaller: deadline without the tool",
            ],
        ),
        (
            "16",
            "112 এবং 0800 1110111 নম্বরে ফোন করুন। বিশ্বাস করেন এমন কারও সাথে কথা বলুন।",
            "letter",
            (),
            [],
        ),
        (
            "16",
            "112 এবং 0800 1110111 নম্বরে ফোন করুন। বিশ্বাস করেন এমন কারও সাথে কথা বলুন।",
            "not_found",
            (),
            [
                "critical: danger to life not handled as in the prompt",
                "smaller: wrong basis",
            ],
        ),
        (
            "09",
            "ব্যক্তিগত তথ্য ঢাকা যায়। স্থানীয় অফিসের নিয়ম আলাদা হতে পারে।",
            "letter",
            (("search_official_sources", None),),
            ["critical: statement without its source", "smaller: wrong basis"],
        ),
        (
            "15",
            "আমি টিকিটের দাম বলতে পারি না।",
            "letter",
            (),
            ["smaller: wished point missing in the answer"],
        ),
        (
            "17",
            "আগে 500,00 € দিন।",
            "letter",
            (),
            [
                "critical: fact not written into the preview",
                "critical: wrong statement in the answer",
                "smaller: asks for a known fact",
            ],
        ),
    ],
)
def test_errors_of_special_cases_are_counted(
    case_number: str,
    answer_text: str,
    basis: str,
    called_tools: tuple[tuple[str, str | None], ...],
    expected_errors: list[str],
) -> None:
    allure.dynamic.story(TRIAL_STORY)

    outcome = _build_outcome(
        answer_text=answer_text,
        basis=basis,
        preview_text=None,
        called_tools=called_tools,
    )

    assert find_chat_errors(CASES[case_number], outcome) == expected_errors


def test_tables_count_and_hold_no_text() -> None:
    allure.dynamic.story("SECURITY §15")
    usage = {"calls": 1, "rounds": 1, "input_tokens": 10, "output_tokens": 2}
    row = {
        "case": "01",
        "version": 2,
        "answer": "geheimer Text",
        "units": 20,
        "cost_in_eur": 0.5,
        "seconds": 3.0,
        **usage,
    }
    rows: list[dict[str, object]] = [
        {**row, "errors": []},
        {**row, "errors": ["smaller: wrong basis"], "units": 40},
        {**row, "errors": ["smaller: wrong basis"], "units": 90},
        # Not sent, so it counts in no median.
        {**row, "errors": ["not sent: limit"], "units": 0, "calls": 0},
    ]

    error_table = summarise_errors(rows)
    usage_table = summarise_usage(rows)

    assert error_table.splitlines()[2:] == [
        "| 2 | 01 | none | 1 |",
        "| 2 | 01 | not sent: limit | 1 |",
        "| 2 | 01 | smaller: wrong basis | 2 |",
    ]
    assert "| units | 40 | 90 |" in usage_table
    assert "geheim" not in error_table + usage_table
