"""Turns plain text into blocks: a text block of an admin, or pages of a PDF.

Plain text does not say what a heading or a list is, so only its form tells
it (RAG §5.1). In doubt a line belongs to a paragraph: a wrong heading would
put a rule under a wrong title. No line is ever left out.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Final

from app.features.knowledge.german_sentences import MONTH_NAMES
from app.features.knowledge.text_blocks import (
    MAX_HEADING_LEVEL,
    HeadingBlock,
    ListBlock,
    ListItem,
    ParagraphBlock,
    TextBlock,
)

_MAX_HEADING_CHARACTERS: Final = 100
_MAX_LONE_HEADING_WORDS: Final = 10

# "2.1 Fristen", "2.1.3 Antrag"
_NUMBERED_HEADING: Final = re.compile(r"(\d{1,2}(?:\.\d{1,2}){1,3})\.? ([^\W\d_]\S*)")
# "2. Fristen"
_SINGLE_NUMBER: Final = re.compile(r"\d{1,2}\. (?=[^\W\d_])")
# "§ 27 Wohnberechtigungsschein"
_LEGAL_HEADING: Final = re.compile(
    r"(?:§|Art\.|Artikel) ?\d{1,4}[a-z]? ([^\W\d_][\w-]*)"
)
_NO_TITLE_WORDS: Final = frozenset(
    {"Abs", "Absatz", "Satz", "Nr", "Nummer", "Buchst", "Buchstabe", "Halbsatz"}
)

# "(2) ...", "§ 10 ...", "Abs. 1 ..."
_LEGAL_PARAGRAPH: Final = re.compile(r"\(\d{1,3}[a-z]?\)(?: |$)|(?:§|Abs\.|Art\.) ?\d")
_BULLET: Final = re.compile(r"[-–—•▪●◦‣·*](?: |$)")
_NUMBERED_ITEM: Final = re.compile(r"(\d{1,3})([.)])(?: |$)")
_LETTERED_ITEM: Final = re.compile(r"[a-zA-Z]{1,2}\)(?: |$)")
_LINE_END: Final = re.compile(r"[.!?:;][\"“”»«’)\]]{0,3}$")


@dataclass(frozen=True, kw_only=True)
class _Line:
    text: str = field(repr=False)
    page_number: int | None
    # Whether an empty line stands before it.
    has_gap_before: bool


@dataclass(frozen=True, kw_only=True)
class _ListSign:
    # Items with the same style stand at the same depth.
    style: str
    number: int | None
    # The text of the item. A number or letter is a part of it.
    text: str = field(repr=False)


def build_blocks_from_text(text: str) -> list[TextBlock]:
    """Turn a cleaned text into blocks.

    Args:
        text: The text with its lines, from `clean_text`.

    Returns:
        The blocks in reading order, without page numbers.
    """
    return _BlockBuilder(list(_iterate_lines([text], has_pages=False))).build()


def build_blocks_from_pages(pages: Sequence[str]) -> list[TextBlock]:
    """Turn the cleaned pages of a PDF into blocks.

    A paragraph or a list can go on on the next page.

    Args:
        pages: The text of each page in its order, from `clean_pages`.

    Returns:
        The blocks in reading order, with page numbers from 1.
    """
    return _BlockBuilder(list(_iterate_lines(pages, has_pages=True))).build()


def _iterate_lines(pages: Sequence[str], *, has_pages: bool) -> Iterator[_Line]:
    has_gap = True
    last_text = ""
    for page_number, page in enumerate(pages, start=1):
        # A sentence can go on on the next page, a whole one is at its end.
        has_gap = has_gap or _LINE_END.search(last_text) is not None
        for text in page.split("\n") if page else ():
            if text:
                yield _Line(
                    text=text,
                    page_number=page_number if has_pages else None,
                    has_gap_before=has_gap,
                )
                last_text = text
            has_gap = not text


class _BlockBuilder:
    def __init__(self, lines: Sequence[_Line]) -> None:
        self._lines = lines
        self._blocks: list[TextBlock] = []
        # The lines of the paragraph that is open.
        self._paragraph: list[_Line] = []
        # The items of the list that is open: depth and lines.
        self._items: list[tuple[int, list[_Line]]] = []
        # The styles of the open list from the outside to the inside, each with
        # its last number.
        self._styles: list[tuple[str, int | None]] = []

    def build(self) -> list[TextBlock]:
        for position, line in enumerate(self._lines):
            previous = self._lines[position - 1] if position > 0 else None
            following = (
                self._lines[position + 1] if position + 1 < len(self._lines) else None
            )
            self._add_line(line, previous, following)
        self._close()
        return self._blocks

    def _add_line(
        self, line: _Line, previous: _Line | None, following: _Line | None
    ) -> None:
        # Whether the text before is at an end, so that something new can start.
        is_new_start = (
            line.has_gap_before
            or previous is None
            or not (self._paragraph or self._items)
            or _LINE_END.search(previous.text) is not None
        )
        list_sign = self._read_list_sign(line, is_new_start=is_new_start)
        level = _find_heading_level(line, following) if is_new_start else None
        if level is not None and not self._continues_numbers(list_sign):
            self._close()
            self._blocks.append(
                HeadingBlock(text=line.text, level=level, page_number=line.page_number)
            )
        elif list_sign is not None:
            self._add_item(line, list_sign)
        elif line.has_gap_before or (
            is_new_start and _LEGAL_PARAGRAPH.match(line.text) is not None
        ):
            self._close()
            self._paragraph.append(line)
        elif self._items:
            self._items[-1][1].append(line)
        else:
            self._paragraph.append(line)

    def _read_list_sign(self, line: _Line, *, is_new_start: bool) -> _ListSign | None:
        text = line.text
        if (match := _BULLET.match(text)) is not None:
            return _ListSign(style=text[0], number=None, text=text[match.end() :])
        if _LETTERED_ITEM.match(text) is not None:
            return _ListSign(style="a)", number=None, text=text)
        match = _NUMBERED_ITEM.match(text)
        if match is None:
            return None
        list_sign = _ListSign(style=f"1{match[2]}", number=int(match[1]), text=text)
        if self._continues_numbers(list_sign):
            return list_sign
        # "until the" + "18. birthday", or a new line with "1. Januar".
        first_word = text[match.end() :].partition(" ")[0]
        return list_sign if is_new_start and first_word not in MONTH_NAMES else None

    def _continues_numbers(self, list_sign: _ListSign | None) -> bool:
        return list_sign is not None and any(
            style == list_sign.style
            and number is not None
            and number + 1 == list_sign.number
            for style, number in self._styles
        )

    def _add_item(self, line: _Line, list_sign: _ListSign) -> None:
        if self._paragraph or (
            line.has_gap_before
            and list_sign.number is not None
            and not self._continues_numbers(list_sign)
        ):
            self._close()
        styles = [style for style, _ in self._styles]
        depth = (
            styles.index(list_sign.style) if list_sign.style in styles else len(styles)
        )
        self._styles[depth:] = [(list_sign.style, list_sign.number)]
        item_line = _Line(
            text=list_sign.text, page_number=line.page_number, has_gap_before=False
        )
        self._items.append((depth, [item_line]))

    def _close(self) -> None:
        if self._paragraph:
            self._blocks.append(_build_paragraph(self._paragraph))
        items = tuple(
            ListItem(text=text, depth=depth, page_number=lines[0].page_number)
            for depth, lines in self._items
            # A list sign alone, without any text, says nothing.
            if (text := " ".join(line.text for line in lines).strip())
        )
        if items:
            self._blocks.append(
                ListBlock(items=items, page_number=items[0].page_number)
            )
        self._paragraph = []
        self._items = []
        self._styles = []


def _build_paragraph(lines: Sequence[_Line]) -> ParagraphBlock:
    length = 0
    later_pages: list[tuple[int, int]] = []
    page_number = lines[0].page_number
    for line in lines:
        if line.page_number is not None and line.page_number != page_number:
            page_number = line.page_number
            later_pages.append((length, page_number))
        length += len(line.text) + 1
    return ParagraphBlock(
        text=" ".join(line.text for line in lines),
        page_number=lines[0].page_number,
        later_pages=tuple(later_pages),
    )


def _find_heading_level(line: _Line, following: _Line | None) -> int | None:
    text = line.text
    if (
        following is None
        or len(text) > _MAX_HEADING_CHARACTERS
        or text.endswith((".", ",", ";", ":", "-"))
    ):
        return None
    # A line that goes on in small letters is the start of a long sentence.
    if following.text[0].islower() and not following.has_gap_before:
        return None

    numbered_match = _NUMBERED_HEADING.match(text)
    if numbered_match is not None:
        number, first_word = numbered_match.groups()
        if first_word[0].isupper() and first_word not in ("Uhr", "Euro", *MONTH_NAMES):
            return min(number.count(".") + 2, MAX_HEADING_LEVEL)
        return None

    is_alone = line.has_gap_before and following.has_gap_before
    legal_match = _LEGAL_HEADING.match(text)
    if legal_match is not None:
        is_title = _is_title_word(legal_match[1])
        is_before_paragraph = _LEGAL_PARAGRAPH.match(following.text) is not None
        return 3 if is_title and (is_alone or is_before_paragraph) else None

    title = _SINGLE_NUMBER.sub("", text, count=1)
    if (
        is_alone
        and title[0].isupper()
        and ":" not in title
        and len(title.split()) <= _MAX_LONE_HEADING_WORDS
        and not _is_list_line(following.text)
    ):
        return 2
    return None


def _is_title_word(word: str) -> bool:
    # "§ 10 Abs. 1", "§ 27 WoGG" and "§ 7 SGB II" name a rule, not a title.
    return (
        word[0].isupper()
        and word not in _NO_TITLE_WORDS
        and sum(letter.isupper() for letter in word) == 1
    )


def _is_list_line(text: str) -> bool:
    return any(
        pattern.match(text) is not None
        for pattern in (_BULLET, _NUMBERED_ITEM, _LETTERED_ITEM)
    )
