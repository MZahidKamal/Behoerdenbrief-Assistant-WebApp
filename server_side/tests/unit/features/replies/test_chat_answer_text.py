"""Unit tests: the parts of a chat answer that our own code writes (T-256).

Every text is invented.
"""

import allure
import pytest

from app.features.replies.chat_answer_text import (
    build_complete_answer_text,
    names_emergency_number,
)
from app.features.replies.constants import ChatAnswerBasis
from app.features.replies.preview_change_forms import (
    PreviewChangeReason,
    RefusedPreviewChange,
)
from app.features.replies.preview_changes import ChangedPreview
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import (
    ReplyPreviewChangesRefusedToolOutput,
    UpdateReplyPreviewToolOutput,
)
from app.integrations.llm.tools import ToolOutput

pytestmark = [allure.feature("replies")]

ANSWER_STORY = "RAG §7.1"

OLD_TEXT = "বিষয়বস্তু: আমি মাসে 60,00 € দেব। আমার দুই সন্তান আছে।\nসংযুক্তি:\n- Mietvertrag"
OLD_QUESTIONS = ("আপনি কি কাজ করেন?",)
MODEL_TEXT = "আপনি কোন তারিখে পাঠাবেন?"
NOTHING_CHANGED = "আপনার উত্তরে কিছু বদলানো হয়নি।"


def _update(
    preview_text: str = OLD_TEXT, open_questions: tuple[str, ...] = OLD_QUESTIONS
) -> ToolOutput:
    return UpdateReplyPreviewToolOutput(
        preview_text=preview_text, open_questions=open_questions
    )


def _refuse(*reasons: PreviewChangeReason) -> ToolOutput:
    return ReplyPreviewChangesRefusedToolOutput(
        refused_changes=tuple(
            RefusedPreviewChange(change_list=None, position=None, reason=reason)
            for reason in reasons
        )
    )


def _build_text(
    *outputs: ToolOutput,
    answer_text: str = MODEL_TEXT,
    failed_tool_names: frozenset[str] = frozenset(),
) -> str:
    return build_complete_answer_text(
        ReplyChatAnswerResult(
            answer_text=answer_text,
            answer_basis=ChatAnswerBasis.LETTER,
            used_knowledge_ids=(),
        ),
        old_preview=ChangedPreview(preview_text=OLD_TEXT, open_questions=OLD_QUESTIONS),
        tool_outputs=outputs,
        failed_tool_names=failed_tool_names,
    )


def test_answer_without_the_preview_tool_stays_alone() -> None:
    allure.dynamic.story(ANSWER_STORY)

    assert _build_text() == MODEL_TEXT


@pytest.mark.parametrize("answer_text", ["", MODEL_TEXT], ids=["alone", "after_text"])
def test_list_shows_every_kind_of_change(answer_text: str) -> None:
    allure.dynamic.story(ANSWER_STORY)
    new_text = "বিষয়বস্তু: আমি মাসে 80,00 € দেব। আমি আসব।\nসংযুক্তি:\n- Kontoauszüge"

    text = _build_text(
        _update(new_text, ("কোন তারিখে?",)),  # The answered question is not listed.
        answer_text=answer_text,
    )

    expected_list = (
        "আপনার উত্তরে যা বদলেছে:\n"
        "নতুন লেখা:\n"
        "- আমি মাসে 80,00 € দেব।\n"
        "- আমি আসব।\n"
        "- সংযুক্তি: Kontoauszüge\n"
        "বাদ দেওয়া লেখা:\n"
        "- আমি মাসে 60,00 € দেব।\n"
        "- আমার দুই সন্তান আছে।\n"
        "- সংযুক্তি: Mietvertrag\n"
        "নতুন প্রশ্ন:\n"
        "- কোন তারিখে?"
    )
    assert text == (f"{MODEL_TEXT}\n\n" if answer_text else "") + expected_list


def test_empty_part_and_the_word_for_none_are_left_out() -> None:
    allure.dynamic.story(ANSWER_STORY)

    text = _build_text(
        _update(OLD_TEXT.replace("\n- Mietvertrag", " নেই")), answer_text=""
    )

    assert text == "আপনার উত্তরে যা বদলেছে:\nবাদ দেওয়া লেখা:\n- সংযুক্তি: Mietvertrag"


