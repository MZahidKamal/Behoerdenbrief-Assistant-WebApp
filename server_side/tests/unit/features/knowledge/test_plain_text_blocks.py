"""Unit tests: plain text becomes blocks (RAG §5.1, MEMORY D-078).

All texts are invented.
"""

import random
import re

import allure
import pytest

from app.features.knowledge.plain_text_blocks import (
    build_blocks_from_pages,
    build_blocks_from_text,
)
from app.features.knowledge.text_blocks import (
    HeadingBlock,
    ListBlock,
    ListItem,
    ParagraphBlock,
    build_whole_text,
)
from app.features.knowledge.text_cleaning import clean_text

pytestmark = [allure.feature("knowledge")]

BLOCK_STORY = "RAG §5.1"


def _read(text: str) -> str:
    return build_whole_text(build_blocks_from_text(text))


def test_empty_line_ends_a_paragraph() -> None:
    allure.dynamic.story(BLOCK_STORY)

    blocks = build_blocks_from_text("Die Frist ist\nein Monat.\n\nDanach\nnicht.")

    assert blocks == [
        ParagraphBlock(text="Die Frist ist ein Monat."),
        ParagraphBlock(text="Danach nicht."),
    ]
    assert build_blocks_from_text("") == []


# Headings.


@pytest.mark.parametrize(
    ("heading", "level"),
    [
        ("2.1 Fristen", 3),
        ("2.1. Fristen", 3),
        ("2.1.3 Fristen im Überblick", 4),
        ("2.1.3.4 Fristen", 4),
        ("§ 27 Wohnhilfe, Sicherung der Rechte", 3),
        ("Art. 6 Rechtmäßigkeit", 3),
        ("Fristen und Termine", 2),
        ("2. Fristen", 2),
        ("Welche Frist gilt?", 2),
    ],
)
def test_heading_is_found_by_its_form(heading: str, level: int) -> None:
    allure.dynamic.story(BLOCK_STORY)

    blocks = build_blocks_from_text(f"Vorher.\n\n{heading}\n\nEin Monat.")

    assert blocks == [
        ParagraphBlock(text="Vorher."),
        HeadingBlock(text=heading, level=level),
        ParagraphBlock(text="Ein Monat."),
    ]


@pytest.mark.parametrize(
    ("text", "whole_text"),
    [
        (
            "Vorher.\n2.1 Fristen\nEin Monat.",
            "Vorher.\n\n### 2.1 Fristen\n\nEin Monat.",
        ),
        ("§ 5 Fristen\n(1) Ein Monat.", "### § 5 Fristen\n\n(1) Ein Monat."),
    ],
)
def test_heading_without_empty_lines_is_found(text: str, whole_text: str) -> None:
    allure.dynamic.story(BLOCK_STORY)

    assert _read(text) == whole_text


@pytest.mark.parametrize(
    "line",
    [
        "Das ist ein Satz.",
        "Sie brauchen Folgendes:",
        "Ausweis, Foto,",
        "kleiner Anfang",
        "Stand: Januar 2026",
        "Ein Satz mit sehr vielen Wörtern der hier ohne Punkt am Ende steht",
        "A" * 101,
        # Numbers and laws that are no title.
        "10.30 Uhr",
        "24.12 Dezember",
        "2.1 fristen",
        "§ 10 Abs. 1",
        "§ 27 WoGG",
        "§ 7 SGB II",
        "5 Euro",
    ],
)
def test_line_is_a_paragraph_when_it_is_not_sure(line: str) -> None:
    allure.dynamic.story(BLOCK_STORY)

    blocks = build_blocks_from_text(f"Vorher.\n\n{line}\n\nDanach.")

    assert blocks[1] == ParagraphBlock(text=line)


@pytest.mark.parametrize(
    "text",
    [
        # The line goes on, so it is the start of a sentence.
        "2.1 Fristen\nwerden verlängert.",
        "§ 5 Fristen\nsind kurz.",
        "§ 5 Fristen\nDas steht hier.",
        "Die Nummer\n2.1 Fristen\ngilt.",
        # The last line has no text below it.
        "Fristen",
    ],
)
def test_line_of_a_sentence_is_no_heading(text: str) -> None:
    allure.dynamic.story(BLOCK_STORY)

    assert build_blocks_from_text(text) == [
        ParagraphBlock(text=text.replace("\n", " "))
    ]


# Lists and legal paragraphs.


@pytest.mark.parametrize(
    ("text", "whole_text"),
    [
        ("Sie brauchen\n- Pass\n- Foto", "Sie brauchen\n\n- Pass\n- Foto"),
        ("• Pass\n• Foto,\nneu", "- Pass\n- Foto, neu"),
        # The sign stands alone in its line, and an item without text.
        ("•\nPass\n•", "- Pass"),
        ("1. Pass\n2. Foto", "1. Pass\n2. Foto"),
        ("1) Pass\n2) Foto", "1) Pass\n2) Foto"),
        ("a) Pass\nb) Foto", "a) Pass\nb) Foto"),
        # Empty lines between the items.
        ("1. Pass\n\n2. Foto\n\nDanach.", "1. Pass\n2. Foto\n\nDanach."),
        ("- Pass\n\n- Foto", "- Pass\n- Foto"),
        # A new list with new numbers.
        ("1. Pass\n2. Foto\n\n1. Antrag", "1. Pass\n2. Foto\n\n1. Antrag"),
        # Lists in items.
        (
            "1. Pass\na) neu\nb) alt\n2. Foto\n- klein",
            "1. Pass\n  a) neu\n  b) alt\n2. Foto\n  - klein",
        ),
        ("Eins.\n3. Foto", "Eins.\n\n3. Foto"),
    ],
)
def test_line_with_a_list_sign_belongs_to_a_list(text: str, whole_text: str) -> None:
    allure.dynamic.story(BLOCK_STORY)

    assert _read(text) == whole_text


