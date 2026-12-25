"""Unit tests: the text of a source is cleaned (RAG §4 step 3, MEMORY D-078).

All texts are invented.
"""

import itertools
import random
import re
from collections.abc import Iterator

import allure
import pytest

from app.features.knowledge.text_blocks import (
    HeadingBlock,
    ListBlock,
    ListItem,
    ParagraphBlock,
    TableBlock,
    TableCell,
    TextBlock,
    build_whole_text,
)
from app.features.knowledge.text_cleaning import clean_blocks, clean_pages, clean_text

pytestmark = [allure.feature("knowledge")]

CLEANING_STORY = "RAG §4"


# Characters and spaces.


@pytest.mark.parametrize(
    ("text", "cleaned_text"),
    [
        # A letter and its accent become one character.
        ("Bu\u0308rger", "Bürger"),
        ("Bu\u200b\u0308rger", "Bürger"),
        # NFKC would change these.
        ("20 m² und ½ Tag", "20 m² und ½ Tag"),
        ("\ufb01nden, Sto\ufb00, \ufb02ott", "finden, Stoff, flott"),
        ("A\ufb03x, Ba\ufb04e, \ufb05ern, \ufb06ern", "Affix, Baffle, stern, stern"),
        # Signs that nobody sees.
        ("Kranken\u00adkasse", "Krankenkasse"),
        ("Kranken\u200b\u200c\u200d\u2060\ufeffkasse", "Krankenkasse"),
        ("Kranken\x00\x07\x7f\u0090kasse", "Krankenkasse"),
        ("Kranken\ue000kasse", "Krankenkasse"),
        # Spaces.
        ("5\u00a0Euro\u2009und\u202f2\u3000Euro\tmehr", "5 Euro und 2 Euro mehr"),
        ("  viel   Platz  ", "viel Platz"),
        # The two hyphens of Unicode, and the list signs of Word.
        ("E\u2011Mail und E\u2010Mail", "E-Mail und E-Mail"),
        ("\uf0b7 Ausweis", "• Ausweis"),
        ("„Wort“ – 5 €", "„Wort“ – 5 €"),
        ("", ""),
        (" \n\u200b\n ", ""),
    ],
)
def test_clean_text_cleans_the_characters(text: str, cleaned_text: str) -> None:
    allure.dynamic.story(CLEANING_STORY)

    assert clean_text(text) == cleaned_text


def test_clean_text_removes_half_of_a_surrogate_pair() -> None:
    allure.dynamic.story(CLEANING_STORY)

    # Not a parameter: the Allure report cannot store it (RULES §10.3).
    assert clean_text("Kranken\ud800kasse") == "Krankenkasse"


@pytest.mark.parametrize(
    "line_break", ["\n", "\r\n", "\r", "\v", "\f", "\x85", "\u2028", "\u2029"]
)
def test_clean_text_knows_every_line_break(line_break: str) -> None:
    allure.dynamic.story(CLEANING_STORY)

    assert clean_text(f"Eins{line_break}Zwei") == "Eins\nZwei"


def test_clean_text_keeps_one_empty_line() -> None:
    allure.dynamic.story(CLEANING_STORY)

    assert clean_text("\n\nEins\n \n\n\nZwei\n\n") == "Eins\n\nZwei"


def test_clean_text_keeps_signs_at_the_start_of_a_line() -> None:
    allure.dynamic.story(CLEANING_STORY)

    text = "§ 10 Abs. 1\n(1) Eins\n1. Zwei\na) Drei\n- Vier\n• Fünf"

    assert clean_text(text) == text


# Words that were split at the end of a line.


