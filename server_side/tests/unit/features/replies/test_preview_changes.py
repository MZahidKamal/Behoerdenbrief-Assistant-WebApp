"""Unit tests: our code applies the changes of the model to the reply preview.

The model names the exact old text, so every other sentence must stay word for word
(T-256). Every text is invented.
"""

import random
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any

import allure
import pytest

from app.features.replies.attachment_claims import count_preview_attachments
from app.features.replies.constants import (
    MAX_OPEN_QUESTION_CHARACTERS,
    MAX_REPLY_PREVIEW_CHARACTERS,
)
from app.features.replies.preview_change_forms import (
    PreviewChangeList,
    UpdateReplyPreviewToolInput,
)
from app.features.replies.preview_changes import (
    ChangedPreview,
    PreviewDifference,
    apply_preview_changes,
    compare_previews,
)

pytestmark = [allure.feature("replies")]

CHANGE_STORY = "RAG §7.8"

PURPOSE_SENTENCE = "আমি 17.12.2026 তারিখের চিঠির উত্তর দিচ্ছি।"
RECEIVED = "আমি চিঠিটি পেয়েছি।"
PAY = "আমি মাসে 60,00 € দেব।"
BORN = "আমার জন্ম 1960 সালে।"
NO_WORK = "আমি কাজ করি না।"
PREVIEW = (
    f"উদ্দেশ্য: {PURPOSE_SENTENCE}\n"
    f"বিষয়বস্তু: {RECEIVED} {PAY} {BORN} {NO_WORK}\n"
    "সংযুক্তি: নেই"
)
RENT_CONTRACT = "Mietvertrag (ভাড়ার চুক্তি)-এর কপি"
BANK_PAPERS = "Kontoauszüge (ব্যাংক হিসাবের বিবরণী)"
PREVIEW_WITH_PAPERS = PREVIEW.replace(
    "সংযুক্তি: নেই", f"সংযুক্তি:\n- {BANK_PAPERS}\n- {RENT_CONTRACT}"
)
QUESTIONS = ("আপনি কি কাজ করেন?", "আপনার কি সন্তান আছে?")


def change_preview(
    preview_text: str = PREVIEW,
    open_questions: tuple[str, ...] = QUESTIONS,
    **changes: Any,
) -> ChangedPreview | list[tuple[str | None, int | None, str]]:
    """Give the new version, or list, position and reason of each refusal.

    The user has named every value here. `test_named_values.py` checks the others.
    """
    tool_input = UpdateReplyPreviewToolInput.model_validate(changes)
    result = apply_preview_changes(
        preview_text, open_questions, tool_input, source_texts=[str(changes)]
    )
    if isinstance(result, ChangedPreview):
        return result
    return [
        (problem.change_list, problem.position, problem.reason.value)
        for problem in result
    ]


def read_new_text(preview_text: str = PREVIEW, **changes: Any) -> str:
    """Give the new text of a call that must be accepted."""
    result = change_preview(preview_text, **changes)
    assert isinstance(result, ChangedPreview), result
    return result.preview_text


def replace(old_sentence: str, new_sentence: str) -> dict[str, str]:
    return {"old_sentence": old_sentence, "new_sentence": new_sentence}


# --- the empty case ---


def test_call_without_a_change_is_refused() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview() == [(None, None, "nothing_changed")]
    assert change_preview("", ()) == [(None, None, "nothing_changed")]


def test_only_removed_values_change_nothing() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(removed_values=["60"]) == [(None, None, "nothing_changed")]


def test_empty_preview_gets_its_first_sentence() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert read_new_text("", added_sentences=[RECEIVED]) == RECEIVED


# --- replacing ---


def test_replaced_sentence_is_the_only_change() -> None:
    allure.dynamic.story(CHANGE_STORY)
    new_sentence = "আমি মাসে 75,00 € দেব।"

    new_text = read_new_text(
        replaced_sentences=[replace(PAY, new_sentence)], removed_values=["60"]
    )

    assert new_text == PREVIEW.replace(PAY, new_sentence)


