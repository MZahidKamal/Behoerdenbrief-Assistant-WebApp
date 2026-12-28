"""Unit tests: a new preview text has only dates and numbers that somebody has named.

In a trial, the model wrote a deadline into the preview that only a tool had given
(T-256, case 18). Every text is invented.
"""

import random
from typing import Any
from uuid import uuid4

import allure
import pytest

from app.features.replies.bengali_dates import MONTH_BY_NAME
from app.features.replies.named_values import find_unnamed_values, read_named_values
from app.features.replies.preview_change_forms import UpdateReplyPreviewToolInput
from app.features.replies.preview_changes import ChangedPreview, apply_preview_changes
from app.features.replies.reply_chat_answer import list_source_texts
from app.integrations.llm.prompt_building import (
    ChatMessage,
    ChatMessageRole,
    KnowledgeBlock,
)

pytestmark = [allure.feature("replies")]

VALUE_STORY = "MEMORY D-348"

PAY = "আমি মাসে 60,00 € দেব।"
PREVIEW = f"উদ্দেশ্য: আমি উত্তর দিচ্ছি।\nবিষয়বস্তু: {PAY}\nসংযুক্তি: নেই"
QUESTION = "আপনি কি 12.02.2027 তারিখে আসবেন?"

# English, German and Bengali.
MONTH_NAMES = (
    ("January", "Januar", "জানুয়ারি"),
    ("February", "Februar", "ফেব্রুয়ারি"),
    ("March", "März", "মার্চ"),
    ("April", "April", "এপ্রিল"),
    ("May", "Mai", "মে"),
    ("June", "Juni", "জুন"),
    ("July", "Juli", "জুলাই"),
    ("August", "August", "আগস্ট"),
    ("September", "September", "সেপ্টেম্বর"),
    ("October", "Oktober", "অক্টোবর"),
    ("November", "November", "নভেম্বর"),
    ("December", "Dezember", "ডিসেম্বর"),
)
SHORT_MONTH_NAMES = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Agost": 8,
    "Sep": 9,
    "Sept": 9,
    "Oct": 10,
    "Okt": 10,
    "Nov": 11,
    "Dec": 12,
    "Dez": 12,
}
DATE_SPELLINGS = (
    "{day} {name} {year}",
    "{day}. {name} {year}",
    "{day} {name}, {year}",
    "{name} {day}, {year}",
    "{name} {day} {year}",
    "{day} {name}",
    "{name} {day}",
)


def find_unnamed(new_text: str, *source_texts: str) -> tuple[str, ...]:
    return find_unnamed_values(new_text, read_named_values(source_texts))


def test_no_source_and_no_value_is_no_problem() -> None:
    allure.dynamic.story(VALUE_STORY)

    assert find_unnamed("") == ()
    assert find_unnamed("আমি কাজ করি।", "") == ()
    assert find_unnamed("আমি 60 € দেব।") == ("60",)


