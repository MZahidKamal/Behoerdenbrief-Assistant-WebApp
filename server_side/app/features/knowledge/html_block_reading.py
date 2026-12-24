"""Reads the elements of a prepared page as blocks (RAG §4 step 2).

It walks once through the elements, in reading order and without recursion, so
a very deep or very large page is only slow and never a crash. An element that
it does not know gives its text as a paragraph.
"""

import re
from typing import Final

from lxml import etree
from lxml.html import HtmlElement

from app.features.knowledge.html_page_preparation import (
    HEADING_TAGS,
    INLINE_TAGS,
    LIST_TAGS,
    squeeze_spaces,
)
from app.features.knowledge.text_blocks import (
    LINE_MARKER,
    MAX_HEADING_LEVEL,
    HeadingBlock,
    ListBlock,
    ListItem,
    ParagraphBlock,
    TableBlock,
    TableCell,
    TextBlock,
)

_ROW_GROUP_TAGS: Final = ("thead", "tbody", "tfoot")

# A longer "heading" is a paragraph that somebody wrote large, or a heading
# without an end.
_MAX_HEADING_CHARACTERS: Final = 300

# A cell can say that it covers thousands of rows or columns.
_MAX_COVERED_COLUMNS: Final = 50
_MAX_REPEATED_TABLE_SIZE: Final = 100_000

_SENTENCE_END: Final = re.compile(r"[.!?:][\"“”»«)]*$")


def read_blocks(root: HtmlElement) -> list[TextBlock]:
    """Read the elements of a page as blocks in reading order.

    Args:
        root: The prepared main part or page.

    Returns:
        The blocks. An empty list when there is no text.
    """
    return _BlockReader(root).read()


class _LineCollector:
    # Collects the text of one paragraph, item or cell. It knows whether all
    # of the text comes from links and buttons.
    def __init__(self) -> None:
        self._parts: list[str] = []
        self._link_depth = 0
        self.has_own_text = False

    def enter(self, element: HtmlElement) -> None:
        if _is_link_or_button(element):
            self._link_depth += 1
        self.add(element.text)

    def leave(self, element: HtmlElement) -> None:
        if _is_link_or_button(element):
            self._link_depth -= 1
        self.add(element.tail)

    def add(self, text: str | None) -> None:
        if not text:
            return
        if text.strip():
            if self._link_depth == 0:
                self.has_own_text = True
            # Hidden words such as "Tip:" often stand directly before the text.
            if self._parts and self._parts[-1].endswith(":") and text[0].isalpha():
                self._parts.append(" ")
        self._parts.append(re.sub(r"\s+", " ", text))

    def add_space(self) -> None:
        self._parts.append(" ")

    def add_line_break(self) -> None:
        self._parts.append("\n")

    def take(self) -> str:
        text = "".join(self._parts)
        self._parts.clear()
        return text


