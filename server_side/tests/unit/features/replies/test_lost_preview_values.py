"""Unit tests: a new preview must not lose a date or a number of the old one.

The model writes the whole preview again for every change, so it can drop a sentence
that nobody wanted to change (T-256). Every text is invented.
"""

import allure
import pytest

from app.features.replies.letter_facts import find_lost_values
from app.features.replies.tools import (
    ReplyPreviewValuesMissingToolOutput,
    UpdateReplyPreviewToolInput,
    UpdateReplyPreviewToolOutput,
    check_new_preview,
)
from app.integrations.llm.tools import ToolRunResult

pytestmark = [allure.feature("replies")]

CHECK_STORY = "RAG §7.8"
PRIVACY_STORY = "SECURITY §15"

LETTER_SENTENCE = "চিঠিতে 15.01.2027 তারিখের মধ্যে কাগজ চাওয়া হয়েছে।"
PAY_SENTENCE = "আমি মাসে 60,00 € দিতে চাই।"

# The error of the trial with the real model, with other values: the new text has
# kept the reason of the refusal, but not the day of the application.
REFUSAL_PREVIEW = (
    "উদ্দেশ্য: আমি 09.12.2026 তারিখের চিঠির উত্তর দিচ্ছি।\n"
    "বিষয়বস্তু: আমি চিঠিটি পেয়েছি। আমার 02.11.2026 তারিখের আবেদন নাকচ করা হয়েছে, কারণ "
    "আয় সীমার চেয়ে 141,20 € বেশি।\n"
    "সংযুক্তি: নেই"
)
SHORTENED_PREVIEW = (
    "উদ্দেশ্য: আমি 09.12.2026 তারিখের চিঠির বিরুদ্ধে আপত্তি জানাচ্ছি।\n"
    "বিষয়বস্তু: আমার আবেদন নাকচ করা হয়েছে, কারণ আয় সীমার চেয়ে 141,20 € বেশি। আমার আয় "
    "এখন মাসে 1.820,00 €।\n"
    "সংযুক্তি: নেই"
)


@pytest.mark.parametrize(
    ("old_text", "new_text"),
    [
        pytest.param(
            LETTER_SENTENCE, f"{LETTER_SENTENCE} আমি কাজ করিনি।", id="sentence-added"
        ),
        pytest.param("আয় 1950 €", "আয় 1.950,00 €", id="amount-with-groups"),
        pytest.param("আয় 163,50 €", "আয় ১৬৩,৫০ ইউরো", id="bengali-digits"),
        pytest.param("15.01.2027", "১৫.০১.২০২৭-এর মধ্যে", id="date-in-bengali-digits"),
        pytest.param("৫ মে ২০২৭ তারিখে", "05.05.2027 তারিখে", id="month-name-before"),
        pytest.param("05.05.2027 তারিখে", "৫ মে ২০২৭ তারিখে", id="month-name-after"),
        pytest.param("৫ মে আসব", "05.05.2027 তারিখে আসব", id="year-added"),
        pytest.param("60 € এবং আবার 60 €", "একবার 60 €", id="value-twice-and-once"),
        pytest.param("আমি কাগজ পাঠাব।", "আমি আসব।", id="no-number"),
        pytest.param("নম্বর 1.23.4", "নম্বর 1.23.4 আছে", id="unreadable-number"),
    ],
)
def test_value_that_is_still_there_is_not_lost(old_text: str, new_text: str) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert find_lost_values(old_text, new_text, []) == ()