@pytest.mark.parametrize(
    ("source_text", "new_text"),
    [
        pytest.param("Frist: 15. Januar 2027", "15.01.2027 তারিখে", id="german-month"),
        pytest.param("১৫ জানুয়ারি ২০২৭", "15.01.2027 তারিখে", id="bengali-month"),
        pytest.param("am 15.01.27", "15.01.2027 তারিখে", id="short-year"),
        pytest.param("10th of january 2027", "10.01.2027 তারিখে", id="english-date"),
        pytest.param("january 10, 2027", "10.01.2027 তারিখে", id="english-month-first"),
        pytest.param("10-01-2027", "10.01.2027 তারিখে", id="hyphens"),
        pytest.param("10 tarikh january", "10.01. তারিখে", id="latin-bengali"),
        pytest.param("10/1 e jabo", "10.01. তারিখে", id="slash"),
        pytest.param("জানুয়ারির ১০ তারিখ", "10.01. তারিখে", id="bengali-month-first"),
        pytest.param("am 15.01.2027", "15 জানুয়ারি", id="year-left-out"),
        pytest.param("am 15.01.2027", "জানুয়ারি 2027 থেকে", id="month-of-a-date"),
        pytest.param("am 15.01.2027", "2027 সালে", id="year-of-a-date"),
        pytest.param("am 15.01.2027", "15 তারিখে", id="day-of-a-date"),
        pytest.param("September bis November 2026", "সেপ্টেম্বর 2026", id="month-range"),
        pytest.param("1.950 €", "1950,00 €", id="amount"),
        pytest.param("১৯৫০ টাকা", "1.950 €", id="bengali-digits"),
        pytest.param("Zimmer 3.12.", "কক্ষ 3.12 এ", id="number-like-a-date"),
        pytest.param("Az. 12.3.4567.8", "নম্বর 12.3.4567.8", id="unreadable-number"),
        pytest.param("", "1টি কপি, 2 সন্তান এবং 9 দিন", id="small-numbers"),
    ],
)
def test_value_in_another_spelling_is_named(source_text: str, new_text: str) -> None:
    allure.dynamic.story(VALUE_STORY)

    assert find_unnamed(new_text, source_text) == ()


@pytest.mark.parametrize(
    ("source_text", "new_text", "expected_values"),
    [
        pytest.param("bis 15.01.2027", "29.01.2027", ("29.01.2027",), id="other-day"),
        pytest.param("bis 15.01.2027", "15.01.2028", ("15.01.2028",), id="other-year"),
        pytest.param("bis 15.01.2027", "29.01.", ("29.01.",), id="day-without-a-year"),
        pytest.param("bis 15.01.2027", "মার্চ 2027 থেকে", ("03.2027",), id="other-month"),
        pytest.param("bis 15.01.2027", "29 তারিখে", ("29",), id="other-day-word"),
        pytest.param("bis 15.01.2027", "তারিখ: 5", ("5",), id="day-word-before"),
        pytest.param("15. Januar 2027", "আমি 15 € দেব", ("15",), id="day-as-an-amount"),
        pytest.param("15. Januar 2027", "2027 € দেব", ("2027",), id="year-as-amount"),
        pytest.param("60 €", "61 € ও 61 €", ("61",), id="each-value-once"),
        pytest.param("60 €", "0 €", ("0",), id="zero"),
        pytest.param("60 €", "10 দিন", ("10",), id="ten"),
        pytest.param("60 €", "1,5 ঘণ্টা", ("1,5",), id="no-whole-number"),
        pytest.param("60 €", "5 €", ("5",), id="small-amount"),
        pytest.param("60 €", "€ 5", ("5",), id="sign-before"),
        pytest.param("60 €", "5-7 ইউরো", ("5", "7"), id="range-of-amounts"),
        pytest.param("60 €", "5% কম", ("5",), id="percentage"),
        pytest.param("60 €", "5 হাজার", ("5",), id="thousands"),
        pytest.param("60 €", "নম্বর 12.3.4567.8", ("12.3.4567.8",), id="unreadable"),
    ],
)
def test_value_that_nobody_has_named_is_found(
    source_text: str, new_text: str, expected_values: tuple[str, ...]
) -> None:
    allure.dynamic.story(VALUE_STORY)

    assert find_unnamed(new_text, source_text) == expected_values


@pytest.mark.parametrize("day", [5, 15])
@pytest.mark.parametrize(
    ("month", "month_name"),
    [
        (month, month_name)
        for month, month_names in enumerate(MONTH_NAMES, start=1)
        for month_name in month_names
    ],
)
def test_day_beside_a_month_name_is_one_date(
    month: int, month_name: str, day: int
) -> None:
    allure.dynamic.story(VALUE_STORY)
    right_source = f"Bitte bis {day:02d}.{month:02d}.2027"
    wrong_source = f"Bitte bis {day + 3:02d}.{month:02d}.2027"

    for spelling in DATE_SPELLINGS:
        new_text = f"আমি {spelling.format(day=day, name=month_name, year=2027)} পাঠাব।"
        year = "2027" if "{year}" in spelling else ""
        assert find_unnamed(new_text, right_source) == (), new_text
        assert find_unnamed(new_text, wrong_source) == (
            f"{day:02d}.{month:02d}.{year}",
        ), new_text