@pytest.mark.parametrize(
    "old_sentence",
    [
        pytest.param("60", id="number-inside-1960"),
        pytest.param("60,00 €", id="amount"),
        pytest.param("আমার জন্ম 1960", id="start-of-a-sentence"),
        pytest.param("মাসে 60,00 € দেব।", id="end-of-a-sentence"),
        pytest.param("12.2026 তারিখের চিঠির উত্তর দিচ্ছি।", id="after-the-dot-of-a-date"),
        pytest.param(f"উদ্দেশ্য: {PURPOSE_SENTENCE}", id="with-the-section-name"),
        # They stand side by side, but in two sections.
        pytest.param(f"{PURPOSE_SENTENCE} {RECEIVED}", id="over-two-sections"),
        pytest.param(f"{RECEIVED} {BORN}", id="not-side-by-side"),
        pytest.param("নেই", id="text-of-the-attachments"),
        pytest.param("", id="empty"),
        pytest.param("।", id="only-a-sign"),
    ],
)
def test_part_of_a_sentence_is_not_found(old_sentence: str) -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(
        replaced_sentences=[replace(old_sentence, "আমি আসব।")],
        removed_values=["1960", "17.12.2026", "60"],
    ) == [("replaced_sentences", 1, "old_text_not_found")]
    assert change_preview(removed_sentences=[old_sentence]) == [
        ("removed_sentences", 1, "old_text_not_found")
    ]


@pytest.mark.parametrize(
    "copied_sentence",
    [
        pytest.param(unicodedata.normalize("NFD", RECEIVED), id="other-unicode-form"),
        pytest.param("  আমি   চিঠিটি\tপেয়েছি। ", id="other-spaces"),
        pytest.param("আমি চিঠিটি পেয়েছি", id="without-the-last-sign"),
        pytest.param(f"- {RECEIVED}", id="with-a-list-sign"),
    ],
)
def test_small_difference_of_the_copy_does_not_matter(copied_sentence: str) -> None:
    allure.dynamic.story(CHANGE_STORY)

    new_text = read_new_text(removed_sentences=[copied_sentence])

    assert new_text == PREVIEW.replace(f"{RECEIVED} ", "")


def test_stored_text_of_the_other_sentences_keeps_its_form() -> None:
    allure.dynamic.story(CHANGE_STORY)
    # "য়" as one sign, two spaces, and a line end of another system.
    stored = f"বিষ\u09dfবস্তু: পে\u09dfেছি।  আমি  আসব।\r\n{NO_WORK}"

    new_text = read_new_text(stored, removed_sentences=[NO_WORK])

    assert new_text == "বিষ\u09dfবস্তু: পে\u09dfেছি।  আমি  আসব।"


def test_signs_of_the_blocks_are_turned_back() -> None:
    allure.dynamic.story(CHANGE_STORY)
    stored = f"{RECEIVED} আয় < 900 €।"

    new_text = read_new_text(
        stored, replaced_sentences=[replace("আয় &lt; 900 €।", "আয় &gt; 900 €।")]
    )

    assert new_text == f"{RECEIVED} আয় > 900 €।"


def test_new_sentence_without_a_sign_gets_one() -> None:
    allure.dynamic.story(CHANGE_STORY)

    new_text = read_new_text(replaced_sentences=[replace(NO_WORK, "আমি কাজ করি")])

    assert "আমি কাজ করি।\n" in new_text


@pytest.mark.parametrize("end_sign", ["?", "!", "।"])
def test_every_end_sign_is_a_border(end_sign: str) -> None:
    allure.dynamic.story(CHANGE_STORY)
    stored = f"আমি আসব{end_sign} {NO_WORK}"

    assert read_new_text(stored, removed_sentences=["আমি আসব"]) == NO_WORK


def test_sentence_in_quotation_marks_is_found() -> None:
    allure.dynamic.story(CHANGE_STORY)
    stored = f"আমি বলেছি: “আমি আসব।” {NO_WORK}"

    new_text = read_new_text(stored, removed_sentences=["আমি বলেছি: “আমি আসব।”"])

    assert new_text == NO_WORK


# --- more than one place ---


def test_sentence_that_stands_twice_needs_its_neighbour() -> None:
    allure.dynamic.story(CHANGE_STORY)
    stored = f"বিষয়বস্তু: {NO_WORK} {RECEIVED} {NO_WORK} {BORN}"

    assert change_preview(stored, removed_sentences=[NO_WORK]) == [
        ("removed_sentences", 1, "stands_more_than_once")
    ]
    assert change_preview(
        stored, replaced_sentences=[replace(NO_WORK, "আমি কাজ করি।")]
    ) == [("replaced_sentences", 1, "stands_more_than_once")]
    new_text = read_new_text(
        stored, replaced_sentences=[replace(f"{NO_WORK} {BORN}", BORN)]
    )
    assert new_text == f"বিষয়বস্তু: {NO_WORK} {RECEIVED} {BORN}"