class _BlockReader:
    def __init__(self, root: HtmlElement) -> None:
        self._root = root
        self._blocks: list[TextBlock] = []
        self._line = _LineCollector()
        self._containers = _find_containers(root)

    def read(self) -> list[TextBlock]:
        walker = etree.iterwalk(self._root, events=("start", "end"))
        for event, element in walker:
            is_block = _is_block(element)
            if event == "start":
                if is_block:
                    self._end_paragraph()
                if self._read_whole_element(element):
                    walker.skip_subtree()
                    continue
                if element.tag == "br":
                    self._line.add_line_break()
                self._line.enter(element)
            else:
                if is_block:
                    self._end_paragraph()
                # The text after the root does not belong to it.
                if element is self._root:
                    continue
                if self._is_read_whole(element):
                    self._line.add(element.tail)
                else:
                    self._line.leave(element)
        self._end_paragraph()
        return self._blocks

    def _is_read_whole(self, element: HtmlElement) -> bool:
        return (
            element.tag in (*HEADING_TAGS, *LIST_TAGS, "table")
            and element not in self._containers
        )

    def _read_whole_element(self, element: HtmlElement) -> bool:
        if not self._is_read_whole(element):
            return False
        if element.tag in HEADING_TAGS:
            self._add_heading(element)
        elif element.tag in LIST_TAGS:
            self._add_list(element)
        else:
            self._add_table(element)
        return True

    def _end_paragraph(self) -> None:
        has_own_text = self._line.has_own_text
        self._line.has_own_text = False
        text = self._line.take()
        # Two line breaks in a row separate two paragraphs.
        for paragraph in re.split(r"\n\s*\n", text):
            lines = [squeeze_spaces(line) for line in paragraph.split("\n")]
            paragraph_text = "\n".join(line for line in lines if line)
            if not paragraph_text:
                continue
            # "Show more" or "Full answer": a link alone in its line.
            is_lone_link = not has_own_text and not _SENTENCE_END.search(paragraph_text)
            if not is_lone_link or self._follows_colon():
                self._blocks.append(ParagraphBlock(text=paragraph_text))

    def _follows_colon(self) -> bool:
        # "You need:" and then a link. The link is a part of the sentence.
        last_block = self._blocks[-1] if self._blocks else None
        return isinstance(last_block, ParagraphBlock) and last_block.text.endswith(":")

    def _add_heading(self, element: HtmlElement) -> None:
        text, _ = _read_line(element)
        if not text:
            return
        if len(text) > _MAX_HEADING_CHARACTERS:
            self._blocks.append(ParagraphBlock(text=text))
            return
        level = min(int(element.tag[1]), MAX_HEADING_LEVEL)
        self._blocks.append(HeadingBlock(text=text, level=level))

    def _add_list(self, element: HtmlElement) -> None:
        items, has_own_text = _read_items(element)
        # A list of links is a menu, or a table of contents with questions. A
        # link that is a full statement is text.
        is_text = has_own_text or any(item.text.endswith((".", "!")) for item in items)
        if items and (is_text or self._follows_colon()):
            self._blocks.append(ListBlock(items=tuple(items)))

    def _add_table(self, element: HtmlElement) -> None:
        for caption in element.iterchildren("caption"):
            text, _ = _read_line(caption)
            if text:
                self._blocks.append(ParagraphBlock(text=text))
        rows = _read_rows(element)
        if rows:
            self._blocks.append(TableBlock(rows=tuple(rows)))


def _is_link_or_button(element: HtmlElement) -> bool:
    if element.tag == "a":
        # A phone number or an email address is information, not a way on.
        return not (element.get("href") or "").startswith(("tel:", "mailto:"))
    return element.tag == "button" or element.get("role") in ("button", "link")


def _is_block(element: HtmlElement) -> bool:
    return element.tag not in INLINE_TAGS


def _find_containers(root: HtmlElement) -> set[HtmlElement]:
    # A list with headings is a row of sections, a table inside a table is
    # layout, and a "heading" with paragraphs has no end. They are read as
    # normal boxes, so nothing in them is lost.
    containers: set[HtmlElement] = set()
    for element in root.iter(*HEADING_TAGS, "table"):
        for ancestor in element.iterancestors(*LIST_TAGS, "table"):
            if ancestor in containers:
                break
            if not (ancestor.tag == "table" and _is_in_head_cell(element)):
                containers.add(ancestor)
    for element in root.iter("p", *LIST_TAGS, "table", *HEADING_TAGS):
        for ancestor in element.iterancestors(*HEADING_TAGS):
            containers.add(ancestor)
    containers.update(
        table for table in root.iter("table") if not _is_plain_table(table)
    )
    return containers


def _is_in_head_cell(element: HtmlElement) -> bool:
    return element.tag != "table" and (
        next(element.iterancestors("th"), None) is not None
    )


def _is_plain_table(table: HtmlElement) -> bool:
    # Broken tables have text outside of their cells.
    return next(table.iter("td", "th"), None) is not None and all(
        child.tag in ("tr", "caption", "colgroup", "col", *_ROW_GROUP_TAGS)
        and not squeeze_spaces(child.tail)
        for child in table
    )


