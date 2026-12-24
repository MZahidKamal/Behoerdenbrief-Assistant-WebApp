"""Unit tests: blocks become one text in a fixed form (RAG §4 step 4)."""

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
    build_block_lines,
    build_whole_text,
)

pytestmark = [allure.feature("knowledge")]

TEXT_STORY = "RAG §4"


def _create_table(*rows: str, header_rows: int = 1) -> TableBlock:
    """Create a table. "Alter|Grenze" is one row with two cells."""
    return TableBlock(
        rows=tuple(
            tuple(
                TableCell(text=text, is_header=position < header_rows)
                for text in row.split("|")
            )
            for position, row in enumerate(rows)
        )
    )


def test_whole_text_has_a_fixed_form() -> None:
    allure.dynamic.story(TEXT_STORY)

    blocks: list[TextBlock] = [
        HeadingBlock(text="Hilfe", level=1),
        ParagraphBlock(text="Sie brauchen:"),
        ListBlock(items=(ListItem(text="Ausweis"), ListItem(text="a) Pass", depth=1))),
        HeadingBlock(text="Grenzen", level=4),
        _create_table("Alter|Grenze", "bis 18|immer"),
    ]

    assert build_whole_text(blocks) == (
        "# Hilfe\n\nSie brauchen:\n\n- Ausweis\n  a) Pass\n\n"
        "#### Grenzen\n\nAlter: bis 18; Grenze: immer"
    )
    assert build_whole_text([]) == ""


def test_whole_text_changes_with_a_heading_and_its_level() -> None:
    allure.dynamic.story(TEXT_STORY)

    paragraph = ParagraphBlock(text="Text.")
    texts = {
        build_whole_text([HeadingBlock(text="Hilfe", level=2), paragraph]),
        build_whole_text([HeadingBlock(text="Hilfen", level=2), paragraph]),
        build_whole_text([HeadingBlock(text="Hilfe", level=3), paragraph]),
        build_whole_text([ParagraphBlock(text="Hilfe"), paragraph]),
    }

    assert len(texts) == 4


def test_whole_text_does_not_change_with_the_page() -> None:
    allure.dynamic.story(TEXT_STORY)

    first = [ParagraphBlock(text="Text.", page_number=1)]
    second = [ParagraphBlock(text="Text.", page_number=2)]

    assert build_whole_text(first) == build_whole_text(second)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Ausweis", "- Ausweis"),
        ("1. Ausweis", "1. Ausweis"),
        ("2.1 Ausweis", "- 2.1 Ausweis"),
        ("a) Ausweis", "a) Ausweis"),
        ("(2) Ausweis", "(2) Ausweis"),
        ("§ 10 gilt", "§ 10 gilt"),
        ("Abs. 1 gilt", "Abs. 1 gilt"),
        ("18 Jahre", "- 18 Jahre"),
    ],
)
def test_item_line_gets_a_sign_only_when_it_has_none(text: str, line: str) -> None:
    allure.dynamic.story(TEXT_STORY)

    assert build_block_lines(ListBlock(items=(ListItem(text=text),))) == [line]


def test_item_line_of_a_very_deep_list_stays_short() -> None:
    allure.dynamic.story("SECURITY §10")

    block = ListBlock(items=(ListItem(text="Tief", depth=200),))

    assert build_block_lines(block) == [" " * 10 + "- Tief"]


@pytest.mark.parametrize(
    ("table", "lines"),
    [
        # Without head cells.
        (_create_table("1|2", "3|", header_rows=0), ["1; 2", "3"]),
        # Only head cells: their text is not lost.
        (_create_table("Alter|Grenze"), ["Alter; Grenze"]),
        # Two head rows, one name over two columns.
        (
            _create_table("Alter|Alter|Ort", "von|bis|Ort", "1|5|Amt", header_rows=2),
            ["Alter von: 1; Alter bis: 5; Ort: Amt"],
        ),
        # A name without a value, an empty row, and more cells than names.
        (
            _create_table("Alter|Ort", "5|", "|", "6||x"),
            ["Ort", "Alter: 5", "Alter: 6; x"],
        ),
        # A value that repeats its name.
        (_create_table("Alter", "Alter"), ["Alter"]),
        # A row name in a head cell of its own row.
        (
            TableBlock(
                rows=(
                    (TableCell(text="Mo", is_header=True), TableCell(text="8 Uhr")),
                    (TableCell(text="Di", is_header=True), TableCell(text="9 Uhr")),
                )
            ),
            ["Mo; 8 Uhr", "Di; 9 Uhr"],
        ),
    ],
    ids=["no-head", "only-head", "two-head-rows", "gaps", "same", "row-names"],
)
def test_table_rows_repeat_the_names_of_their_columns(
    table: TableBlock, lines: list[str]
) -> None:
    allure.dynamic.story(TEXT_STORY)

    assert build_block_lines(table) == lines


def test_table_writes_a_very_long_name_only_once() -> None:
    allure.dynamic.story("SECURITY §10")

    long_name = "n" * 101
    table = _create_table(f"{long_name}|{'k' * 100}", "1|2", "3|4")

    assert build_block_lines(table) == [
        long_name,
        f"1; {'k' * 100}: 2",
        f"3; {'k' * 100}: 4",
    ]


def test_table_with_very_many_rows_writes_its_names_only_once() -> None:
    allure.dynamic.story("SECURITY §10")

    # 100 characters in 10,001 rows would be more than a million.
    table = _create_table("n" * 100, *["1"] * 10_001)

    lines = build_block_lines(table)

    assert lines[0] == "n" * 100
    assert lines[1:] == ["1"] * 10_001