def test_same_sentence_in_two_sections_stands_twice() -> None:
    allure.dynamic.story(CHANGE_STORY)
    stored = f"উদ্দেশ্য: {NO_WORK}\nবিষয়বস্তু: {NO_WORK} {BORN}"

    assert change_preview(stored, removed_sentences=[NO_WORK]) == [
        ("removed_sentences", 1, "stands_more_than_once")
    ]


def test_sentence_can_be_named_only_once_in_a_call() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(
        replaced_sentences=[replace(NO_WORK, "আমি কাজ করি।")],
        removed_sentences=[f"{BORN} {NO_WORK}", RECEIVED, RECEIVED],
    ) == [
        ("removed_sentences", 1, "named_twice"),
        ("removed_sentences", 3, "named_twice"),
    ]


# --- already there ---


def test_repeated_change_is_already_there() -> None:
    allure.dynamic.story(CHANGE_STORY)
    changes: dict[str, Any] = {
        "replaced_sentences": [replace(NO_WORK, "আমি কাজ করি")],
        "added_sentences": ["আমার দুই সন্তান আছে"],
        "added_attachments": [RENT_CONTRACT],
        "new_questions": ["আপনি কবে আসবেন?"],
    }
    first_result = change_preview(**changes)
    assert isinstance(first_result, ChangedPreview), first_result

    second_result = change_preview(
        first_result.preview_text, first_result.open_questions, **changes
    )

    assert second_result == [
        ("replaced_sentences", 1, "already_there"),
        ("added_sentences", 1, "already_there"),
        ("added_attachments", 1, "already_there"),
        ("new_questions", 1, "already_there"),
    ]


def test_new_sentence_that_is_only_a_part_is_not_already_there() -> None:
    allure.dynamic.story(CHANGE_STORY)

    # "আমার জন্ম" stands there, but as a part of a sentence.
    assert change_preview(
        replaced_sentences=[replace("আমি অন্য কথা বলেছি।", "আমার জন্ম")]
    ) == [("replaced_sentences", 1, "old_text_not_found")]


def test_sentence_replaced_by_itself_is_already_there() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(
        replaced_sentences=[replace(PAY, unicodedata.normalize("NFD", PAY))]
    ) == [("replaced_sentences", 1, "already_there")]


def test_same_text_twice_in_one_call_is_already_there() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(
        added_sentences=["আমি আসব।", "আমি আসব"],
        added_attachments=[RENT_CONTRACT, f"- {RENT_CONTRACT}"],
        new_questions=["কবে?", "কবে?"],
    ) == [
        ("added_sentences", 2, "already_there"),
        ("added_attachments", 2, "already_there"),
        ("new_questions", 2, "already_there"),
    ]


def test_sentence_can_be_moved_in_one_call() -> None:
    allure.dynamic.story(CHANGE_STORY)

    new_text = read_new_text(removed_sentences=[PAY], added_sentences=[PAY])

    assert f"বিষয়বস্তু: {RECEIVED} {BORN} {NO_WORK} {PAY}\n" in new_text


def test_wrong_removal_does_not_also_say_already_there() -> None:
    allure.dynamic.story(CHANGE_STORY)

    # The added texts stand there only because the removal was wrong.
    assert change_preview(
        PREVIEW_WITH_PAPERS,
        removed_sentences=["আমি দেব।"],
        added_sentences=[PAY],
        removed_attachments=["Miete"],
        added_attachments=[RENT_CONTRACT],
        answered_questions=["কী?"],
        new_questions=[QUESTIONS[0]],
    ) == [
        ("removed_sentences", 1, "old_text_not_found"),
        ("removed_attachments", 1, "old_text_not_found"),
        ("answered_questions", 1, "old_text_not_found"),
    ]


# --- all or nothing ---


def test_one_wrong_change_refuses_the_whole_call() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(
        replaced_sentences=[
            replace(NO_WORK, "আমি কাজ করি।"),
            replace("আমি যাব।", "আমি আসব।"),
        ],
        added_sentences=["আমার দুই সন্তান আছে।", ""],
    ) == [
        ("replaced_sentences", 2, "old_text_not_found"),
        ("added_sentences", 2, "empty_text"),
    ]


# --- lost values ---


def test_replaced_sentence_must_keep_its_values() -> None:
    allure.dynamic.story(CHANGE_STORY)
    tool_input = UpdateReplyPreviewToolInput.model_validate(
        {
            "replaced_sentences": [
                replace(PURPOSE_SENTENCE, "আমি আপত্তি জানাচ্ছি।"),
                replace(PAY, "আমি 75,00 € দেব।"),
            ],
            "removed_values": ["৬০ ইউরো"],
        }
    )

    result = apply_preview_changes(
        PREVIEW, QUESTIONS, tool_input, source_texts=["Ich zahle 75 Euro."]
    )

    assert not isinstance(result, ChangedPreview)
    assert [
        (problem.position, problem.reason.value, problem.missing_values)
        for problem in result
    ] == [(1, "values_missing", ("17.12.2026",))]


