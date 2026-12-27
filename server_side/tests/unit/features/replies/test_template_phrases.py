"""Unit tests: the letter template writes the salutation and the closing (RAG §7.6).

Every name is invented.
"""

import allure
import pytest

from app.features.replies.template_phrases import remove_template_phrases

pytestmark = [allure.feature("replies")]

TEMPLATE_STORY = "RAG §7.6"
CONTENT = "ich sende Ihnen das Formular."


@pytest.mark.parametrize(
    ("first_paragraph", "is_removed"),
    [
        ("Sehr geehrte Damen und Herren,", True),
        ("sehr geehrte Damen und Herren", True),
        ("Sehr geehrte Frau Dr. Muster-Beispiel,", True),
        ("Sehr geehrter Herr Beispiel, sehr geehrte Frau Muster,", True),
        ("Sehr geehrtes Team der Wohngeldstelle,", True),
        ("Guten Tag,", True),
        ("Guten Tag Frau Öztürk!", True),
        ("Hallo Herr Šimić,", True),
        # A paragraph with content is never removed.
        ("Sehr geehrte Damen und Herren, ich sende Ihnen das Formular.", False),
        ("Sehr geehrte Damen und Herren, Anlage 1 fehlt.", False),
        ("Guten Tag, hiermit widerspreche ich.", False),
        ("Sehr geehrte Frau Muster hat angerufen.", False),
        ("Damen und Herren", False),
        ("Hallo 12", False),
    ],
    ids=[
        "usual",
        "without_a_comma",
        "title_and_double_name",
        "two_persons",
        "team",
        "good_day",
        "good_day_with_a_name",
        "hello",
        "with_a_sentence",
        "with_a_short_sentence",
        "good_day_with_a_sentence",
        "only_a_sentence",
        "no_greeting_word",
        "with_a_number",
    ],
)
def test_only_a_pure_salutation_is_removed(
    first_paragraph: str, is_removed: bool
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    paragraphs = remove_template_phrases([first_paragraph, CONTENT])

    assert paragraphs == ((CONTENT,) if is_removed else (first_paragraph, CONTENT))


@pytest.mark.parametrize(
    ("last_paragraphs", "is_removed"),
    [
        (["Mit freundlichen Grüßen"], True),
        (["Mit freundlichen Grüßen,"], True),
        (["mit freundlichem Gruß"], True),
        (["Freundliche Grüsse"], True),
        (["Viele Grüße Erika Beispiel"], True),
        (["Hochachtungsvoll"], True),
        (["MfG"], True),
        (["Mit freundlichen Grüßen", "Erika Beispiel"], True),
        (["Mit freundlichen Grüßen", "{{SENDER_FULL_NAME}}"], True),
        (
            [
                "Mit freundlichen Grüßen",
                "{{SENDER_FULL_NAME}}",
                "{{SENDER_ADDRESS}}",
                "{{CITY_AND_DATE}}",
            ],
            True,
        ),
        # A sentence after the greeting is content of the user.
        (["Mit freundlichen Grüßen", "Bitte rufen Sie mich an."], False),
        (["Mit freundlichen Grüßen und der Bitte um Antwort"], False),
        (["Mit freundlichen Grüßen bitte ich um 5 Tage."], False),
        (["Mit freundlichen Grüßenden"], False),
        (["Erika Beispiel"], False),
    ],
    ids=[
        "usual",
        "with_a_comma",
        "one_greeting",
        "swiss_spelling",
        "name_on_the_same_line",
        "very_formal",
        "short_form",
        "name_below",
        "placeholder_below",
        "three_placeholders_below",
        "sentence_below",
        "with_a_wish",
        "with_a_sentence",
        "longer_word",
        "only_a_name",
    ],
)
def test_only_a_pure_closing_is_removed(
    last_paragraphs: list[str], is_removed: bool
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    paragraphs = remove_template_phrases([CONTENT, *last_paragraphs])

    assert paragraphs == ((CONTENT,) if is_removed else (CONTENT, *last_paragraphs))


def test_greeting_in_the_middle_of_the_letter_stays() -> None:
    allure.dynamic.story(TEMPLATE_STORY)
    paragraphs = (CONTENT, "Guten Tag,", "Mit freundlichen Grüßen", *[CONTENT] * 4)

    assert remove_template_phrases(paragraphs) == paragraphs


@pytest.mark.parametrize(("name_count", "is_removed"), [(3, True), (4, False)])
def test_closing_is_removed_with_at_most_three_lines_of_names(
    name_count: int, is_removed: bool
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)
    paragraphs = (CONTENT, "Mit freundlichen Grüßen", *["Erika Beispiel"] * name_count)

    # A longer list of names can be content of the user, for example witnesses.
    assert remove_template_phrases(paragraphs) == (
        (CONTENT,) if is_removed else paragraphs
    )


@pytest.mark.parametrize(
    "paragraphs",
    [
        [],
        ["Guten Tag,"],
        ["Mit freundlichen Grüßen"],
        ["Guten Tag,", "Sehr geehrte Damen und Herren,", "MfG", "Erika Beispiel"],
    ],
    ids=["empty", "only_a_salutation", "only_a_closing", "both"],
)
def test_letter_with_only_template_phrases_has_no_paragraph_left(
    paragraphs: list[str],
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    assert remove_template_phrases(paragraphs) == ()
