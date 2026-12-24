"""The common form of a text between extraction, cleaning and chunking (RAG §4).

A document is a sequence of blocks in reading order: headings, paragraphs,
lists and tables. A web page gives its blocks directly; a plain text and the
pages of a PDF are turned into blocks first.

`repr` hides the texts, because a printed object can end up in a log line.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

# h5 and h6 count as 4, because sections start at h1 to h4 (RAG §5.1).
MAX_HEADING_LEVEL: Final = 4

# The sign at the start of a legal paragraph, a numbered item or a list item:
# "§ 10", "Abs. 1", "(1)", "1.", "2.1", "a)", "-", "•".
LINE_MARKER: Final = re.compile(
    r"(?:§{1,2}|Art\.|Abs\.)\s?\d"
    r"|\(\d{1,3}[a-z]?\)(?=\s|$)"
    r"|\d{1,3}(?:\.\d{1,3})*[.)](?=\s|$)"
    r"|[a-zA-Z]{1,2}\)(?=\s|$)"
    r"|[-–—•▪●◦‣·*](?=\s|$)"
)

# A page from outside can have a very long column name and very many rows. The
# names are then written only once, or a small page would become a huge text.
_MAX_REPEATED_NAME_CHARACTERS: Final = 100
_MAX_REPEATED_CHARACTERS_OF_TABLE: Final = 1_000_000


@dataclass(frozen=True, kw_only=True)
class HeadingBlock:
    """A heading. The blocks after it belong to it until the next heading.

    Attributes:
        text: The heading in one line.
        level: From 1 to `MAX_HEADING_LEVEL`.
        page_number: The page of a PDF, from 1.
    """

    text: str = field(repr=False)
    level: int
    page_number: int | None = None


@dataclass(frozen=True, kw_only=True)
class ParagraphBlock:
    """A paragraph.

    Attributes:
        text: The text. A line break stands only where a new line has a
            meaning, for example before "(2)".
        page_number: The page of a PDF where the paragraph starts, from 1.
        later_pages: The pages that begin inside the paragraph: the position
            in `text` and the number of the page.
    """

    text: str = field(repr=False)
    page_number: int | None = None
    later_pages: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, kw_only=True)
class ListItem:
    """One item of a list.

    Attributes:
        text: The text. A number or letter such as "1." or "a)" is a part of
            it, because other rules refer to it.
        depth: 0 for the outer list, 1 for a list inside an item, and so on.
        page_number: The page of a PDF where the item starts, from 1.
    """

    text: str = field(repr=False)
    depth: int = 0
    page_number: int | None = None


@dataclass(frozen=True, kw_only=True)
class ListBlock:
    """A whole list with its inner lists.

    Attributes:
        items: The items in reading order.
        page_number: The page of a PDF where the list starts, from 1.
    """

    items: tuple[ListItem, ...]
    page_number: int | None = None


@dataclass(frozen=True, kw_only=True)
class TableCell:
    """One cell of a table.

    Attributes:
        text: The text, empty for an empty cell.
        is_header: Whether the cell names a column or a row.
    """

    text: str = field(repr=False)
    is_header: bool = False


@dataclass(frozen=True, kw_only=True)
class TableBlock:
    """A table.

    Attributes:
        rows: The rows with their cells. A cell stands at the position of its
            column.
        page_number: The page of a PDF where the table starts, from 1.
    """

    rows: tuple[tuple[TableCell, ...], ...]
    page_number: int | None = None


type TextBlock = HeadingBlock | ParagraphBlock | ListBlock | TableBlock


def build_whole_text(blocks: Sequence[TextBlock]) -> str:
    """Write all blocks as one text in a fixed form.

    `content_hash` is built from this text, so the same content always gives
    the same text. A heading and its level are a part of it, page numbers are
    not.

    Args:
        blocks: The cleaned blocks.

    Returns:
        The text, empty when there is no block.
    """
    return "\n\n".join(
        f"{'#' * block.level} {block.text}"
        if isinstance(block, HeadingBlock)
        else "\n".join(build_block_lines(block))
        for block in blocks
    )


def build_block_lines(block: ParagraphBlock | ListBlock | TableBlock) -> list[str]:
    """Write a block as lines: one for a paragraph, an item or a row.

    Args:
        block: Any block that is not a heading.

    Returns:
        The lines in reading order.
    """
    match block:
        case ParagraphBlock():
            return [block.text]
        case ListBlock():
            return [_build_item_line(item) for item in block.items]
        case _:
            return _build_row_lines(block)


def _build_item_line(item: ListItem) -> str:
    sign = "" if LINE_MARKER.match(item.text) else "- "
    # The depth of a hostile page may not become a long row of spaces.
    return f"{'  ' * min(item.depth, 5)}{sign}{item.text}"


def _build_row_lines(table: TableBlock) -> list[str]:
    header_row_count = _count_header_rows(table)
    column_names = _join_header_rows(table.rows[:header_row_count])
    data_rows = table.rows[header_row_count:]

    # A name that is too long for each row stands in its own line above them.
    repeated_names = [
        name if len(name) <= _MAX_REPEATED_NAME_CHARACTERS else ""
        for name in column_names
    ]
    if sum(map(len, repeated_names)) * len(data_rows) > (
        _MAX_REPEATED_CHARACTERS_OF_TABLE
    ):
        repeated_names = []

    used_names: set[str] = set()
    lines = []
    for row in data_rows:
        parts = []
        for position, cell in enumerate(row):
            if not cell.text:
                continue
            name = repeated_names[position] if position < len(repeated_names) else ""
            if name:
                used_names.add(name)
            is_named = bool(name) and name != cell.text
            parts.append(f"{name}: {cell.text}" if is_named else cell.text)
        if parts:
            lines.append("; ".join(parts))

    # No text is lost: a name without any value below it gets a line too.
    unused_names = [name for name in column_names if name and name not in used_names]
    if unused_names:
        lines.insert(0, "; ".join(dict.fromkeys(unused_names)))
    return lines


def _count_header_rows(table: TableBlock) -> int:
    count = 0
    for row in table.rows:
        cells = [cell for cell in row if cell.text]
        if not cells or not all(cell.is_header for cell in cells):
            break
        count += 1
    # A table with only head cells has no values, so its rows are values.
    return count if count < len(table.rows) else 0


def _join_header_rows(rows: Sequence[Sequence[TableCell]]) -> list[str]:
    # With two head rows, "Alter" above "von" gives the name "Alter von".
    names: list[list[str]] = []
    for row in rows:
        for position, cell in enumerate(row):
            if position == len(names):
                names.append([])
            if cell.text and cell.text not in names[position]:
                names[position].append(cell.text)
    return [" ".join(parts) for parts in names]