@pytest.mark.parametrize(
    ("text", "cleaned_text"),
    [
        ("Versicherungs-\npflicht gilt", "Versicherungspflicht gilt"),
        ("Versicherungs- \r\n  pflicht", "Versicherungspflicht"),
        ("Versicherungs\u00ad\npflicht", "Versicherungspflicht"),
        ("Ver-\nsiche-\nrung", "Versicherung"),
        # The hyphen belongs to the word.
        ("E-Mail-\nAdresse", "E-Mail-Adresse"),
        ("Corona-\n19", "Corona-19"),
        ("EU-\nweit", "EU-weit"),
        ("18-\njährig", "18-jährig"),
        # The hyphen stands for a missing part.
        ("Kranken-\nund Pflegeversicherung", "Kranken- und Pflegeversicherung"),
        ("Kranken-\noder Pflegegeld", "Kranken- oder Pflegegeld"),
        ("Kranken-\nbzw. Pflegegeld", "Kranken- bzw. Pflegegeld"),
        ("Kranken-\nsowie Pflegegeld", "Kranken- sowie Pflegegeld"),
        ("Kranken- und Pflegegeld", "Kranken- und Pflegegeld"),
        # A word that only starts like "und".
        ("Ab-\nunde", "Abunde"),
        # No split word.
        ("Kranken-\n\nkasse", "Kranken-\n\nkasse"),
        ("Eins –\nzwei", "Eins –\nzwei"),
        ("-\nzwei", "-\nzwei"),
        ("Kranken-\n(neu)", "Kranken-\n(neu)"),
        ("Kranken-\n1. Kasse", "Kranken-\n1. Kasse"),
        ("Kranken-", "Kranken-"),
    ],
)
def test_clean_text_joins_a_split_word(text: str, cleaned_text: str) -> None:
    allure.dynamic.story(CLEANING_STORY)

    assert clean_text(text) == cleaned_text


@pytest.mark.parametrize(
    "text",
    [
        "Ver-\nsiche-\nrung  a\u0308\n\n\n\u00ad-\n- Punkt",
        "Kranken-\nund\u200b E-Mail-\nAdresse",
    ],
)
def test_clean_text_changes_nothing_the_second_time(text: str) -> None:
    allure.dynamic.story(CLEANING_STORY)

    cleaned_text = clean_text(text)

    assert clean_text(cleaned_text) == cleaned_text


# Blocks of a web page.


def test_clean_blocks_cleans_every_kind_of_block() -> None:
    allure.dynamic.story(CLEANING_STORY)

    blocks = clean_blocks(
        [
            HeadingBlock(text=" Hil\u00adfe\nneu ", level=2, page_number=3),
            ParagraphBlock(text="Mo:\u00a08 Uhr\nDi: 9 Uhr"),
            ListBlock(items=(ListItem(text="Aus\u00adweis\njetzt", depth=1),)),
            TableBlock(
                rows=(
                    (TableCell(text="Al\u00adter", is_header=True), TableCell(text="")),
                    (TableCell(text=""), TableCell(text="5\nEuro")),
                )
            ),
        ]
    )

    assert blocks == [
        HeadingBlock(text="Hilfe neu", level=2, page_number=3),
        ParagraphBlock(text="Mo: 8 Uhr\nDi: 9 Uhr"),
        ListBlock(items=(ListItem(text="Ausweis jetzt", depth=1),)),
        TableBlock(
            rows=(
                (TableCell(text="Alter", is_header=True), TableCell(text="")),
                (TableCell(text=""), TableCell(text="5 Euro")),
            )
        ),
    ]


def test_clean_blocks_leaves_out_what_is_empty() -> None:
    allure.dynamic.story(CLEANING_STORY)

    empty = "\u200b "
    blocks = clean_blocks(
        [
            HeadingBlock(text=empty, level=2),
            ParagraphBlock(text=empty),
            ListBlock(items=(ListItem(text=empty),)),
            ListBlock(items=(ListItem(text=empty), ListItem(text="Pass"))),
            TableBlock(rows=((TableCell(text=empty),),)),
            TableBlock(rows=((TableCell(text=empty),), (TableCell(text="1"),))),
        ]
    )

    assert blocks == [
        ListBlock(items=(ListItem(text="Pass"),)),
        TableBlock(rows=((TableCell(text="1"),),)),
    ]
    assert clean_blocks([]) == []


