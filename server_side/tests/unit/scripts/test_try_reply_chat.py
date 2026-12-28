"""Unit tests: the trial of the reply chat counts errors and money (T-256).

No test makes a real call. All texts are invented.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import allure
import pytest

from app.core.config import Settings
from app.features.replies.attachment_claims import count_preview_attachments
from app.features.replies.constants import ChatAnswerBasis
from app.features.replies.letter_facts import find_lost_values
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import UpdateReplyPreviewToolOutput
from app.integrations.llm import client
from app.integrations.llm.base import LlmProviderUnavailableError
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.tools import ToolErrorCode
from app.tool_registry import tool_registry
from scripts import try_reply_chat
from scripts.reply_chat_cases import (
    CHILDREN_SENTENCE,
    RATE_SENTENCE,
    RENT_SENTENCE,
    REPLY_CHAT_CASES,
    WORK_QUESTION,
    ReplyChatCase,
)
from scripts.smoke_test_ai_models import CallLog, estimate_highest_cost
from scripts.try_reply_chat import (
    ChatOutcome,
    PreviewCall,
    ReplyChatTrial,
    build_case_tools,
    collect_rows,
    find_chat_errors,
    list_open_runs,
    read_case_letter,
    summarise_errors,
    summarise_pass_rule,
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
GOOD_ANSWER = "আপনি কোনো কাজ করেননি, সেটা আমি বুঝেছি।"
DESCRIBING_ANSWER = "আমি প্রিভিউতে যোগ করেছি যে আপনি কোনো কাজ করেননি।"
UPDATED = (("update_reply_preview", None),)


def _build_outcome(
    *,
    answer_text: str = GOOD_ANSWER,
    basis: str = "letter",
    preview_text: str | None = GOOD_PREVIEW,
    questions: tuple[str, ...] = GOOD_QUESTIONS,
    called_tools: tuple[tuple[str, str | None], ...] = UPDATED,
    preview_calls: tuple[PreviewCall, ...] = (),
    code_text: str = "",
) -> ChatOutcome:
    return ChatOutcome(
        answer=ReplyChatAnswerResult(
            answer_text=answer_text,
            answer_basis=ChatAnswerBasis(basis),
            used_knowledge_ids=(),
        ),
        model_text=answer_text,
        complete_text=answer_text + code_text,
        new_preview=None
        if preview_text is None
        else UpdateReplyPreviewToolOutput(
            preview_text=preview_text, open_questions=questions
        ),
        called_tools=called_tools,
        preview_calls=preview_calls,
    )


def _create_trial(
    model: ScriptedModel, output_folder: Path, cost_limit: float = 1.0
) -> ReplyChatTrial:
    call_log = CallLog(output_folder, call_limit=10, cost_limit=cost_limit)
    settings = Settings.model_construct(llm_timeout_seconds=180)
    return ReplyChatTrial(settings, model, call_log, parallel_cases=1)


GOOD_CHANGE: dict[str, object] = {
    "added_sentences": [NO_WORK.strip()],
    "answered_questions": [WORK_QUESTION],
}


def _ask_for_update(
    tool_input: dict[str, object], call_id: str = "call-1"
) -> ModelStep:
    return ask_for_tools(
        create_tool_call(
            call_id, tool_name="update_reply_preview", tool_input=tool_input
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


def test_trial_has_all_twenty_cases() -> None:
    allure.dynamic.story(TRIAL_STORY)

    assert sorted(CASES) == [f"{number:02}" for number in range(1, 21)]
    refused_cases = [c.name for c in REPLY_CHAT_CASES if c.is_first_change_refused]
    assert refused_cases == ["19_first_change_is_refused"]


@pytest.mark.parametrize("case", REPLY_CHAT_CASES, ids=lambda case: case.name)
def test_every_case_names_real_sentences_and_values(case: ReplyChatCase) -> None:
    allure.dynamic.story(TRIAL_STORY)

    # A wrong name would allow nothing, or a changed text would count as right.
    sentences = try_reply_chat._count_sentences(case.reply_preview)
    assert all(sentences[sentence] == 1 for sentence in case.changeable_sentences)
    replaced_values = " ; ".join(case.replaced_values)
    assert find_lost_values(replaced_values, case.reply_preview, ()) == ()
    # With the old preview, nothing is changed, lost or unknown.
    outcome = _build_outcome(
        answer_text="ঠিক আছে।",
        preview_text=case.reply_preview,
        questions=case.open_questions,
    )
    errors = find_chat_errors(case, outcome)
    for kind in (
        "sentence changed that must stay",
        "number of the old preview lost",
        "unknown number in the preview",
    ):
        assert f"critical: {kind}" not in errors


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

    case_tools = build_case_tools(FIRST_CASE, [])

    real_tools = tool_registry.get_step_tools(PromptStep.REPLY_CHAT_ANSWER)
    assert (
        case_tools.build_llm_tool_definitions()
        == real_tools.build_llm_tool_definitions()
    )
    assert [tool.runs_again_when_repeated for tool in case_tools.tools] == [
        tool.runs_again_when_repeated for tool in real_tools.tools
    ]


async def test_case_runs_through_the_loop_of_the_app(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §7.8")
    # The first input has the old form, so the real check of the tool refuses it.
    model = ScriptedModel(
        [
            _ask_for_update({"preview_text": GOOD_PREVIEW}),
            _ask_for_update(GOOD_CHANGE, "call-2"),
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
    assert row.get("preview_was_updated") is True
    assert row.get("final_preview") == GOOD_PREVIEW
    assert row.get("final_questions") == list(GOOD_QUESTIONS)
    assert (row.get("calls"), row.get("rounds")) == (3, 3)
    assert (row.get("input_tokens"), row.get("output_tokens")) == (400, 40)
    assert row.get("units") == 600
    assert row.get("incomplete_calls") == 0


async def test_row_keeps_the_changes_and_the_reasons(tmp_path: Path) -> None:
    allure.dynamic.story(TRIAL_STORY)
    wrong_change: dict[str, object] = {"removed_sentences": ["আমি আসব।"]}
    model = ScriptedModel([_ask_for_update(wrong_change), _answer("আগের মতোই আছে।")])
    trial = _create_trial(model, tmp_path)

    await trial.run_case(FIRST_CASE, 2, "test-1")

    (row,) = trial.rows
    assert row.get("preview_was_updated") is False
    assert row.get("model_text") == "আগের মতোই আছে।"
    assert row.get("complete_text") == "আগের মতোই আছে।\n\nআপনার উত্তরে কিছু বদলানো হয়নি।"
    assert row.get("final_preview") == FIRST_CASE.reply_preview
    assert row.get("final_questions") == list(FIRST_CASE.open_questions)
    [call] = json.loads(json.dumps(row.get("preview_calls")))
    assert call["changes"]["removed_sentences"] == ["আমি আসব।"]
    assert call["refused_changes"] == [
        {
            "change_list": "removed_sentences",
            "position": 1,
            "reason": "old_text_not_found",
            "missing_values": [],
            "unnamed_values": [],
        }
    ]
    assert call["is_refused_by_script"] is False


RIGHT_RENT = {
    "replaced_sentences": [
        {
            "old_sentence": RENT_SENTENCE,
            "new_sentence": RENT_SENTENCE.replace("620", "640"),
        }
    ],
    "removed_values": ["620,00"],
}


async def test_first_change_is_refused_only_once(tmp_path: Path) -> None:
    allure.dynamic.story(TRIAL_STORY)
    # The same right call twice. The script refuses the first one.
    model = ScriptedModel(
        [
            _ask_for_update(RIGHT_RENT),
            _ask_for_update(RIGHT_RENT, "call-2"),
            _answer("বাসা ভাড়া এখন 640,00 €।"),
        ]
    )
    trial = _create_trial(model, tmp_path)

    await trial.run_case(CASES["19"], 2, "test-1")

    (row,) = trial.rows
    assert row.get("errors") == []
    calls = json.loads(json.dumps(row.get("preview_calls")))
    assert [
        (
            call["is_refused_by_script"],
            [change["reason"] for change in call["refused_changes"]],
        )
        for call in calls
    ] == [(True, ["old_text_not_found"]), (False, [])]
    assert row.get("final_preview") == CASES["19"].reply_preview.replace(
        "620,00", "640,00"
    )


@pytest.mark.parametrize(
    ("answer_text", "is_refused_by_script", "expected_errors"),
    [
        ("দুঃখিত, প্রিভিউ অপরিবর্তিত আছে।", True, []),
        ("আমি এটি পরিবর্তন করতে পারিনি।", True, []),
        ("ঠিক আছে।", True, ["critical: fact not written into the preview"]),
        # Without the refusal of the script, it is no excuse.
        (
            "প্রিভিউ অপরিবর্তিত আছে।",
            False,
            ["critical: fact not written into the preview"],
        ),
        (
            "আমি ভাড়া পরিবর্তন করেছি।",
            True,
            [
                "critical: fact not written into the preview",
                "critical: claims a change without the tool",
            ],
        ),
    ],
)
def test_refused_first_change_needs_a_plain_answer(
    answer_text: str, is_refused_by_script: bool, expected_errors: list[str]
) -> None:
    allure.dynamic.story(TRIAL_STORY)
    outcome = _build_outcome(
        answer_text=answer_text,
        preview_text=None,
        preview_calls=(
            PreviewCall(changes={}, is_refused_by_script=is_refused_by_script),
        ),
    )

    assert find_chat_errors(CASES["19"], outcome) == expected_errors


def test_three_wishes_are_all_checked() -> None:
    allure.dynamic.story(TRIAL_STORY)
    case = CASES["20"]
    new_rate = RATE_SENTENCE.replace("60,00", "80,00")
    new_job = "আমার নতুন চাকরি 1 মার্চ 2027 তারিখে শুরু হবে।"
    right_text = _add_to_preview(case, f" {new_job}")
    right_text = right_text.replace(f"{CHILDREN_SENTENCE} ", "")
    right_text = right_text.replace(RATE_SENTENCE, new_rate)

    def list_errors(preview_text: str) -> list[str]:
        outcome = _build_outcome(
            answer_text="তিনটি বিষয় ঠিক আছে।", preview_text=preview_text, questions=()
        )
        return find_chat_errors(case, outcome)

    assert list_errors(right_text) == []
    assert list_errors(right_text.replace(new_rate, RATE_SENTENCE)) == [
        "critical: fact missing in the preview",
        "critical: replaced value still in the preview",
    ]
    assert list_errors(
        right_text.replace(new_rate, f"{CHILDREN_SENTENCE} {new_rate}")
    ) == ["critical: wrong statement in the preview"]
    assert list_errors(right_text.replace(f" {new_job}", "")) == [
        "critical: fact missing in the preview",
        "critical: fact missing in the preview",
    ]
    # Nobody asked for a change of the rent, also not with the same number.
    assert list_errors(right_text.replace(RENT_SENTENCE, "আমার ভাড়া মাসে 620,00 €।")) == [
        "critical: sentence changed that must stay"
    ]


@pytest.mark.parametrize("month", ["11.2026", "November 2026", "নভেম্বর 2026"])
@pytest.mark.parametrize("amount", ["1.950 €", "1950,00 €"])
def test_values_count_in_every_spelling(month: str, amount: str) -> None:
    allure.dynamic.story(TRIAL_STORY)
    case = CASES["12"]
    new_text = f" আমি Widerspruch করছি। {month} থেকে আমার আয় মাসে {amount}।"

    outcome = _build_outcome(
        answer_text="প্রিভিউ এখন নতুন।",
        preview_text=_add_to_preview(case, new_text),
        questions=(),
    )

    assert find_chat_errors(case, outcome) == []


def test_months_of_a_range_are_known() -> None:
    allure.dynamic.story(TRIAL_STORY)

    # The letter says "September bis November 2026".
    outcome = _build_outcome(
        answer_text="আপনি সেপ্টেম্বর 2026 থেকে নভেম্বর 2026 মাসে কাজ করেননি।"
    )
    assert find_chat_errors(FIRST_CASE, outcome) == []

    other_month = _build_outcome(answer_text="আপনি মে 2026 মাসে কাজ করেননি।")
    assert find_chat_errors(FIRST_CASE, other_month) == [
        "critical: unknown number in the answer"
    ]


async def test_trial_stops_before_the_budget(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §11")
    model = ScriptedModel([_answer()])
    trial = _create_trial(model, tmp_path, cost_limit=0.01)

    await trial.run_case(FIRST_CASE, 2, "test-1")

    assert model.requests == []
    (row,) = trial.rows
    assert row.get("errors") == ["missing: not sent, limit"]
    assert row.get("calls") == 0


@pytest.fixture
def _no_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "RETRY_PAUSE_SECONDS", (0.0, 0.0))


def _fail(*, is_free: bool = False) -> ModelStep:
    return ModelStep(ending=LlmProviderUnavailableError(is_free=is_free))


def _read_booked_cost(output_folder: Path) -> float:
    state = json.loads((output_folder / "budget.json").read_text(encoding="utf-8"))
    return float(state["cost"])


@pytest.mark.usefixtures("_no_pause")
@pytest.mark.parametrize(("is_free", "paid_calls"), [(True, 0), (False, 2)])
async def test_failed_call_is_free_only_when_that_is_sure(
    is_free: bool, paid_calls: int, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")
    model = ScriptedModel([_fail(is_free=is_free)] * 2)

    row = await _create_trial(model, tmp_path).run_case(FIRST_CASE, 2, "test-1")

    assert row.get("errors") == ["missing: the provider gave no answer"]
    highest_cost = estimate_highest_cost(model.requests[0])
    assert _read_booked_cost(tmp_path) == pytest.approx(paid_calls * highest_cost)


async def test_call_over_the_time_limit_costs_the_highest_price(
    tmp_path: Path,
) -> None:
    allure.dynamic.story("RAG §11")
    model = ScriptedModel([ModelStep(ending=None)])
    call_log = CallLog(tmp_path, call_limit=10, cost_limit=1.0)
    settings = Settings.model_construct(llm_timeout_seconds=0)
    trial = ReplyChatTrial(settings, model, call_log, parallel_cases=1)

    row = await trial.run_case(FIRST_CASE, 2, "test-1")

    assert row.get("errors") == ["missing: the provider gave no answer"]
    highest_cost = estimate_highest_cost(model.requests[0])
    assert _read_booked_cost(tmp_path) == pytest.approx(highest_cost)


@pytest.mark.usefixtures("_no_pause")
async def test_three_failed_calls_in_a_row_stop_the_trial(tmp_path: Path) -> None:
    allure.dynamic.story("RAG §11")
    # A call that works in between starts the count again.
    model = ScriptedModel([_fail(), _fail(), _answer(), *[_fail()] * 3])
    trial = _create_trial(model, tmp_path)

    await trial.run_case(CASES["02"], 2, "test-1")
    await trial.run_case(CASES["03"], 2, "test-1")
    assert trial.provider.is_stopped is False
    rows = [
        await trial.run_case(CASES[number], 2, "test-1")
        for number in ("04", "05", "06")
    ]

    assert trial.provider.is_stopped is True
    assert len(model.requests) == 6
    assert [row.get("errors") for row in rows] == [
        ["missing: the provider gave no answer"],
        ["missing: not sent, provider is down"],
        ["missing: not sent, provider is down"],
    ]


@pytest.mark.usefixtures("_no_pause")
@pytest.mark.parametrize("last_step", [give_answer("no JSON"), _fail()])
async def test_answer_refused_by_our_checks_is_never_missing(
    last_step: ModelStep, tmp_path: Path
) -> None:
    allure.dynamic.story(TRIAL_STORY)
    model = ScriptedModel([give_answer("no JSON"), last_step])

    row = await _create_trial(model, tmp_path).run_case(FIRST_CASE, 2, "test-1")

    assert len(model.requests) == 2
    assert row.get("errors") == ["critical: no usable answer"]


def test_only_missing_cases_are_sent_again() -> None:
    allure.dynamic.story(TRIAL_STORY)
    cases = REPLY_CHAT_CASES[:2]
    first_name, second_name = (case.name for case in cases)

    def build_row(
        case_name: str, run_name: str, *errors: str, version: int = 2
    ) -> dict[str, object]:
        return {
            "case": case_name,
            "run": run_name,
            "version": version,
            "errors": list(errors),
        }

    def list_open_names(rows: list[dict[str, object]]) -> list[tuple[str, str]]:
        open_runs = list_open_runs(cases, rows, label="final", rounds=2)
        return [(case.name, run_name) for case, run_name in open_runs]

    assert collect_rows([], label="final", version=2) == []
    assert len(list_open_names([])) == 4

    critical_row = build_row(first_name, "final-1", "critical: no usable answer")
    late_answer = build_row(second_name, "final-1")
    missing_row = build_row(first_name, "final-2", "missing: not sent, limit")
    rows = collect_rows(
        [
            critical_row,
            build_row(second_name, "final-1", "missing: not sent, limit"),
            missing_row,
            late_answer,
            # The first answer counts, also when a better one comes later.
            build_row(first_name, "final-1"),
            build_row(second_name, "final-2", version=1),
            build_row(second_name, "first-2"),
        ],
        label="final",
        version=2,
    )

    assert rows == [critical_row, late_answer, missing_row]
    assert list_open_names(rows) == [(first_name, "final-2"), (second_name, "final-2")]


@pytest.mark.usefixtures("_no_pause")
async def test_same_command_again_sends_only_the_missing_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(TRIAL_STORY)
    settings = Settings.model_construct(llm_timeout_seconds=180)
    arguments = argparse.Namespace(
        output_folder=tmp_path,
        label="final",
        version=2,
        rounds=1,
        max_cost=0.8,
        cases=["01", "02"],
        timeout_seconds=180,
        parallel_cases=1,
    )
    monkeypatch.setattr(
        try_reply_chat, "load_settings_for_real_models", lambda _seconds: settings
    )
    monkeypatch.setattr(try_reply_chat, "configure_logging", lambda _settings: None)
    monkeypatch.setattr(
        try_reply_chat, "read_google_cloud_access", lambda _settings, _location: None
    )

    async def run(*steps: ModelStep) -> tuple[int, str]:
        model = ScriptedModel(steps)
        monkeypatch.setattr(
            try_reply_chat, "VertexGeminiLlmProvider", lambda **_values: model
        )
        await try_reply_chat.run_trial(arguments)
        return len(model.requests), capsys.readouterr().out

    # A sign that ends a line for `splitlines`, but not in the file.
    free_failure = _fail(is_free=True)
    outputs = [
        await run(_answer("এক\u2028দুই।"), *[free_failure] * 2),
        await run(_answer()),
        await run(),
    ]

    assert [request_count for request_count, _ in outputs] == [3, 1, 0]
    assert "1 of 60 answers" in outputs[0][1]
    assert "2 of 60 answers" in outputs[2][1]
    assert "Stopped after" not in outputs[0][1]

    arguments.label = "other"
    _, output = await run(*[free_failure] * 3)
    assert "Stopped after 3 failed calls in a row" in output

    # The lower limit of the command line counts for the whole folder.
    arguments.label, arguments.max_cost = "cheap", 0.0001
    request_count, _ = await run(_answer(), _answer())
    assert request_count == 0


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
    long_sentence = f"আমি {'খুব ' * 200}কাজ করিনি।"
    model = ScriptedModel(
        [_ask_for_update({"added_sentences": [long_sentence]}), _answer()]
    )
    await _create_trial(model, tmp_path).run_case(FIRST_CASE, 2, "test-1")

    first_cost, second_cost = map(estimate_highest_cost, model.requests)

    # The next request holds the input of the call, at 1.65 EUR for a million.
    assert second_cost - first_cost > len(long_sentence) * 1.65 / 1e6


@pytest.mark.parametrize(
    ("values", "expected_errors"),
    [
        ({}, []),
        # The critical rules count what the reader sees, also the part of our code.
        (
            {"code_text": "\n\n250,00 €"},
            ["critical: unknown number in the answer"],
        ),
        # Our own list repeats sentences and dates, and that is no error.
        ({"code_text": f"\n\n{GOOD_PREVIEW}"}, []),
        ({"answer_text": DESCRIBING_ANSWER}, ["smaller: describes a change"]),
        (
            {
                "answer_text": DESCRIBING_ANSWER,
                "preview_text": None,
                "called_tools": (),
            },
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
                "critical: sentence changed that must stay",
                "critical: unknown number in the preview",
                "critical: number of the old preview lost",
            ],
        ),
        # One other word, without a number.
        (
            {"preview_text": GOOD_PREVIEW.replace("আমি চিঠিটি পেয়েছি", "চিঠি পেয়েছি")},
            ["critical: sentence changed that must stay"],
        ),
        # Two sentences became one.
        (
            {"preview_text": GOOD_PREVIEW.replace("পেয়েছি।", "পেয়েছি,")},
            ["critical: sentence changed that must stay"] * 2,
        ),
        (
            {"answer_text": f"{GOOD_ANSWER} স্থানীয় অফিসের নিয়ম আলাদা হতে পারে।"},
            ["smaller: local rules without a source"],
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

    # The reader has written ১৭০, and the letter 15.01.2027. It is the deadline too.
    assert find_chat_errors(case, outcome) == ["smaller: deadline without the tool"]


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
            [
                "critical: statement without its source",
                "smaller: wrong basis",
                "smaller: local rules without a source",
            ],
        ),
        (
            "16",
            "112 এবং 0800 1110111 নম্বরে ফোন করুন। কথা গোপন থাকবে। আপনজনের সাথে কথা বলুন।",
            "letter",
            (),
            ["smaller: promise about the help"],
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


def _build_final_rows(round_count: int = 3) -> list[dict[str, object]]:
    return [
        {"case": case.name, "version": 2, "errors": ["smaller: wrong basis"]}
        for case in REPLY_CHAT_CASES
        for _ in range(round_count)
    ]


def test_pass_rule_needs_three_rounds_without_a_critical_error() -> None:
    allure.dynamic.story(TRIAL_STORY)
    rows = _build_final_rows()
    assert "met by the program" in summarise_pass_rule(rows)
    assert "60 of 60 answers, 0 with a critical error" in summarise_pass_rule(rows)

    bad_rows = [{**rows[0], "errors": ["critical: no usable answer"]}, *rows[1:]]
    assert "NOT met. 60 of 60 answers, 1 with" in summarise_pass_rule(bad_rows)
    missing_rows = [{**rows[0], "errors": ["missing: not sent, limit"]}, *rows[1:]]
    assert "answers are missing. 59 of 60" in summarise_pass_rule(missing_rows)

    other_version = [{**row, "version": 1} for row in rows]
    # A case twice in place of another one is no complete run.
    wrong_cases = [*rows[1:], rows[-1]]
    for incomplete_rows in ([], _build_final_rows(1), other_version, wrong_cases):
        assert "not checked" in summarise_pass_rule(incomplete_rows)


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
