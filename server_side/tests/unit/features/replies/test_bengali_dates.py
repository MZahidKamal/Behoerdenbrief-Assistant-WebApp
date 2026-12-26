"""Unit tests: a German letter may use a date with a Bengali month name (RAG §8.1).

The tests go through the whole check of the German letter. Every date is invented.
"""

import unicodedata
from typing import Literal

import allure
import pytest

from app.integrations.llm.answers import LlmAnswerProblem
from tests.support.german_letter_answers import read_german_letter
from tests.support.reply_step_answers import find_answer_problem

pytestmark = [allure.feature("replies")]

CHECK_STORY = "RAG §8.1"

INVENTED = LlmAnswerProblem.INVENTED_DATE


async def _find_date_problem(
    reply_preview: str, german_date: str, letter_text: str | None = None
) -> LlmAnswerProblem | None:
    return await find_answer_problem(
        read_german_letter(
            reply_preview=reply_preview,
            letter_text=letter_text,
            body_paragraphs=[f"Ich komme am {german_date} zu Ihnen."],
        )
    )


@pytest.mark.parametrize("unicode_form", ["NFC", "NFD"])
@pytest.mark.parametrize(
    ("month", "month_name"),
    [
        (1, "জানুয়ারি"),
        (1, "জানুয়ারী"),
        (2, "ফেব্রুয়ারি"),
        (2, "ফেব্রুয়ারী"),
        (3, "মার্চ"),
        (4, "এপ্রিল"),
        (5, "মে"),
        (6, "জুন"),
        (7, "জুলাই"),
        (8, "আগস্ট"),
        (8, "অগাস্ট"),
        (8, "আগষ্ট"),
        (9, "সেপ্টেম্বর"),
        (10, "অক্টোবর"),
        (11, "নভেম্বর"),
        (11, "নবেম্বর"),
        (12, "ডিসেম্বর"),
    ],
)
async def test_every_bengali_month_name_is_a_source(
    month: int, month_name: str, unicode_form: Literal["NFC", "NFD"]
) -> None:
    allure.dynamic.story(CHECK_STORY)
    preview = unicodedata.normalize(unicode_form, f"আমি ১৪ {month_name} ২০২৭ আসব।")
    other_month = month % 12 + 1

    assert await _find_date_problem(preview, f"14.{month:02}.2027") is None
    assert await _find_date_problem(preview, f"15.{month:02}.2027") == INVENTED
    assert await _find_date_problem(preview, f"14.{month:02}.2028") == INVENTED
    assert await _find_date_problem(preview, f"14.{other_month:02}.2027") == INVENTED


@pytest.mark.parametrize(
    ("preview", "german_date", "expected_problem"),
    [
        ("৫ মে ২০২৭", "05.05.2027", None),
        ("5 মে", "05.05.2027", None),
        ("৫ মে", "5. Mai", None),
        ("১লা মে ২০২৭", "01.05.2027", None),
        ("২রা মে ২০২৭", "02.05.2027", None),
        ("৪ঠা মে ২০২৭", "04.05.2027", None),
        ("১৫ই জানুয়ারি", "15.01.2027", None),
        ("২১শে মে ২০২৭", "21.05.2027", None),
        ("১৫-ই মে, ২০২৭", "15.05.2027", None),
        ("২০২৭ সালের ৫ মে", "05.05.2027", None),
        ("২০২৭ সালের ৫ মে", "05.05.2028", INVENTED),
        ("৫ মের মধ্যে", "05.05.2027", None),
        ("৫ এপ্রিলের মধ্যে", "05.04.2027", None),
        ("৫ মে মাসে", "05.05.2027", None),
        ("৫ ডিসেম্\u200dবর ২০২৭", "05.12.2027", None),
        ("৫ ডিসেম্\u200cবর ২০২৭", "05.12.2027", None),
        # An amount and a time after the date are no year.
        ("৫ মে ২০০০ ইউরো", "05.05.2027", None),
        ("৫ মে ১০টায়", "05.05.2027", None),
        # "Five girls", a number, and a day that does not exist.
        ("৫ মেয়ে", "05.05.2027", INVENTED),
        ("২.৫ মে", "05.05.2027", INVENTED),
        ("১০৫ মে", "05.05.2027", INVENTED),
        ("৩১ জুন ২০২৭", "30.06.2027", INVENTED),
        ("মে ২০২৭", "05.05.2027", INVENTED),
    ],
    ids=[
        "with_a_year",
        "without_a_year",
        "no_year_on_both_sides",
        "first",
        "second",
        "fourth",
        "fifteenth",
        "twenty_first",
        "hyphen_and_comma",
        "year_first",
        "year_first_other_year",
        "short_ending",
        "long_ending",
        "word_for_month",
        "joiner",
        "non_joiner",
        "amount_after_the_date",
        "time_after_the_date",
        "longer_word",
        "decimal_number",
        "longer_number",
        "no_real_day",
        "no_day",
    ],
)
async def test_usual_forms_of_a_bengali_date_are_read(
    preview: str, german_date: str, expected_problem: LlmAnswerProblem | None
) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert await _find_date_problem(preview, german_date) == expected_problem


async def test_bengali_date_counts_only_in_the_preview() -> None:
    allure.dynamic.story(CHECK_STORY)

    problem = await _find_date_problem("চিঠি", "05.05.2027", letter_text="৫ মে ২০২৭")

    assert problem == INVENTED