_NOISE_IN_A_WORD = ["\u00ad", "\u200b", "\u00ad\n", "-\n", "- \r\n  "]
_BETWEEN_WORDS = [" ", "  ", "\u00a0", "\n", " \n\n\n", ". ", ": ", "\n(2) ", "\n§ 10 "]


def _create_noisy_text(generator: random.Random, numbers: Iterator[int]) -> str:
    text = ""
    for _ in range(generator.randint(0, 12)):
        noise = generator.choice([*[""] * 5, *_NOISE_IN_A_WORD])
        text += f"wo{noise}rt{next(numbers)}{generator.choice(_BETWEEN_WORDS)}"
    return text


def _create_noisy_blocks(generator: random.Random) -> list[TextBlock]:
    numbers = itertools.count()

    def create_text() -> str:
        return _create_noisy_text(generator, numbers)

    blocks: list[TextBlock] = []
    for _ in range(generator.randint(0, 12)):
        match generator.randint(0, 3):
            case 0:
                blocks.append(HeadingBlock(text=create_text(), level=2))
            case 1:
                blocks.append(ParagraphBlock(text=create_text()))
            case 2:
                items = tuple(
                    ListItem(text=create_text()) for _ in range(generator.randint(1, 5))
                )
                blocks.append(ListBlock(items=items))
            case _:
                rows = tuple(
                    tuple(
                        TableCell(text=create_text(), is_header=row == 0)
                        for _ in range(3)
                    )
                    for row in range(generator.randint(1, 4))
                )
                blocks.append(TableBlock(rows=rows))
    return blocks


def _read_block_texts(blocks: list[TextBlock]) -> str:
    # Without spaces, hyphens and invisible signs.
    texts: list[str] = []
    for block in blocks:
        match block:
            case ListBlock():
                texts += [item.text for item in block.items]
            case TableBlock():
                texts += [cell.text for row in block.rows for cell in row]
            case _:
                texts.append(block.text)
    return re.sub(r"[^\w§().,:]", "", "".join(texts))


def test_clean_blocks_loses_no_text() -> None:
    allure.dynamic.story(CLEANING_STORY)

    # A fixed seed: the same documents in every run.
    generator = random.Random(177)  # noqa: S311
    for _ in range(500):
        blocks = _create_noisy_blocks(generator)

        cleaned_blocks = clean_blocks(blocks)

        text = _read_block_texts(blocks)
        assert _read_block_texts(cleaned_blocks) == text
        # Every word is whole again, and the whole text has it too.
        numbered_word = re.compile(r"wort\d+")
        assert set(numbered_word.findall(build_whole_text(cleaned_blocks))) == set(
            numbered_word.findall(text)
        )


# Pages of a PDF.


def test_clean_pages_removes_what_repeats_on_most_pages() -> None:
    allure.dynamic.story(CLEANING_STORY)

    pages = clean_pages(
        [
            "Merkblatt Hilfe\nStand 2026\n\nEins.\n\nAmt für Hilfe – Seite 1 von 4",
            "Merkblatt Hilfe\nStand 2026\nZwei.\nAmt für Hilfe – Seite 2 von 4",
            "Merkblatt Hilfe\nStand 2026\nDrei.\nAmt für Hilfe – Seite 3 von 4",
            "Anlage\nVier.",
        ]
    )

    assert pages == ["Eins.", "Zwei.", "Drei.", "Anlage\nVier."]


def test_clean_pages_removes_at_most_three_lines_at_each_edge() -> None:
    allure.dynamic.story(CLEANING_STORY)

    pages = clean_pages(
        [
            f"Amt\nOrt\nTelefon\n\n{text}\n\nBank\nPost\nInternet"
            for text in ("Eins.", "Zwei.\nZwei.", "Drei.")
        ]
    )

    assert pages == ["Eins.", "Zwei.\nZwei.", "Drei."]