@pytest.mark.parametrize(
    ("new_text", "expected_values"),
    [
        pytest.param("8 January 2027 তারিখে", ("08.01.2027",), id="english"),
        pytest.param("15 January 2027 তারিখে", (), id="english-right"),
        pytest.param("January 8, 2027", ("08.01.2027",), id="name-first"),
        pytest.param("জানুয়ারির 29 তারিখে", ("29.01.",), id="bengali-name-first"),
        pytest.param("8th of January 2027", ("08.01.2027",), id="ending"),
        pytest.param("5-9 January 2027", ("09.01.2027",), id="after-a-hyphen"),
        pytest.param("15 January 2028", ("15.01.2028",), id="other-year"),
        pytest.param("January 2027 থেকে", (), id="month-with-year"),
        pytest.param("January 2 কপি", (), id="small-number-after-a-month"),
        pytest.param("January 15 €", ("15",), id="amount-after-a-month"),
        pytest.param("15 January 2027 €", ("2027",), id="amount-after-a-date"),
    ],
)
def test_date_with_a_month_name_is_compared_as_a_date(
    new_text: str, expected_values: tuple[str, ...]
) -> None:
    allure.dynamic.story(VALUE_STORY)

    assert find_unnamed(new_text, "Bitte bis 15.01.2027") == expected_values


def test_month_with_a_year_and_no_day_stays_a_month() -> None:
    allure.dynamic.story(VALUE_STORY)
    source_text = "September bis November 2026"

    for new_text in ("November 2026", "September to November 2026", "নভেম্বর 2026"):
        assert find_unnamed(new_text, source_text) == ()
        assert find_unnamed(new_text, "Mai 2026") == ("11.2026",)


@pytest.mark.parametrize("seed", range(20))
def test_random_date_is_named_only_by_the_same_day(seed: int) -> None:
    allure.dynamic.story(VALUE_STORY)
    # The seed makes every run equal. Nothing here is a secret.
    random_source = random.Random(seed)  # noqa: S311
    names = [*MONTH_BY_NAME.items(), *SHORT_MONTH_NAMES.items()]
    spellings_with_year = [text for text in DATE_SPELLINGS if "{year}" in text]

    for _ in range(100):
        month = random_source.randint(1, 12)
        month_names = [name for name, number in names if number == month]
        day, other_day = random_source.sample(range(1, 29), 2)
        source_text = random_source.choice(
            [*spellings_with_year, f"{{day}}.{month}.{{year}}"]
        ).format(day=day, name=random_source.choice(month_names), year=2027)
        spelling = random_source.choice(DATE_SPELLINGS)
        month_name = random_source.choice(month_names)
        same_date = spelling.format(day=day, name=month_name, year=2027)
        other_date = spelling.format(day=other_day, name=month_name, year=2027)
        year = "2027" if "{year}" in spelling else ""

        assert find_unnamed(same_date, source_text) == (), (same_date, source_text)
        assert find_unnamed(other_date, source_text) == (
            f"{other_day:02d}.{month:02d}.{year}",
        ), (other_date, source_text)


def test_date_gets_a_year_only_when_the_year_is_in_the_sources() -> None:
    allure.dynamic.story(VALUE_STORY)
    message = "ami 10 january te jabo"

    assert find_unnamed("10.01.2027 তারিখে", message) == ("10.01.2027",)
    assert find_unnamed("10.01.2027 তারিখে", message, "Januar 2027") == ()
    assert find_unnamed("10.01.2027 তারিখে", message, "Az. 12027") == ("10.01.2027",)