def _read_line(element: HtmlElement) -> tuple[str, bool]:
    # The text of a heading or a cell in one line.
    line = _LineCollector()
    line.add(element.text)
    for event, inner in etree.iterwalk(element, events=("start", "end")):
        if inner is element:
            continue
        if inner.tag == "br" or _is_block(inner):
            line.add_space()
        if event == "end":
            line.leave(inner)
        else:
            line.enter(inner)
    return squeeze_spaces(line.take()), line.has_own_text


def _read_items(list_element: HtmlElement) -> tuple[list[ListItem], bool]:
    items: list[ListItem] = []
    line = _LineCollector()
    depth = -1
    # The words before the text of a `<dd>`: "Deadline" or "1.".
    term = ""

    def end_item() -> None:
        nonlocal term
        text = squeeze_spaces(line.take())
        if term:
            sign = "" if LINE_MARKER.fullmatch(term) or term.endswith(":") else ":"
            text = f"{term}{sign} {text}" if text else term
            term = ""
        if text:
            items.append(ListItem(text=text, depth=depth))

    for event, element in etree.iterwalk(list_element, events=("start", "end")):
        if event == "start":
            if element.tag in LIST_TAGS:
                end_item()
                depth += 1
            elif element.tag == "dt" or (element.tag == "li" and not term):
                end_item()
            elif element.tag == "br" or _is_block(element):
                line.add_space()
            line.enter(element)
            continue
        if element.tag == "dt":
            term = squeeze_spaces(line.take())
        elif element.tag in ("dd", "li"):
            end_item()
        elif element.tag in LIST_TAGS:
            end_item()
            depth -= 1
        elif _is_block(element):
            line.add_space()
        if element is not list_element:
            line.leave(element)
    return items, line.has_own_text


def _read_rows(table: HtmlElement) -> list[tuple[TableCell, ...]]:
    row_reader = _RowReader()
    rows = [row_reader.read_row(row) for row in table.iter("tr")]
    return [cells for cells in rows if any(cell.text for cell in cells)]


class _RowReader:
    # Reads the rows of one table and puts every cell at its column.
    def __init__(self) -> None:
        # Column -> the cell of an earlier row that also covers this row, and
        # for how many rows more.
        self._covering_cells: dict[int, tuple[TableCell, int]] = {}
        self._repeated_size = 0

    def read_row(self, row: HtmlElement) -> tuple[TableCell, ...]:
        cells: list[TableCell] = []
        for element in row.iterchildren("td", "th"):
            self._repeat_covering_cells(cells)
            self._add_cell(element, cells)
        self._repeat_covering_cells(cells)
        return tuple(cells)

    def _add_cell(self, element: HtmlElement, cells: list[TableCell]) -> None:
        text, _ = _read_line(element)
        is_header = element.tag == "th"
        cell = TableCell(text=text, is_header=is_header)
        row_count = _parse_span(element.get("rowspan"))
        column_count = min(_parse_span(element.get("colspan")), _MAX_COVERED_COLUMNS)
        self._repeated_size += column_count - 1
        if self._repeated_size > _MAX_REPEATED_TABLE_SIZE:
            row_count = column_count = 1
        for position in range(column_count):
            # The name of two columns counts for both, a value only once.
            is_empty = position > 0 and not is_header
            part = TableCell(text="") if is_empty else cell
            if row_count > 1:
                self._covering_cells[len(cells)] = (part, row_count - 1)
            cells.append(part)

    def _repeat_covering_cells(self, cells: list[TableCell]) -> None:
        while (covering := self._covering_cells.pop(len(cells), None)) is not None:
            cell, row_count = covering
            if row_count > 1:
                self._covering_cells[len(cells)] = (cell, row_count - 1)
            self._repeated_size += len(cell.text) + 1
            if self._repeated_size > _MAX_REPEATED_TABLE_SIZE:
                self._covering_cells.clear()
            cells.append(cell)


def _parse_span(value: str | None) -> int:
    if value is None or re.fullmatch(r"\d{1,5}", value.strip(), re.ASCII) is None:
        return 1
    return max(int(value), 1)