@pytest.mark.parametrize(
    ("old_text", "new_text", "lost_values"),
    [
        pytest.param(LETTER_SENTENCE, "চিঠি পেয়েছি।", ("15.01.2027",), id="date"),
        pytest.param(PAY_SENTENCE, "আমি দিতে চাই।", ("60,00",), id="amount"),
        pytest.param(PAY_SENTENCE, "আমি 75,00 € চাই।", ("60,00",), id="replaced"),
        pytest.param("60 € আর 60 €", "কিছু না", ("60",), id="twice-in-the-old-text"),
        pytest.param("৫ মে ২০২৭", "মে মাসে", ("05.05.2027",), id="month-name"),
        pytest.param("15.01.2027", "15.01.2028", ("15.01.2027",), id="other-year"),
        pytest.param("আমার ৩ সন্তান", "আমার সন্তান", ("3",), id="one-digit"),
        pytest.param("নম্বর 1.23.4", "নম্বর 1.23.5", ("1.23.4",), id="unreadable"),
        # The year still stands in the date, but not with its month.
        pytest.param(
            "16.12.2026 এবং নভেম্বর 2026", "16.12.2026", ("2026",), id="year-of-a-month"
        ),
        pytest.param(
            REFUSAL_PREVIEW, SHORTENED_PREVIEW, ("02.11.2026",), id="real-error"
        ),
    ],
)
def test_lost_value_is_found(
    old_text: str, new_text: str, lost_values: tuple[str, ...]
) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert find_lost_values(old_text, new_text, []) == lost_values


@pytest.mark.parametrize(
    ("removed_values", "lost_values"),
    [
        pytest.param(["60,00 €", "150"], (), id="both-named"),
        # Together, "60 150" would be one number.
        pytest.param(["60", "150"], (), id="bare-numbers"),
        pytest.param(["৬০ ইউরো", "১৫০,০০"], (), id="other-spelling"),
        pytest.param(["60"], ("150",), id="one-named"),
        # The user never spoke about 70, so the two real values are still missing.
        pytest.param(["70"], ("60,00", "150"), id="wrong-value"),
        pytest.param(["সব"], ("60,00", "150"), id="no-value"),
    ],
)
def test_value_can_be_removed_on_purpose(
    removed_values: list[str], lost_values: tuple[str, ...]
) -> None:
    allure.dynamic.story(CHECK_STORY)
    old_text = "আমি 60,00 € দেব আর 150 € পাই।"

    assert find_lost_values(old_text, "আমি টাকা দেব।", removed_values) == lost_values


def test_attachment_with_a_date_can_be_removed() -> None:
    allure.dynamic.story(CHECK_STORY)
    old_text = "সংযুক্তি:\n- 01.10.2026 তারিখের চুক্তি\n- বেতনের হিসাব"
    new_text = "সংযুক্তি:\n- বেতনের হিসাব"

    assert find_lost_values(old_text, new_text, []) == ("01.10.2026",)
    assert find_lost_values(old_text, new_text, ["১ অক্টোবর ২০২৬"]) == ()


def test_refused_preview_gives_only_the_missing_values() -> None:
    allure.dynamic.story(PRIVACY_STORY)
    tool_input = UpdateReplyPreviewToolInput(
        preview_text=SHORTENED_PREVIEW, open_questions=()
    )

    output = check_new_preview(REFUSAL_PREVIEW, tool_input)

    # Another class than an accepted one, so the chat can never save it.
    assert not isinstance(output, UpdateReplyPreviewToolOutput)
    assert output == ReplyPreviewValuesMissingToolOutput(missing_values=("02.11.2026",))
    run_result = ToolRunResult(output=output, error_code=None)
    assert run_result.build_text_for_model() == (
        "<tool_result>\n"
        '{"updated": false, "missing_values": ["02.11.2026"]}\n'
        "</tool_result>"
    )
    assert "02.11" not in f"{output!r} {output} {run_result!r} {tool_input!r}"


def test_accepted_preview_goes_to_the_chat_unchanged() -> None:
    allure.dynamic.story(CHECK_STORY)
    tool_input = UpdateReplyPreviewToolInput(
        preview_text=SHORTENED_PREVIEW,
        open_questions=("আর কিছু?",),
        removed_values=("02.11.2026",),
    )

    output = check_new_preview(REFUSAL_PREVIEW, tool_input)

    assert output == UpdateReplyPreviewToolOutput(
        preview_text=SHORTENED_PREVIEW, open_questions=("আর কিছু?",)
    )