def test_value_of_another_sentence_does_not_count() -> None:
    allure.dynamic.story(CHANGE_STORY)
    stored = f"{PAY} আমি আগে 60,00 € দিয়েছি।"

    # 60,00 still stands in the preview, but not in the changed sentence.
    assert change_preview(stored, replaced_sentences=[replace(PAY, "আমি টাকা দেব।")]) == [
        ("replaced_sentences", 1, "values_missing")
    ]


def test_sentence_without_an_end_sign_gets_none() -> None:
    allure.dynamic.story(CHANGE_STORY)

    new_text = read_new_text(
        "বিষয়বস্তু: আমি আসব\nসংযুক্তি: নেই",
        replaced_sentences=[replace("আমি আসব", "আমি যাব")],
    )

    assert new_text == "বিষয়বস্তু: আমি যাব\nসংযুক্তি: নেই"


def test_removed_sentence_needs_no_removed_values() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert PAY not in read_new_text(removed_sentences=[PAY])


# --- rules for a new text ---


@pytest.mark.parametrize(
    ("new_text", "reason"),
    [
        pytest.param("", "empty_text", id="empty"),
        pytest.param(" \u200b ", "empty_text", id="invisible"),
        pytest.param("আমি আসব।\nআমি যাব।", "not_one_line", id="two-lines"),
        pytest.param("আমি আসব।\u2028আমি যাব।", "not_one_line", id="other-line-break"),
        pytest.param("সংযুক্তি: চুক্তি", "has_section_name", id="section-at-the-start"),
        pytest.param("আমি আসব। **উদ্দেশ্য**: যাব", "has_section_name", id="inside"),
        pytest.param("বিষ\u09dfবস্তু", "has_section_name", id="only-the-name"),
    ],
)
def test_wrong_new_text_is_refused_in_every_list(new_text: str, reason: str) -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(
        replaced_sentences=[replace(NO_WORK, new_text)],
        added_sentences=[new_text],
        added_attachments=[new_text],
        new_questions=[new_text],
    ) == [
        ("replaced_sentences", 1, reason),
        ("added_sentences", 1, reason),
        ("added_attachments", 1, reason),
        ("new_questions", 1, reason),
    ]


def test_word_of_a_section_inside_a_sentence_is_allowed() -> None:
    allure.dynamic.story(CHANGE_STORY)
    sentence = "আমার উদ্দেশ্য শুধু উত্তর দেওয়া।"

    assert sentence in read_new_text(added_sentences=[sentence])


@pytest.mark.parametrize(
    "removed_sentences",
    [
        pytest.param([PURPOSE_SENTENCE], id="purpose"),
        pytest.param([f"{RECEIVED} {PAY}", BORN, NO_WORK], id="content"),
    ],
)
def test_section_never_becomes_empty(removed_sentences: list[str]) -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(removed_sentences=removed_sentences) == [
        (None, None, "section_would_be_empty")
    ]


