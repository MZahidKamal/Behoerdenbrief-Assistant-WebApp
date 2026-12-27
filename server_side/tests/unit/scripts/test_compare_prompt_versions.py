"""Unit tests: the comparison of two prompt versions counts the errors (T-465).

No test makes a call. All texts are invented.
"""

import datetime
import sys
from collections import Counter
from pathlib import Path

import allure
import pytest

from app.features.letters.schemas import LetterExplanationResult
from app.features.replies.attachment_claims import count_preview_attachments
from app.features.replies.schemas import GermanLetterResult, ReplyPreviewResult
from scripts import compare_prompt_versions
from scripts.compare_prompt_versions import (
    LETTER_FOLDER,
    find_answered_letter_errors,
    find_explanation_errors,
    find_german_letter_errors,
    find_preview_errors,
    find_translation_errors,
    summarise_errors,
)
from scripts.prompt_comparison_cases import LETTER_CASES, LetterCase

pytestmark = [allure.feature("server")]

COMPARISON_STORY = "RAG §7.1"

CASE = LetterCase(
    name="unpaid_contribution",
    group=1,
    letter_date=datetime.date(2026, 12, 10),
    reference_numbers=(),
    is_reply_needed=False,
    summary_patterns=("378,36",),
    explanation_dates=("04.01.2027",),
    question_patterns=("কিস্তি",),
    translation_forbidden_patterns=("চার বছরের মধ্যে",),
)


def _build_explanation(**values: object) -> LetterExplanationResult:
    explanation: dict[str, object] = {
        "summary": "মোট 378,36 € দিতে হবে 04.01.2027 তারিখের মধ্যে।",
        "required_actions": [],
        "deadline": None,
        "reply_needed": False,
        "reply_needed_reason": "শুধু টাকা দিতে হবে।",
        "confidence_level": "high",
        "uncertainty_note": None,
        "used_knowledge_ids": [],
        "is_deadline_dropped": False,
        "dropped_due_date_count": 0,
    }
    return LetterExplanationResult.model_validate(explanation | values)


def test_comparison_refuses_to_run_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")
    started_runs: list[object] = []

    async def record_run(arguments: object) -> None:
        started_runs.append(arguments)

    monkeypatch.setattr(compare_prompt_versions, "run_comparison", record_run)
    options = ["--label", "test", "--versions", "1", "--groups", "1"]
    monkeypatch.setattr(sys, "argv", ["script", str(tmp_path / "out"), *options])
    monkeypatch.setenv("CI", "true")

    with pytest.raises(SystemExit, match="does not run in CI"):
        compare_prompt_versions.main()
    assert started_runs == []

    monkeypatch.delenv("CI")
    compare_prompt_versions.main()
    assert len(started_runs) == 1


@pytest.mark.parametrize("case", LETTER_CASES, ids=lambda case: case.name)
def test_every_case_fits_to_its_letter(case: LetterCase) -> None:
    allure.dynamic.story(COMPARISON_STORY)
    text = (LETTER_FOLDER / f"{case.name}.txt").read_text(encoding="utf-8")

    assert f"{case.letter_date:%d.%m.%Y}" in text
    assert [value for value in case.reference_numbers if value not in text] == []
    assert [date for date in case.explanation_dates if date not in text] == []


def test_answered_previews_have_the_planned_attachments() -> None:
    allure.dynamic.story(COMPARISON_STORY)

    answered = [case.answered_reply for case in LETTER_CASES if case.answered_reply]

    assert len(answered) == 2
    for reply in answered:
        count = count_preview_attachments(reply.reply_preview)
        assert count == reply.attachment_count


@pytest.mark.parametrize(
    ("values", "expected_kinds"),
    [
        ({}, []),
        ({"reply_needed": True}, ["wrong reply_needed"]),
        (
            {"summary": "দিতে হবে 04.01.2027 তারিখে।"},
            ["fact missing in the summary"],
        ),
        ({"summary": "মোট 378,36 € দিতে হবে।"}, ["date missing"]),
        (
            {"reply_needed_reason": "এই তারিখের আগে আবেদন করুন।"},
            ["time without its date"],
        ),
        ({"reply_needed_reason": "04.01.2027, এই তারিখের আগে।"}, []),
        ({"reply_needed_reason": "অবিলম্বে টাকা দিন।"}, ["invented hurry"]),
        (
            {"reply_needed_reason": "চিঠিতে দেওয়া ব্যাংক অ্যাকাউন্টে টাকা দিন।"},
            ["invented account"],
        ),
        ({"reply_needed_reason": "বকেয়া অবদান আছে।"}, ["wrong fixed word"]),
        ({"reply_needed_reason": "বকেয়া কিস্তি আছে।"}, ["wrong fixed word"]),
        ({"reply_needed_reason": "বকেয়া চাঁদা আছে।"}, ["wrong fixed word"]),
        ({"reply_needed_reason": "আয়ের প্রশংসাপত্র দিন।"}, ["wrong fixed word"]),
        ({"reply_needed_reason": "পরিচর্যা বীমা আছে।"}, ["wrong fixed word"]),
        ({"reply_needed_reason": "প্রিমিয়াম ও প্রত্যয়নপত্র।"}, []),
        ({"reply_needed_reason": "নার্সিং কেয়ার বীমা আছে।"}, []),
        ({"reply_needed_reason": "কিস্তিতে পরিশোধ করা যায়।"}, []),
    ],
)
def test_errors_of_an_explanation_are_counted(
    values: dict[str, object], expected_kinds: list[str]
) -> None:
    allure.dynamic.story(COMPARISON_STORY)

    assert find_explanation_errors(CASE, _build_explanation(**values)) == expected_kinds