def test_clean_pages_keeps_what_repeats_on_only_half_of_the_pages() -> None:
    allure.dynamic.story(CLEANING_STORY)

    pages = ["Teil A\nEins.", "Teil A\nZwei.", "Teil B\nDrei.", "Teil C\nVier."]

    assert clean_pages(pages) == pages


def test_clean_pages_removes_nothing_repeated_from_two_pages() -> None:
    allure.dynamic.story(CLEANING_STORY)

    pages = ["Merkblatt\nEins.\n1", "Merkblatt\nZwei.\n2"]

    assert clean_pages(pages) == pages


def test_clean_pages_keeps_a_repeated_line_with_a_legal_sign() -> None:
    allure.dynamic.story(CLEANING_STORY)

    pages = [f"§ {number} Hilfe\nNach Abs. 1 gilt das." for number in range(1, 5)]

    assert clean_pages(pages) == pages


def test_clean_pages_keeps_a_repeated_line_in_the_middle_of_a_page() -> None:
    allure.dynamic.story(CLEANING_STORY)

    # The fourth line from the top and from the bottom is no header.
    lines = [f"Zeile {letter} hier" for letter in "abc"]
    pages = [
        "\n".join([f"{word} {line}" for line in lines])
        + "\nHinweis\n"
        + "\n".join([f"{line} {word}" for line in lines])
        for word in ("Eins", "Zwei", "Drei")
    ]

    assert clean_pages(pages) == pages


@pytest.mark.parametrize(
    "page_number",
    ["{}", "- {} -", "– {} –", "{}/3", "{} von 3", "Seite {}", "S. {}", "Seite {}/3"],
)
def test_clean_pages_removes_page_numbers(page_number: str) -> None:
    allure.dynamic.story(CLEANING_STORY)

    # The document starts with page 5, as a part of a brochure does.
    pages = [
        f"{text}\n{page_number.format(number)}"
        for number, text in enumerate(["Eins.", "Zwei.", "Drei."], start=5)
    ]

    assert clean_pages(pages) == ["Eins.", "Zwei.", "Drei."]


def test_clean_pages_removes_a_named_page_number_from_one_page() -> None:
    allure.dynamic.story(CLEANING_STORY)

    assert clean_pages(["Eins.\nSeite 1 von 1"]) == ["Eins."]


def test_clean_pages_keeps_an_amount_at_the_end_of_a_page() -> None:
    allure.dynamic.story(CLEANING_STORY)

    # The numbers do not grow with the pages. "12/2026" is a date.
    pages = ["Betrag\n500", "Betrag B\n730", "Stand\n12/2026", "Betrag C\n500"]

    assert clean_pages(pages) == pages


def test_clean_pages_gives_one_text_for_each_page() -> None:
    allure.dynamic.story(CLEANING_STORY)

    pages = clean_pages(["Kopf\nEins.", "Kopf\n", "", "Kopf\nVier.\n\n"])

    assert pages == ["Eins.", "", "", "Vier."]
    assert clean_pages([]) == []


@pytest.mark.parametrize(
    ("pages", "cleaned_pages"),
    [
        (
            ["Die Versicherungs-", "pflicht gilt."],
            ["Die Versicherungspflicht", "gilt."],
        ),
        # A page with only a picture stands between, or the word is alone.
        (["Versiche-", "", "rung"], ["Versicherung", "", ""]),
        (["Versiche-", "rung\n\nNeu."], ["Versicherung", "Neu."]),
        (["E-Mail-", "Adresse hier"], ["E-Mail-Adresse", "hier"]),
        # "Kranken-" stays, and "und" stays on its page.
        (["Kranken-", "und Pflegegeld"], ["Kranken-", "und Pflegegeld"]),
        (["Eins.", "Zwei."], ["Eins.", "Zwei."]),
        (["Ver-", "siche-", "rung ja"], ["Versicherung", "", "ja"]),
    ],
)
def test_clean_pages_joins_a_word_between_two_pages(
    pages: list[str], cleaned_pages: list[str]
) -> None:
    allure.dynamic.story(CLEANING_STORY)

    assert clean_pages(pages) == cleaned_pages
