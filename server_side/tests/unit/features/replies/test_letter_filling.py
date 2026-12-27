"""Unit tests: the sender data in the German letter (RAG §7.6, SECURITY §9.1).

Every person, address and text is invented.
"""

import logging
import random
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, date, datetime

import allure
import pytest

from app.core.date_and_time import get_berlin_calendar_day
from app.features.replies.constants import GermanLetterPlaceholder
from app.features.replies.exceptions import (
    LetterPlaceholderWrongError,
    LetterSenderDataMissingError,
)
from app.features.replies.letter_filling import (
    build_letter_sender_texts,
    fill_german_letter,
)
from app.features.replies.schemas import FilledGermanLetter, GermanLetterResult
from app.features.users.service import LetterSender
from app.integrations.llm.answers import LlmAnswerInvalidError, LlmAnswerProblem
from tests.support.module_imports import find_reached_modules

pytestmark = [allure.feature("replies")]

FILLING_STORY = "SECURITY §9.1"
TEMPLATE_STORY = "RAG §7.6"

DAY = date(2026, 12, 3)
NAME = "Erika Beispiel"
ADDRESS = "Musterstraße 1, 10115 Berlin"
CITY_AND_DATE = "Berlin, 03.12.2026"
NAME_SIGN = "{{SENDER_FULL_NAME}}"
ADDRESS_SIGN = "{{SENDER_ADDRESS}}"
DATE_SIGN = "{{CITY_AND_DATE}}"


def _build_sender(**values: str | None) -> LetterSender:
    all_values: dict[str, str | None] = {
        "first_name": "Erika",
        "last_name": "Beispiel",
        "address_line": "Musterstraße 1",
        "postal_code": "10115",
        "city": "Berlin",
    }
    return LetterSender.model_validate(all_values | values)


def _fill(
    paragraphs: Sequence[str] = ("Guter Text.",),
    *,
    subject: str = "Antrag",
    attachments: Sequence[str] = (),
    sender: LetterSender | None = None,
    calendar_day: date = DAY,
) -> FilledGermanLetter:
    letter = GermanLetterResult(
        subject=subject,
        body_paragraphs=tuple(paragraphs),
        attachments=tuple(attachments),
        used_placeholders=(),
    )
    return fill_german_letter(
        letter, sender=sender or _build_sender(), calendar_day=calendar_day
    )


def test_filled_letter_has_the_same_sender_texts_everywhere() -> None:
    allure.dynamic.story(FILLING_STORY)

    filled = _fill(
        [f"Ich, {NAME_SIGN}, wohne hier: {ADDRESS_SIGN}. {NAME_SIGN}{DATE_SIGN}"],
        subject=f"Umzug von {NAME_SIGN}",
        attachments=["Mietvertrag", f"Erklärung, {DATE_SIGN}"],
    )

    assert filled.model_dump() == {
        "sender": {
            "full_name": NAME,
            "street_line": "Musterstraße 1",
            "city_line": "10115 Berlin",
            "address": ADDRESS,
            "city_and_date": CITY_AND_DATE,
        },
        "subject": f"Umzug von {NAME}",
        "body_paragraphs": (
            f"ich, {NAME}, wohne hier: {ADDRESS}. {NAME}{CITY_AND_DATE}",
        ),
        "attachments": ("Mietvertrag", f"Erklärung, {CITY_AND_DATE}"),
    }


@pytest.mark.parametrize("place", ["subject", "paragraph", "attachment"])
@pytest.mark.parametrize(
    ("placeholder", "value"),
    [(NAME_SIGN, NAME), (ADDRESS_SIGN, ADDRESS), (DATE_SIGN, CITY_AND_DATE)],
    ids=["name", "address", "city_and_date"],
)
def test_every_placeholder_is_filled_in_every_text(
    placeholder: str, value: str, place: str
) -> None:
    allure.dynamic.story(FILLING_STORY)
    text = f"Vorher {placeholder} nachher"

    filled = _fill(
        [text if place == "paragraph" else "Guter Text."],
        subject=text if place == "subject" else "Antrag",
        attachments=[text] if place == "attachment" else [],
    )

    texts = {
        "subject": filled.subject,
        "paragraph": filled.body_paragraphs[0],
        "attachment": "".join(filled.attachments),
    }
    assert texts[place] == f"Vorher {value} nachher"