def test_section_that_was_empty_before_is_no_reason() -> None:
    allure.dynamic.story(CHANGE_STORY)
    stored = f"উদ্দেশ্য:\nবিষয়বস্তু: {RECEIVED}\nসংযুক্তি: নেই"

    new_text = read_new_text(stored, added_sentences=[NO_WORK])

    assert new_text == f"উদ্দেশ্য:\nবিষয়বস্তু: {RECEIVED} {NO_WORK}\nসংযুক্তি: নেই"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param(
            {"added_sentences": ["ক" * MAX_REPLY_PREVIEW_CHARACTERS]},
            "preview_too_long",
            id="too-long",
        ),
        pytest.param(
            {"added_sentences": ["Mietvertrag " * 100]},
            "preview_not_bengali",
            id="not-bengali",
        ),
        pytest.param({"removed_sentences": [RECEIVED]}, "preview_empty", id="empty"),
    ],
)
def test_rules_for_the_whole_text_are_checked(
    changes: dict[str, Any], reason: str
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(RECEIVED, (), **changes) == [(None, None, reason)]


def test_preview_can_have_exactly_the_limit() -> None:
    allure.dynamic.story(CHANGE_STORY)
    free_characters = MAX_REPLY_PREVIEW_CHARACTERS - len(f"{RECEIVED} ।")

    # `&lt;` counts as one sign, because the text is cleaned first.
    new_text = read_new_text(
        RECEIVED, added_sentences=["&lt;" + "ক" * (free_characters - 1) + "।"]
    )

    assert len(new_text) == MAX_REPLY_PREVIEW_CHARACTERS
    assert change_preview(
        RECEIVED, (), added_sentences=["ক" * (free_characters + 1) + "।"]
    ) == [(None, None, "preview_too_long")]


def test_signs_that_no_text_may_hold_are_removed() -> None:
    allure.dynamic.story(CHANGE_STORY)

    new_text = read_new_text(added_sentences=["আমি\x00 আসব\ud800।\x07"])

    assert f"{NO_WORK} আমি আসব।\n" in new_text


# --- the place of an added sentence ---


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        pytest.param(
            f"উদ্দেশ্য:\n{RECEIVED}\n\nবিষয়বস্তু:\n{BORN}\n\nসংযুক্তি:\nনেই",
            f"উদ্দেশ্য:\n{RECEIVED}\n\nবিষয়বস্তু:\n{BORN} {NO_WORK}\n\nসংযুক্তি:\nনেই",
            id="names-on-their-own-lines",
        ),
        pytest.param(
            f"**বিষয়বস্তু:** {BORN}\n- {PAY}",
            f"**বিষয়বস্তু:** {BORN}\n- {PAY}\n{NO_WORK}",
            id="after-a-list",
        ),
        pytest.param(
            "বিষয়বস্তু: আমার ভাড়া 620,00 €\nসংযুক্তি: নেই",
            f"বিষয়বস্তু: আমার ভাড়া 620,00 €\n{NO_WORK}\nসংযুক্তি: নেই",
            id="after-a-line-without-a-sign",
        ),
        pytest.param(
            "উদ্দেশ্য: আমি লিখছি।\nবিষয়বস্তু:\nসংযুক্তি: নেই",
            f"উদ্দেশ্য: আমি লিখছি।\nবিষয়বস্তু: {NO_WORK}\nসংযুক্তি: নেই",
            id="empty-section",
        ),
        pytest.param(
            f"{RECEIVED}\nসংযুক্তি: নেই",
            f"{RECEIVED}\n{NO_WORK}\nসংযুক্তি: নেই",
            id="without-the-section",
        ),
        pytest.param(RECEIVED, f"{RECEIVED}\n{NO_WORK}", id="without-any-section"),
    ],
)
def test_added_sentence_goes_to_the_end_of_the_content(
    stored: str, expected: str
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert read_new_text(stored, added_sentences=[NO_WORK]) == expected


# --- attachments ---


@pytest.mark.parametrize(
    ("stored_section", "changes", "expected_section", "attachment_count"),
    [
        pytest.param(
            "সংযুক্তি: নেই",
            {"added_attachments": [BANK_PAPERS]},
            f"সংযুক্তি:\n- {BANK_PAPERS}",
            1,
            id="first-one",
        ),
        pytest.param(
            f"সংযুক্তি: {BANK_PAPERS}",
            {"added_attachments": [RENT_CONTRACT]},
            f"সংযুক্তি:\n- {BANK_PAPERS}\n- {RENT_CONTRACT}",
            2,
            id="beside-one-after-the-name",
        ),
        pytest.param(
            f"সংযুক্তি:\n• {BANK_PAPERS}\n• {RENT_CONTRACT}",
            {"removed_attachments": [RENT_CONTRACT]},
            f"সংযুক্তি:\n- {BANK_PAPERS}",
            1,
            id="one-of-two",
        ),
        pytest.param(
            f"সংযুক্তি:\n- {BANK_PAPERS}",
            {"removed_attachments": [f"- {BANK_PAPERS}"]},
            "সংযুক্তি: নেই",
            0,
            id="last-one",
        ),
        pytest.param(
            f"সংযুক্তি\n{BANK_PAPERS}",
            {"removed_attachments": [BANK_PAPERS]},
            "সংযুক্তি: নেই",
            0,
            id="name-without-a-colon",
        ),
        pytest.param(
            f"সংযুক্তি:\n- {BANK_PAPERS}",
            {
                "removed_attachments": [BANK_PAPERS],
                "added_attachments": [RENT_CONTRACT],
            },
            f"সংযুক্তি:\n- {RENT_CONTRACT}",
            1,
            id="exchanged",
        ),
        # One line is one attachment: the model names the whole line.
        pytest.param(
            f"সংযুক্তি: {BANK_PAPERS}, {RENT_CONTRACT}",
            {
                "removed_attachments": [f"{BANK_PAPERS}, {RENT_CONTRACT}"],
                "added_attachments": [RENT_CONTRACT],
            },
            f"সংযুক্তি:\n- {RENT_CONTRACT}",
            1,
            id="one-out-of-a-line-after-the-name",
        ),
        pytest.param(
            f"সংযুক্তি:\n- {BANK_PAPERS}, {RENT_CONTRACT}",
            {
                "removed_attachments": [f"{BANK_PAPERS}, {RENT_CONTRACT}"],
                "added_attachments": [BANK_PAPERS],
            },
            f"সংযুক্তি:\n- {BANK_PAPERS}",
            1,
            id="one-out-of-a-line-in-a-list",
        ),
        pytest.param(
            f"সংযুক্তি:\n- {BANK_PAPERS}\n- {BANK_PAPERS}",
            {"removed_attachments": [BANK_PAPERS]},
            "সংযুক্তি: নেই",
            0,
            id="same-line-twice",
        ),
    ],
)
def test_our_code_writes_the_attachments(
    stored_section: str,
    changes: dict[str, Any],
    expected_section: str,
    attachment_count: int,
) -> None:
    allure.dynamic.story(CHANGE_STORY)
    text_before = f"উদ্দেশ্য: {PURPOSE_SENTENCE}\nবিষয়বস্তু: {RECEIVED}\n"

    new_text = read_new_text(text_before + stored_section, **changes)

    assert new_text == text_before + expected_section
    assert count_preview_attachments(new_text) == attachment_count


def test_missing_section_of_the_attachments_is_added() -> None:
    allure.dynamic.story(CHANGE_STORY)

    new_text = read_new_text(RECEIVED, added_attachments=[RENT_CONTRACT])

    assert new_text == f"{RECEIVED}\nসংযুক্তি:\n- {RENT_CONTRACT}"


@pytest.mark.parametrize(
    ("changes", "refusal"),
    [
        pytest.param(
            {"removed_attachments": ["Mietvertrag"]},
            ("removed_attachments", 1, "old_text_not_found"),
            id="only-a-part",
        ),
        pytest.param(
            {"removed_attachments": [RENT_CONTRACT, RENT_CONTRACT]},
            ("removed_attachments", 2, "named_twice"),
            id="named-twice",
        ),
        pytest.param(
            {"removed_attachments": ["নেই"]},
            ("removed_attachments", 1, "old_text_not_found"),
            id="none-is-no-document",
        ),
        pytest.param(
            {"added_attachments": ["নেই"]},
            ("added_attachments", 1, "empty_text"),
            id="none-cannot-be-added",
        ),
        pytest.param(
            {"removed_sentences": [RENT_CONTRACT]},
            ("removed_sentences", 1, "old_text_not_found"),
            id="attachment-is-no-sentence",
        ),
    ],
)
def test_wrong_attachment_is_refused(
    changes: dict[str, Any], refusal: tuple[str, int, str]
) -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert change_preview(PREVIEW_WITH_PAPERS, **changes) == [refusal]


# --- open questions ---


def test_questions_change_without_the_text() -> None:
    allure.dynamic.story(CHANGE_STORY)

    result = change_preview(
        # The block shows each question with a list sign.
        answered_questions=[f"- {QUESTIONS[0]}"],
        new_questions=["  আপনি   কবে আসবেন? "],
    )

    assert isinstance(result, ChangedPreview)
    assert result.preview_text == PREVIEW
    assert result.open_questions == (QUESTIONS[1], "আপনি কবে আসবেন?")


def test_answered_question_can_be_asked_again_in_one_call() -> None:
    allure.dynamic.story(CHANGE_STORY)

    result = change_preview(
        answered_questions=[QUESTIONS[0]], new_questions=[QUESTIONS[0]]
    )

    assert isinstance(result, ChangedPreview)
    assert result.open_questions == (QUESTIONS[1], QUESTIONS[0])


def test_wrong_question_is_refused() -> None:
    allure.dynamic.story(CHANGE_STORY)
    longest_question = "ক" * MAX_OPEN_QUESTION_CHARACTERS

    assert change_preview(
        answered_questions=["কাজ করেন?", QUESTIONS[0], "আপনি কি কাজ করেন"],
        new_questions=[longest_question, longest_question + "ক"],
    ) == [
        ("answered_questions", 1, "old_text_not_found"),
        ("answered_questions", 3, "named_twice"),
        ("new_questions", 2, "question_too_long"),
    ]


def test_eleven_questions_are_refused_and_never_cut() -> None:
    allure.dynamic.story(CHANGE_STORY)
    ten_questions = tuple(f"প্রশ্ন {number}?" for number in range(10, 20))

    assert change_preview(open_questions=ten_questions, new_questions=["আর?"]) == [
        (None, None, "too_many_questions")
    ]
    result = change_preview(
        open_questions=ten_questions,
        answered_questions=[ten_questions[4]],
        new_questions=["আর?"],
    )
    assert isinstance(result, ChangedPreview)
    assert len(result.open_questions) == 10


# --- names and random changes ---


def test_each_list_has_the_name_of_its_field() -> None:
    allure.dynamic.story(CHANGE_STORY)

    assert {*PreviewChangeList, "removed_values"} == set(
        UpdateReplyPreviewToolInput.model_fields
    )


RANDOM_CASE_COUNT = 300


@dataclass(kw_only=True)
class RandomCase:
    """A preview from plain lists, and valid changes of these lists."""

    stored: str
    purpose: list[str]
    content: list[str]
    attachments: list[str]
    questions: tuple[str, ...]
    replaced: list[str]
    removed: list[str]
    added: list[str]
    removed_papers: list[str]
    added_papers: list[str]
    answered: list[str]


def _write_section(generator: random.Random, name: str, sentences: list[str]) -> str:
    text = f"{name}:{generator.choice([' ', chr(10)])}{sentences[0]}"
    for sentence in sentences[1:]:
        text += f"{generator.choice([' ', '  ', chr(10), chr(10) + '- '])}{sentence}"
    return text


def _write_attachments(attachments: list[str]) -> str:
    if not attachments:
        return "সংযুক্তি: নেই"
    return "সংযুক্তি:" + "".join(f"\n- {item}" for item in attachments)


def _build_random_case(seed: int) -> RandomCase:
    generator = random.Random(seed)  # noqa: S311  (test data, no secret)
    word = generator.choice(["আমি", "চিঠি", "15.01.2027", "1.950,00 €"])
    purpose = [f"লক্ষ্য {word} {number}।" for number in range(generator.randint(1, 3))]
    content = [
        f"{word} কথা {number}{generator.choice('।?!')}"
        for number in range(generator.randint(1, 9))
    ]
    attachments = [f"Nachweis {number}" for number in range(generator.randint(0, 3))]
    questions = tuple(f"প্রশ্ন {number}?" for number in range(generator.randint(0, 5)))
    # The first content sentence always stays, so no section becomes empty.
    named = generator.sample(content[1:], generator.randint(0, len(content) - 1))
    middle = generator.randint(0, len(named))
    return RandomCase(
        stored="\n".join(
            [
                _write_section(generator, "উদ্দেশ্য", purpose),
                _write_section(generator, "বিষয়বস্তু", content),
                _write_attachments(attachments),
            ]
        ),
        purpose=purpose,
        content=content,
        attachments=attachments,
        questions=questions,
        replaced=named[:middle],
        removed=named[middle:],
        added=[f"নতুন {number} কথা।" for number in range(generator.randint(0, 3))],
        removed_papers=generator.sample(
            attachments, generator.randint(0, len(attachments))
        ),
        added_papers=[f"Kopie {number}" for number in range(generator.randint(0, 2))],
        answered=generator.sample(questions, generator.randint(0, len(questions))),
    )


def _split_simply(text: str) -> list[str]:
    # A plain oracle: it knows nothing of the code under test.
    text = re.sub(r"^(?:উদ্দেশ্য|বিষয়বস্তু):", "", text)
    text = re.sub(r"^- ", "", text, flags=re.MULTILINE)
    return [part.strip() for part in re.findall(r"[^।?!]+[।?!]", text)]


def _apply_random_case(case: RandomCase) -> ChangedPreview:
    result = change_preview(
        case.stored,
        case.questions,
        replaced_sentences=[replace(text, f"বদল {text}") for text in case.replaced],
        removed_sentences=case.removed,
        added_sentences=case.added,
        removed_attachments=case.removed_papers,
        added_attachments=case.added_papers,
        answered_questions=case.answered,
        # One question always comes in, so the call always changes something.
        new_questions=["নতুন প্রশ্ন?"],
    )

    assert isinstance(result, ChangedPreview), result
    return result


@pytest.mark.parametrize("seed", range(RANDOM_CASE_COUNT))
def test_random_changes_touch_only_what_they_name(seed: int) -> None:
    allure.dynamic.story(CHANGE_STORY)
    case = _build_random_case(seed)

    result = _apply_random_case(case)

    purpose_text, content_text, attachment_text = re.split(
        r"\n(?=বিষয়বস্তু:|সংযুক্তি:)", result.preview_text
    )
    assert _split_simply(purpose_text) == case.purpose
    assert _split_simply(content_text) == [
        *(
            f"বদল {text}" if text in case.replaced else text
            for text in case.content
            if text not in case.removed
        ),
        *case.added,
    ]
    kept_papers = [
        paper for paper in case.attachments if paper not in case.removed_papers
    ]
    assert attachment_text == _write_attachments([*kept_papers, *case.added_papers])
    assert result.open_questions == (
        *(question for question in case.questions if question not in case.answered),
        "নতুন প্রশ্ন?",
    )


@pytest.mark.parametrize("seed", range(RANDOM_CASE_COUNT))
def test_random_difference_leads_from_the_old_to_the_new_preview(seed: int) -> None:
    allure.dynamic.story("RAG §7.1")
    case = _build_random_case(seed)
    result = _apply_random_case(case)

    difference = compare_previews(
        ChangedPreview(preview_text=case.stored, open_questions=case.questions), result
    )

    # The old sentences without the removed ones and with the new ones.
    old_sentences = Counter([*case.purpose, *case.content])
    old_sentences.subtract(difference.removed_sentences)
    old_sentences.update(difference.new_sentences)
    new_text = result.preview_text.partition("\nসংযুক্তি:")[0]
    assert +old_sentences == Counter(
        sentence
        for section in new_text.split("\nবিষয়বস্তু:")
        for sentence in _split_simply(section)
    )
    assert min(old_sentences.values()) >= 0
    # And nothing more than that: no unchanged sentence is listed.
    assert list(difference.removed_sentences) == [
        text for text in case.content if text in case.replaced + case.removed
    ]
    assert list(difference.new_sentences) == [
        *(f"বদল {text}" for text in case.content if text in case.replaced),
        *case.added,
    ]
    assert list(difference.new_attachments) == case.added_papers
    assert sorted(difference.removed_attachments) == sorted(case.removed_papers)
    assert difference.new_questions == ("নতুন প্রশ্ন?",)


def _compare_texts(old_text: str, new_text: str) -> PreviewDifference:
    return compare_previews(
        ChangedPreview(preview_text=old_text, open_questions=()),
        ChangedPreview(preview_text=new_text, open_questions=()),
    )


def test_same_preview_has_no_difference() -> None:
    allure.dynamic.story("RAG §7.1")

    for preview_text in ("", PREVIEW):
        difference = _compare_texts(preview_text, preview_text)
        assert not any(vars(difference).values())


def test_moved_sentence_is_removed_and_new() -> None:
    allure.dynamic.story("RAG §7.1")

    difference = _compare_texts("বিষয়বস্তু: ক। খ। গ।", "বিষয়বস্তু: খ। গ। ক।")

    assert difference.new_sentences == ("ক।",)
    assert difference.removed_sentences == ("ক।",)


def test_word_for_no_attachment_is_never_a_difference() -> None:
    allure.dynamic.story("RAG §7.1")
    without_papers = "বিষয়বস্তু: ক।\nসংযুক্তি: নেই"
    with_paper = "বিষয়বস্তু: ক।\nসংযুক্তি:\n- Mietvertrag"

    added = _compare_texts(without_papers, with_paper)
    removed = _compare_texts(with_paper, without_papers)

    assert (added.new_attachments, added.removed_attachments) == (("Mietvertrag",), ())
    assert (removed.new_attachments, removed.removed_attachments) == (
        (),
        ("Mietvertrag",),
    )
    assert added.new_sentences + removed.new_sentences == ()


def test_random_changes_have_every_rare_case() -> None:
    allure.dynamic.story(CHANGE_STORY)
    cases = [_build_random_case(seed) for seed in range(RANDOM_CASE_COUNT)]

    counts = {
        "list": sum("।\n- " in case.stored for case in cases),
        "nothing named": sum(not case.replaced + case.removed for case in cases),
        "replaced and removed": sum(
            bool(case.replaced and case.removed) for case in cases
        ),
        "all papers removed": sum(
            bool(case.attachments) and len(case.removed_papers) == len(case.attachments)
            for case in cases
        ),
        "first paper": sum(
            bool(case.added_papers and not case.attachments) for case in cases
        ),
        "no question before": sum(not case.questions for case in cases),
    }

    assert min(counts.values()) >= 20, counts