@pytest.mark.parametrize(
    "text",
    [
        "Bis zum\n18. Geburtstag gilt das.",
        "Das gilt.\n1. Januar ist der Beginn.",
    ],
)
def test_line_with_an_ordinal_number_is_no_list(text: str) -> None:
    allure.dynamic.story(BLOCK_STORY)

    assert build_blocks_from_text(text) == [
        ParagraphBlock(text=text.replace("\n", " "))
    ]


def test_legal_paragraph_starts_a_new_paragraph() -> None:
    allure.dynamic.story(BLOCK_STORY)

    text = (
        "(1) Es gilt\n§ 5 und Satz\n(2) nicht.\n(2) Danach gilt\nmehr.\nAbs. 3 bleibt."
    )

    assert _read(text) == (
        "(1) Es gilt § 5 und Satz (2) nicht.\n\n(2) Danach gilt mehr.\n\nAbs. 3 bleibt."
    )


# Pages.


@pytest.mark.parametrize("pages", [[], [""], ["", "", ""]])
def test_pages_without_text_give_no_blocks(pages: list[str]) -> None:
    allure.dynamic.story("RAG §4")

    assert build_blocks_from_pages(pages) == []


def test_blocks_from_pages_know_their_page() -> None:
    allure.dynamic.story(BLOCK_STORY)

    blocks = build_blocks_from_pages(
        [
            "2.1 Fristen\nDie Frist ist",
            "",
            "ein Monat, und\nsie beginnt",
            "sofort.\n- Pass",
            "- Foto",
            "Neuer Satz.",
        ]
    )

    assert blocks == [
        HeadingBlock(text="2.1 Fristen", level=3, page_number=1),
        ParagraphBlock(
            text="Die Frist ist ein Monat, und sie beginnt sofort.",
            page_number=1,
            # "ein" starts at 14 on page 3, "sofort" at 41 on page 4.
            later_pages=((14, 3), (41, 4)),
        ),
        ListBlock(
            items=(
                ListItem(text="Pass", page_number=4),
                # The text of page 6 has no sign that something new starts.
                ListItem(text="Foto Neuer Satz.", page_number=5),
            ),
            page_number=4,
        ),
    ]


def test_new_page_after_a_whole_sentence_starts_a_new_paragraph() -> None:
    allure.dynamic.story(BLOCK_STORY)

    blocks = build_blocks_from_pages(["Eins.", "Fristen\n\nZwei."])

    assert blocks == [
        ParagraphBlock(text="Eins.", page_number=1),
        HeadingBlock(text="Fristen", level=2, page_number=2),
        ParagraphBlock(text="Zwei.", page_number=2),
    ]


# No text is lost.

_LINE_STARTS = [
    *[""] * 6,
    *["- ", "• ", "* ", "1. ", "2. ", "12) ", "a) ", "(2) "],
    *["§ 27 ", "§ 10 Abs. 1 ", "Art. 6 ", "2.1 ", "2.1.3 ", "3. ", "Frist: "],
]
_WORDS = ["Antrag", "Frist", "gilt", "und", "Januar", "565", "Euro", "E-Mail", "18."]


def _create_random_page(generator: random.Random) -> str:
    lines = []
    for _ in range(generator.randint(0, 15)):
        words = " ".join(generator.choices(_WORDS, k=generator.randint(0, 9)))
        line_end = generator.choice(["", "", "", ".", ":", ",", "-"])
        lines.append(f"{generator.choice(_LINE_STARTS)}{words}{line_end}")
        lines.extend([""] * generator.randint(0, 1))
    return clean_text("\n".join(lines))


def _read_signs_with_a_meaning(text: str) -> str:
    # Without spaces, the signs of a list and the "#" of a heading.
    return re.sub(r"[^\w§().,:]", "", text)


def test_builders_lose_no_text() -> None:
    allure.dynamic.story(BLOCK_STORY)

    # A fixed seed: the same documents in every run.
    generator = random.Random(179)  # noqa: S311
    for _ in range(1000):
        text = _create_random_page(generator)
        pages = [_create_random_page(generator) for _ in range(generator.randint(0, 4))]

        assert _read_signs_with_a_meaning(_read(text)) == (
            _read_signs_with_a_meaning(text)
        )
        assert _read_signs_with_a_meaning(
            build_whole_text(build_blocks_from_pages(pages))
        ) == _read_signs_with_a_meaning("".join(pages))