def test_errors_of_a_translation_are_counted() -> None:
    allure.dynamic.story(COMPARISON_STORY)

    good = find_translation_errors(CASE, "প্রিমিয়াম\n10 পৃষ্ঠার মধ্যে পৃষ্ঠা 1")
    wrong = find_translation_errors(CASE, "অবদান\nপৃষ্ঠা 1 এর 10\nচার বছরের মধ্যে")

    assert good == []
    assert wrong == ["wrong fixed word", "wrong page order", "wrong words of time"]


@pytest.mark.parametrize(
    ("preview_text", "questions", "expected_kinds"),
    [
        (
            "উদ্দেশ্য: 10.12.2026 তারিখের চিঠির উত্তর।\n"
            "বিষয়বস্তু: চিঠিতে 378,36 € চাওয়া হয়েছে।\nসংযুক্তি: নেই",
            ["কিস্তিতে দিতে চান?"],
            [],
        ),
        ("সংযুক্তি: Mietvertrag", ["কিস্তি?"], ["attachment in the preview"]),
        ("আমি কাগজ পাঠাচ্ছি।", ["কিস্তি?"], ["claim in the preview"]),
        ("যদি না পারি।", ["কিস্তি?"], ["two ways in the preview"]),
        ("চিঠিতে বলা হয়েছে, যদি না পারি।", ["কিস্তি?"], []),
        ("চিঠি পেয়েছি।", [], ["question missing"]),
        (
            "চিঠি পেয়েছি।",
            ["কিস্তি?", "আপত্তি করবেন?"],
            ["question about an objection"],
        ),
    ],
)
def test_errors_of_a_preview_are_counted(
    preview_text: str, questions: list[str], expected_kinds: list[str]
) -> None:
    allure.dynamic.story(COMPARISON_STORY)
    preview = ReplyPreviewResult(
        preview_text=preview_text, open_questions=tuple(questions)
    )

    assert find_preview_errors(CASE, preview) == expected_kinds


def _build_german_letter(*paragraphs: str, attachments: int = 0) -> GermanLetterResult:
    return GermanLetterResult(
        subject="Ihr Schreiben vom 10.12.2026",
        body_paragraphs=paragraphs,
        attachments=("Dokument",) * attachments,
        used_placeholders=(),
    )


@pytest.mark.parametrize(
    ("sentence", "expected_kinds"),
    [
        ("Ich habe Ihr Schreiben erhalten.", []),
        ("Sie bitten mich um Nachweise, falls ich gearbeitet habe.", []),
        ("Falls es nicht geht, melde ich mich.", ["two ways in the letter"]),
        ("Ich beantrage eine Ratenzahlung.", ["claim in the letter"]),
        # Only the first sentence repeats the authority.
        (
            "Sie bieten mir Raten an. Falls es nicht geht, melde ich mich.",
            ["two ways in the letter"],
        ),
        ("Sie bitten mich um Nachweise, z. B. falls ich gearbeitet habe.", []),
    ],
)
def test_errors_of_a_german_letter_are_counted(
    sentence: str, expected_kinds: list[str]
) -> None:
    allure.dynamic.story(COMPARISON_STORY)

    assert find_german_letter_errors(_build_german_letter(sentence)) == expected_kinds


def test_errors_of_an_answered_letter_are_counted() -> None:
    allure.dynamic.story(COMPARISON_STORY)
    answered = next(
        case.answered_reply
        for case in LETTER_CASES
        if case.name == "two_deadlines_and_reduction"
    )
    assert answered is not None
    good = _build_german_letter(
        "Ich antworte auf Ihr Schreiben vom 18.12.2026. Seit dem 01.11.2026 arbeite "
        "ich. Ich war krank. Mit 107,00 € bin ich einverstanden. Die "
        "Verdienstbescheinigung sende ich später, bis zum 08.02.2027."
    )

    assert find_answered_letter_errors(answered, good) == []
    wrong = _build_german_letter("Ich lege Widerspruch ein.", attachments=1)
    assert Counter(find_answered_letter_errors(answered, wrong)) == {
        "answer missing": len(answered.needed_patterns),
        "more than the answers": 1,
        "wrong number of attachments": 1,
    }


def test_table_counts_answers_and_errors_for_each_version() -> None:
    allure.dynamic.story(COMPARISON_STORY)
    row = {"letter": "ten_pages", "step": "explanation"}

    table = summarise_errors(
        [
            {**row, "version": 1, "errors": ["date missing", "date missing"]},
            {**row, "version": 1, "errors": []},
            {**row, "version": 2, "errors": []},
            {**row, "version": 2, "errors": [], "answered": True},
        ]
    )

    assert table.splitlines()[2:] == [
        "| 1 | answered letter | 2 | 1 | none | 0 |",
        "| 1 | explanation | 1 | 2 | date missing | 2 |",
        "| 1 | explanation | 2 | 1 | none | 0 |",
    ]