def test_letter_without_placeholders_stays_as_it_is() -> None:
    allure.dynamic.story(FILLING_STORY)

    filled = _fill(["Erster Satz.", "Zweiter Satz."], attachments=["Vertrag"])

    assert filled.subject == "Antrag"
    assert filled.body_paragraphs == ("Erster Satz.", "Zweiter Satz.")
    assert filled.attachments == ("Vertrag",)


@pytest.mark.parametrize(
    ("paragraph", "expected_paragraph"),
    [
        ("Ich bitte um Raten.", "ich bitte um Raten."),
        ("In Ihrem Schreiben steht es.", "in Ihrem Schreiben steht es."),
        ("Hiermit widerspreche ich.", "hiermit widerspreche ich."),
        ("Für Ihre Hilfe danke ich.", "für Ihre Hilfe danke ich."),
        ("Leider, so ist es.", "leider, so ist es."),
        # The start of a longer word is no word.
        ("Inge Beispiel ist meine Mutter.", None),
        ("Mitglied bin ich seit 2020.", None),
        ("In-vitro-Kosten habe ich keine.", None),
        ("Zu-Fuß-Wege sind kurz.", None),
        # The polite form always has a capital letter.
        ("Sie haben mir geschrieben.", None),
        ("Ihr Schreiben habe ich gelesen.", None),
        ("Ihre Fragen beantworte ich.", None),
        ("Ihnen danke ich.", None),
        # A noun, a word outside of the list, and capital letters on purpose.
        ("Unterlagen habe ich keine.", None),
        ("Bitte prüfen Sie es.", None),
        ("ICH bitte um Raten.", None),
    ],
)
def test_first_word_after_the_salutation_is_small_when_it_can_be(
    paragraph: str, expected_paragraph: str | None
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    filled = _fill([paragraph])

    assert filled.body_paragraphs == (expected_paragraph or paragraph,)


@pytest.mark.parametrize(
    "removed_paragraphs",
    [
        [],
        ["Sehr geehrte Damen und Herren,"],
        [NAME_SIGN, ADDRESS_SIGN, "Sehr geehrte Damen und Herren,"],
    ],
    ids=["nothing", "salutation", "sender_and_salutation"],
)
def test_only_the_first_printed_paragraph_gets_a_small_word(
    removed_paragraphs: list[str],
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    filled = _fill(
        [*removed_paragraphs, "Ich bitte um Raten.", "Ich danke Ihnen."],
        subject="In eigener Sache",
        attachments=["Mit Datum"],
    )

    assert filled.body_paragraphs == ("ich bitte um Raten.", "Ich danke Ihnen.")
    assert filled.subject == "In eigener Sache"
    assert filled.attachments == ("Mit Datum",)


@pytest.mark.parametrize(
    ("sender_values", "sign", "expected_start"),
    [
        ({"first_name": "In"}, NAME_SIGN, "In Beispiel"),
        ({"address_line": "Am Markt 5"}, ADDRESS_SIGN, "Am Markt 5, 10115 Berlin"),
        ({"city": "Zu Beispiel"}, DATE_SIGN, "Zu Beispiel, 03.12.2026"),
    ],
    ids=["name", "street", "city"],
)
def test_sender_at_the_start_keeps_its_capital_letter(
    sender_values: dict[str, str], sign: str, expected_start: str
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    filled = _fill([f"{sign} ist richtig."], sender=_build_sender(**sender_values))

    assert filled.body_paragraphs == (f"{expected_start} ist richtig.",)


@pytest.mark.parametrize(
    "name",
    [
        "\\",
        r"\1",
        r"\g<0>",
        "$1",
        "{",
        "}}",
        ADDRESS_SIGN,
        NAME_SIGN,
        "Jürgen",
        "O'Neil",
        "Anna-Lena",
        "A & <b>",
    ],
    ids=[
        "backslash",
        "group_one",
        "whole_match",
        "dollar",
        "open_brace",
        "closed_braces",
        "another_placeholder",
        "own_placeholder",
        "umlaut",
        "apostrophe",
        "double_name",
        "html_signs",
    ],
)
def test_signs_in_a_name_are_never_read_as_a_command(name: str) -> None:
    allure.dynamic.story(FILLING_STORY)

    filled = _fill([f"Ich bin {NAME_SIGN}."], sender=_build_sender(first_name=name))

    assert filled.body_paragraphs == (f"ich bin {name} Beispiel.",)
    assert filled.sender.full_name == f"{name} Beispiel"


@pytest.mark.parametrize("place", ["subject", "paragraph", "attachment"])
@pytest.mark.parametrize("text", ["Geheim {{NAME}}", "Geheim {", "Geheim }"])
def test_wrong_placeholder_stops_the_filling(text: str, place: str) -> None:
    allure.dynamic.story(FILLING_STORY)

    with pytest.raises(LetterPlaceholderWrongError) as raised:
        _fill(
            ["Guter Text.", text if place == "paragraph" else "Noch ein Text."],
            subject=text if place == "subject" else "Antrag",
            attachments=[text] if place == "attachment" else [],
        )

    assert "Geheim" not in f"{raised.value} {raised.value!r}"


@pytest.mark.parametrize(
    "field_name", ["first_name", "last_name", "address_line", "postal_code", "city"]
)
@pytest.mark.parametrize("value", [None, "", " \n", "\u200b"])
def test_missing_sender_value_stops_the_filling(
    field_name: str, value: str | None
) -> None:
    allure.dynamic.story(FILLING_STORY)
    sender = _build_sender(**{field_name: value})

    # The letter uses no placeholder, but the template prints the sender.
    with pytest.raises(LetterSenderDataMissingError) as raised:
        _fill(sender=sender)

    error_text = f"{raised.value} {raised.value!r}"
    for shown_value in ("Erika", "Beispiel", "Musterstraße", "10115", "Berlin"):
        assert shown_value not in error_text


def test_line_break_in_the_address_becomes_a_space() -> None:
    allure.dynamic.story(FILLING_STORY)

    sender_texts = build_letter_sender_texts(
        _build_sender(address_line="Musterstraße 1\nHinterhaus", city=" Bad\r\nAib "),
        DAY,
    )

    assert sender_texts.address == "Musterstraße 1 Hinterhaus, 10115 Bad Aib"
    assert sender_texts.city_and_date == "Bad Aib, 03.12.2026"


@pytest.mark.parametrize(
    ("moment", "expected_text"),
    [
        (datetime(2026, 7, 1, 21, 59, 59, tzinfo=UTC), "Berlin, 01.07.2026"),
        (datetime(2026, 7, 1, 22, 0, tzinfo=UTC), "Berlin, 02.07.2026"),
        (datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC), "Berlin, 31.12.2026"),
        (datetime(2026, 12, 31, 23, 0, tzinfo=UTC), "Berlin, 01.01.2027"),
    ],
    ids=["summer_before", "summer_after", "year_before", "year_after"],
)
def test_date_of_the_letter_is_the_day_in_berlin(
    moment: datetime, expected_text: str
) -> None:
    allure.dynamic.story(FILLING_STORY)

    filled = _fill(calendar_day=get_berlin_calendar_day(moment))

    assert filled.sender.city_and_date == expected_text


@pytest.mark.parametrize(
    "paragraph",
    [
        NAME_SIGN,
        ADDRESS_SIGN,
        DATE_SIGN,
        f"{NAME_SIGN}, {ADDRESS_SIGN}",
        f"{DATE_SIGN} {NAME_SIGN}",
        "ERIKA  BEISPIEL",
        "- Erika Beispiel -",
        "Musterstraße 1",
        "Musterstrasse 1",
        "10115 Berlin",
        "Musterstraße 1 | 10115 Berlin",
    ],
)
@pytest.mark.parametrize("is_at_start", [True, False], ids=["start", "end"])
def test_paragraph_with_only_the_sender_is_removed(
    paragraph: str, *, is_at_start: bool
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)
    sentences = ["Erster Satz.", "Zweiter Satz."]
    paragraphs = (
        [paragraph, *sentences] if is_at_start else [*sentences, "MfG", paragraph]
    )

    assert _fill(paragraphs).body_paragraphs == ("Erster Satz.", "Zweiter Satz.")


@pytest.mark.parametrize(
    ("last_paragraphs", "kept_count"),
    [
        ([ADDRESS_SIGN], 1),
        (["Musterstraße 1"], 1),
        (["10115 Berlin"], 1),
        (["Musterstraße 1", "10115 Berlin"], 2),
        # Only the lines of the template below the address go away.
        ([ADDRESS, DATE_SIGN, DATE_SIGN], 1),
        ([DATE_SIGN, ADDRESS], 2),
        # The name makes a signature of all lines beside it.
        ([NAME_SIGN, ADDRESS], 0),
        ([ADDRESS, NAME_SIGN], 0),
        ([f"{NAME_SIGN}, {ADDRESS_SIGN}"], 0),
        ([NAME_SIGN], 0),
        ([DATE_SIGN], 0),
        # So does a closing directly above them.
        (["Mit freundlichen Grüßen", ADDRESS], 0),
        (["Mit freundlichen Grüßen Erika Beispiel", ADDRESS], 0),
        (["Mit freundlichen Grüßen:", ADDRESS], 0),
        (["Mit freundlichen Grüßen:", "Musterstraße 1", "10115 Berlin"], 0),
        # A closing below an address says nothing about the address.
        ([ADDRESS, "Mit freundlichen Grüßen", NAME_SIGN], 1),
    ],
)
def test_address_at_the_end_is_removed_only_from_a_signature(
    last_paragraphs: list[str], kept_count: int
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    paragraphs = _fill(
        ["Guter Text.", "Meine neue Adresse lautet", *last_paragraphs]
    ).body_paragraphs

    kept_texts = [
        text.replace(ADDRESS_SIGN, ADDRESS).replace(DATE_SIGN, CITY_AND_DATE)
        for text in last_paragraphs[:kept_count]
    ]
    assert paragraphs == ("Guter Text.", "Meine neue Adresse lautet", *kept_texts)


@pytest.mark.parametrize(
    ("paragraphs", "expected_paragraphs"),
    [
        # First the name and the closing, then the name above them.
        (["Guter Text.", NAME_SIGN, "MfG", ADDRESS_SIGN], ("Guter Text.",)),
        (["Guter Text.", DATE_SIGN, "MfG", NAME_SIGN], ("Guter Text.",)),
        ([NAME_SIGN, "Guten Tag,", DATE_SIGN, "Guter Text."], ("Guter Text.",)),
    ],
    ids=["name_above_closing", "date_above_closing", "date_below_salutation"],
)
def test_both_rules_run_until_nothing_changes(
    paragraphs: list[str], expected_paragraphs: tuple[str, ...]
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    assert _fill(paragraphs).body_paragraphs == expected_paragraphs


@pytest.mark.parametrize(
    "closing",
    ["Mit freundlichen Grüßen:", "MfG :", "Viele Grüße: Erika Beispiel"],
)
def test_closing_with_a_colon_announces_nothing(closing: str) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    assert _fill(["Guter Text.", closing, NAME_SIGN]).body_paragraphs == (
        "Guter Text.",
    )


def test_other_line_with_a_colon_below_a_closing_stays() -> None:
    allure.dynamic.story(TEMPLATE_STORY)
    paragraphs = ("Guter Text.", "Mit freundlichen Grüßen", "Anlagen:")

    assert _fill(paragraphs).body_paragraphs == paragraphs


@pytest.mark.parametrize(
    "paragraph",
    [
        f"Der Name ist {NAME_SIGN}.",
        f"Name: {NAME_SIGN}",
        f"{ADDRESS_SIGN} ist meine Adresse.",
        "Erika",
        "Beispiel Erika",
        "Erika Beispielmann",
        "Musterstraße 12",
        "Berlin, 04.12.2026",
        "...",
    ],
)
def test_paragraph_with_other_content_stays(paragraph: str) -> None:
    allure.dynamic.story(TEMPLATE_STORY)
    expected_text = paragraph.replace(NAME_SIGN, NAME).replace(ADDRESS_SIGN, ADDRESS)

    paragraphs = _fill([paragraph, "Mitte.", paragraph]).body_paragraphs

    assert paragraphs == (expected_text, "Mitte.", expected_text)


def test_sender_paragraph_between_two_sentences_stays() -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    paragraphs = _fill(["Meine Adresse:", ADDRESS_SIGN, "Danke."]).body_paragraphs

    assert paragraphs == ("Meine Adresse:", ADDRESS, "Danke.")


@pytest.mark.parametrize(
    "paragraphs",
    [
        ["Guter Text.", "Meine neue Adresse:", ADDRESS],
        ["Guter Text.", "Meine neue Adresse:", "Musterstraße 1", "10115 Berlin"],
        ["Guter Text.", "Der Vertrag läuft auf:", NAME],
        ["Meine neue Adresse:", ADDRESS],
        ["Meine neue Adresse: ", ADDRESS],
        ["Meine neue Adresse:\u200b\u00a0\u2060", ADDRESS],
        # A sender line can announce the next one too.
        ["Guter Text.", f"{NAME}:", ADDRESS],
    ],
    ids=[
        "one_paragraph",
        "several_paragraphs",
        "name",
        "only_the_line_with_the_colon",
        "space_behind",
        "invisible_signs_behind",
        "sender_line_with_a_colon",
    ],
)
def test_sender_below_a_line_with_a_colon_stays(paragraphs: list[str]) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    assert _fill(paragraphs).body_paragraphs == tuple(paragraphs)


@pytest.mark.parametrize(
    ("paragraphs", "expected_paragraphs"),
    [
        (
            ["Neue Adresse:", ADDRESS, "Mit freundlichen Grüßen", NAME, ADDRESS],
            ("Neue Adresse:", ADDRESS),
        ),
        (["Es fehlt noch:", "Mit freundlichen Grüßen", NAME], ("Es fehlt noch:",)),
        (
            ["Es fehlt noch:", "Ein Vertrag.", NAME],
            ("Es fehlt noch:", "Ein Vertrag."),
        ),
        (["Um 10:30 Uhr komme ich.", NAME], ("Um 10:30 Uhr komme ich.",)),
        ([f"{NAME}:", ADDRESS, "Guter Text."], ("Guter Text.",)),
    ],
    ids=[
        "address_then_closing",
        "closing_directly_below",
        "sentence_between",
        "colon_inside",
        "at_the_start",
    ],
)
def test_colon_that_announces_nothing_keeps_no_sender(
    paragraphs: list[str], expected_paragraphs: tuple[str, ...]
) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    assert _fill(paragraphs).body_paragraphs == expected_paragraphs


def test_greetings_next_to_a_removed_sender_block_are_removed_too() -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    filled = _fill(
        [
            NAME_SIGN,
            "Musterstraße 1",
            "10115 Berlin",
            DATE_SIGN,
            "Sehr geehrte Damen und Herren,",
            "Guter Text.",
            "Mit freundlichen Grüßen",
            NAME_SIGN,
            "Musterstraße 1",
            "10115 Berlin",
        ]
    )

    assert filled.body_paragraphs == ("Guter Text.",)


@pytest.mark.parametrize(
    "paragraphs",
    [[], [NAME_SIGN], [NAME_SIGN, "MfG", ADDRESS_SIGN]],
    ids=["empty", "only_the_name", "only_template_parts"],
)
def test_letter_without_a_paragraph_is_a_missing_text(paragraphs: list[str]) -> None:
    allure.dynamic.story(TEMPLATE_STORY)

    with pytest.raises(LlmAnswerInvalidError) as raised:
        _fill(paragraphs)

    assert raised.value.problem == LlmAnswerProblem.MISSING_TEXT


def test_random_letters_are_filled_like_in_a_simple_model() -> None:
    allure.dynamic.story(FILLING_STORY)
    random_numbers = random.Random(20_261_227)  # noqa: S311 - test data only
    outcomes: Counter[str] = Counter()
    values = {NAME_SIGN: NAME, ADDRESS_SIGN: ADDRESS, DATE_SIGN: CITY_AND_DATE}
    sender_pieces = [*values, "Musterstraße 1", "10115 BERLIN"]
    # Each word has a letter or a digit, and none is a part of the sender or of a
    # greeting. A sign alone, such as "$", would count like a comma.
    words = ["Satz", "ist", "\\1", "$1", "Miete 450 €"]

    for round_number in range(1_500):
        # The first round is the empty case: no paragraph at all.
        paragraph_count = 0 if round_number == 0 else random_numbers.randint(0, 6)
        # A paragraph is a list of pieces, so the model needs no comparison.
        rows: list[list[str]] = []
        for _ in range(paragraph_count):
            kinds = random_numbers.choice(
                [sender_pieces, [*sender_pieces, *words], words]
            )
            row = random_numbers.choices(kinds, k=random_numbers.randint(1, 4))
            if random_numbers.random() < 0.2:
                row.append(":")
            rows.append(row)

        # The simple model: cut the rows that hold only pieces of the sender.
        kept = list(rows)
        while kept and set(kept[0]) <= {*sender_pieces, ":"}:
            kept.pop(0)
        last_rows: list[list[str]] = []
        while kept and set(kept[-1]) <= {*sender_pieces, ":"}:
            last_rows.insert(0, kept.pop())
        # The row before each of the last rows can announce them.
        is_announced = any(row[-1] == ":" for row in [*kept[-1:], *last_rows[:-1]])
        # Without a name, only the place and the date below an address go away.
        has_name = any(NAME_SIGN in row for row in last_rows)
        if not is_announced and not has_name:
            while last_rows and set(last_rows[-1]) <= {DATE_SIGN, ":"}:
                last_rows.pop()
        has_kept_address = bool(last_rows) and not is_announced and not has_name
        if is_announced or has_kept_address:
            kept += last_rows
        expected = tuple(
            " ".join(values.get(piece, piece) for piece in row) for row in kept
        )

        actual: tuple[str, ...] = ()
        try:
            actual = _fill([" ".join(row) for row in rows]).body_paragraphs
        except LlmAnswerInvalidError as error:
            assert error.problem == LlmAnswerProblem.MISSING_TEXT
        assert actual == expected, f"round {round_number}"

        outcomes["nothing left"] += bool(rows) and not kept
        outcomes["cut"] += 0 < len(kept) < len(rows)
        outcomes["sender row inside"] += any(
            all(piece in sender_pieces for piece in row) for row in kept
        )
        outcomes["announced"] += bool(last_rows) and is_announced
        outcomes["address kept"] += has_kept_address

    # Each rare case really occurs.
    assert outcomes["address kept"] >= 50
    assert min(outcomes[name] for name in ("nothing left", "cut")) >= 50
    assert min(outcomes[name] for name in ("sender row inside", "announced")) >= 50


def test_long_paragraph_of_a_repeated_name_is_read_quickly() -> None:
    allure.dynamic.story(FILLING_STORY)
    sender = _build_sender(
        first_name="A", last_name="A", address_line="AAAA", postal_code="A", city="AA"
    )

    # With a repeated choice in a pattern, this would never end.
    paragraph = "A" * 4_000 + "b"

    assert _fill([paragraph], sender=sender).body_paragraphs == (paragraph,)


def test_nothing_of_the_filled_letter_is_in_a_log_or_a_repr(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("SECURITY §15")

    with caplog.at_level(logging.DEBUG, logger="app"):
        filled = _fill([f"Ich bin {NAME_SIGN}.", NAME_SIGN])

    assert caplog.records == []
    shown_texts = f"{filled} {filled!r} {filled.sender} {filled.sender!r}"
    for value in ("Erika", "Beispiel", "Musterstraße", "10115", "Berlin", "Antrag"):
        assert value not in shown_texts


def test_every_placeholder_of_the_prompt_has_a_value() -> None:
    allure.dynamic.story(FILLING_STORY)

    filled = _fill([f"Text {' '.join(GermanLetterPlaceholder)}"])

    assert filled.body_paragraphs == (f"Text {NAME} {ADDRESS} {CITY_AND_DATE}",)


def test_filling_reaches_users_but_users_never_reach_replies() -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    modules_of_filling = find_reached_modules("app.features.replies.letter_filling")
    modules_of_users = find_reached_modules("app.features.users.service")

    assert "app.features.users.service" in modules_of_filling
    assert not [
        name for name in modules_of_users if name.startswith("app.features.replies")
    ]