def test_day_that_does_not_exist_is_no_date() -> None:
    allure.dynamic.story(VALUE_STORY)

    # The sources have the two numbers, but no date.
    assert find_unnamed("45.13", "45/13") == ("45.13",)
    assert find_unnamed("12 এবং 45", "45/12") == ()


@pytest.mark.parametrize(
    ("changes", "expected_place"),
    [
        pytest.param(
            {
                "replaced_sentences": [
                    {"old_sentence": PAY, "new_sentence": "আমি 60 € এবং 80 € দেব।"}
                ],
                "removed_values": ["80"],
            },
            ("replaced_sentences", 1),
            id="replaced-sentence",
        ),
        pytest.param(
            {"added_sentences": ["আমি আসব।", "আমি 80 € পাই।"]},
            ("added_sentences", 2),
            id="added-sentence",
        ),
        pytest.param(
            {"added_attachments": ["80 €-এর রসিদ"]},
            ("added_attachments", 1),
            id="added-attachment",
        ),
        pytest.param(
            {"new_questions": ["আপনি কি 80 € পান?"]},
            ("new_questions", 1),
            id="new-question",
        ),
    ],
)
def test_every_new_text_is_checked(
    changes: dict[str, Any], expected_place: tuple[str, int]
) -> None:
    allure.dynamic.story(VALUE_STORY)
    tool_input = UpdateReplyPreviewToolInput.model_validate(changes)

    refused = apply_preview_changes(
        PREVIEW, [QUESTION], tool_input, source_texts=["Ich zahle 70 €."]
    )
    accepted = apply_preview_changes(
        PREVIEW, [QUESTION], tool_input, source_texts=["Ich zahle 80 €."]
    )

    assert not isinstance(refused, ChangedPreview)
    assert [
        (problem.change_list, problem.position, problem.reason, problem.unnamed_values)
        for problem in refused
    ] == [(*expected_place, "value_not_named", ("80",))]
    assert isinstance(accepted, ChangedPreview)


def test_values_of_the_preview_and_its_questions_are_named() -> None:
    allure.dynamic.story(VALUE_STORY)
    tool_input = UpdateReplyPreviewToolInput.model_validate(
        {"added_sentences": ["আমি 12.02.2027 তারিখে 60 € আনব।"]}
    )

    result = apply_preview_changes(PREVIEW, [QUESTION], tool_input, source_texts=[])

    assert isinstance(result, ChangedPreview)


def test_unnamed_value_comes_before_a_missing_one() -> None:
    allure.dynamic.story(VALUE_STORY)
    tool_input = UpdateReplyPreviewToolInput.model_validate(
        {
            "replaced_sentences": [
                {"old_sentence": PAY, "new_sentence": "আমি মাসে 80,00 € দেব।"}
            ]
        }
    )

    result = apply_preview_changes(PREVIEW, [], tool_input, source_texts=[])

    # "Values missing" would only tell the model to give up the old value.
    assert not isinstance(result, ChangedPreview)
    assert [problem.reason for problem in result] == ["value_not_named"]


def test_sources_are_only_what_the_model_really_gets() -> None:
    allure.dynamic.story(VALUE_STORY)
    messages = [
        ChatMessage(role=ChatMessageRole.USER, text=text)
        for text in ("too old", "older", "newer")
    ]
    block = KnowledgeBlock(
        chunk_id=uuid4(), title="Title", source_url=None, text="Rule"
    )

    assert list_source_texts(
        letter_text="Letter",
        knowledge_blocks=[block],
        earlier_messages=messages,
        user_message="Question",
        history_message_limit=2,
    ) == ("Letter", "Title", "Rule", "older", "newer", "Question")
    assert list_source_texts(
        letter_text=None,
        knowledge_blocks=[],
        earlier_messages=[],
        user_message="Question",
        history_message_limit=2,
    ) == ("Question",)