def test_sentence_changed_twice_shows_only_the_end() -> None:
    allure.dynamic.story(ANSWER_STORY)

    text = _build_text(
        _update(OLD_TEXT.replace("60,00", "70,00")),
        _update(OLD_TEXT.replace("60,00", "80,00")),
        answer_text="",
    )

    assert text == (
        "আপনার উত্তরে যা বদলেছে:\n"
        "নতুন লেখা:\n- আমি মাসে 80,00 € দেব।\n"
        "বাদ দেওয়া লেখা:\n- আমি মাসে 60,00 € দেব।"
    )


@pytest.mark.parametrize(
    ("outputs", "failed_tool_names"),
    [
        ([_refuse(PreviewChangeReason.OLD_TEXT_NOT_FOUND)], frozenset()),
        (
            [
                _refuse(PreviewChangeReason.NOTHING_CHANGED),
                _refuse(PreviewChangeReason.EMPTY_TEXT),
            ],
            frozenset(),
        ),
        ([], frozenset({"update_reply_preview"})),
        # Changed and changed back.
        ([_update(OLD_TEXT.replace("60,00", "70,00")), _update()], frozenset()),
        # Only an answered question is gone: the reply itself is the same.
        ([_update(open_questions=())], frozenset()),
    ],
    ids=["refused", "empty_and_refused", "wrong_form", "back_again", "only_question"],
)
def test_wanted_change_without_a_result_is_told(
    outputs: list[ToolOutput], failed_tool_names: frozenset[str]
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    text = _build_text(*outputs, failed_tool_names=failed_tool_names)

    assert text == f"{MODEL_TEXT}\n\n{NOTHING_CHANGED}"


@pytest.mark.parametrize(
    ("outputs", "failed_tool_names"),
    [
        ([_refuse(PreviewChangeReason.NOTHING_CHANGED)] * 2, frozenset()),
        ([], frozenset({"search_official_sources"})),
    ],
    ids=["empty_calls", "other_tool"],
)
def test_empty_call_is_no_wanted_change(
    outputs: list[ToolOutput], failed_tool_names: frozenset[str]
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    assert _build_text(*outputs, failed_tool_names=failed_tool_names) == MODEL_TEXT


def test_refused_call_after_a_change_hides_nothing() -> None:
    allure.dynamic.story(ANSWER_STORY)

    text = _build_text(
        _update(OLD_TEXT.replace("60,00", "80,00")),
        _refuse(PreviewChangeReason.OLD_TEXT_NOT_FOUND),
    )

    assert "- আমি মাসে 80,00 € দেব।" in text
    assert NOTHING_CHANGED not in text


def test_long_list_is_never_cut() -> None:
    allure.dynamic.story(ANSWER_STORY)
    sentences = [f"আমি {number} নম্বর কাগজটি পাঠাব।" for number in range(200)]

    text = _build_text(_update("বিষয়বস্তু: " + " ".join(sentences)))

    assert len(text) > 4_000
    assert [sentence for sentence in sentences if f"\n- {sentence}" not in text] == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", False),
        ("112", True),
        ("জরুরি অবস্থায় 112-এ ফোন করুন", True),
        ("এখনই ১১২ নম্বরে ফোন করুন।", True),
        ("ফোন করুন: 112.", True),
        ("1\u200b12 নম্বর", True),
        ("0800 1110111", True),
        ("০৮০০ ১১১০১১১", True),
        ("0800/111 0 111", True),
        ("+49 800 1110111", True),
        ("08001110111", True),
        ("1123", False),
        ("২১১২", False),
        ("1.112,00 €", False),
        ("112,50 €", False),
        ("15.112", False),
        ("0800 11101112", False),
        ("0800 1110", False),
        ("110", False),
    ],
)
def test_emergency_number_is_found_only_when_complete(
    text: str, expected: bool
) -> None:
    allure.dynamic.story("RAG §7.4")

    assert names_emergency_number(text) is expected
