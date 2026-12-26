"""Cleans the text of a knowledge source (RAG §4 step 3, MEMORY D-078).

`content_hash` is built from the cleaned text, so the same content must always
give the same text. Cleaning a clean text again changes nothing.

The functions are synchronous, and their time grows only with the length of
the text, because the text comes from outside.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from typing import Final

from app.features.knowledge.text_blocks import (
    LINE_MARKER,
    HeadingBlock,
    ListBlock,
    ParagraphBlock,
    TextBlock,
)

# These become normal letters. NFKC would do it too, but it also turns "m²"
# into "m2" and "½" into "1⁄2".
_LIGATURES: Final = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}
_LINE_BREAKS: Final = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
# The hyphen and the one that never breaks a line. A search for "E-Mail" finds
# the word only with the normal sign.
_HYPHENS: Final = "\u2010\u2011"
# Word writes its list signs with a font of its own, at these places.
_PRIVATE_LIST_SIGNS: Final = "\uf0a7\uf0b7\uf0d8\uf0fc"

_SPLIT_BY_SOFT_HYPHEN: Final = re.compile(r"\u00ad[^\S\n]*\n[^\S\n]*")
_LAST_WORD: Final = re.compile(r"(\w+)-$")
_MAX_WORD_CHARACTERS: Final = 100
# "Kranken- und Pflegeversicherung": here the hyphen stands for a missing part.
_JOINING_WORDS: Final = frozenset(
    {"und", "oder", "bzw.", "beziehungsweise", "sowie", "und/oder", "bis"}
)

# A header or footer has at most this many lines.
_EDGE_LINES: Final = 3
_MIN_PAGES_FOR_REPEATED_LINES: Final = 3
# A line with a legal paragraph, an amount or a share is a rule. It always stays.
_RULE_SIGN: Final = re.compile(r"[§€%]|\bAbs\.|\b(?:Euro|EUR|Prozent)\b")
_NAMED_PAGE_NUMBER: Final = re.compile(
    r"(?:[-–—|]\s?)?(?:Seite|S\.|Blatt|Page)\s?\d{1,4}"
    r"(?:\s?(?:von|/|of)\s?\d{1,4})?(?:\s?[-–—|])?",
    re.IGNORECASE,
)
# "3", "- 3 -" or "3/12". It can also be an amount. The total has at most three
# digits, because "12/2026" is a date.
_BARE_PAGE_NUMBER: Final = re.compile(
    r"(?:[-–—|]\s?)?(\d{1,4})(?:\s?(?:von|/|of)\s?\d{1,3})?(?:\s?[-–—|])?"
)
_NUMBER: Final = re.compile(r"\d+")
# Where a page number stands in a line with other words. "Pflegegrad 1" on page
# 1 and "Pflegegrad 2" on page 2 count the pages too, but they are rules.
_PAGE_NUMBER_PLACES: Final = (
    # "Seite 3", "S. 3"
    re.compile(r"(?<!\w)(?:(?i:Seite|Blatt|Page)|S\.)\s?(\d{1,4})(?![.,]?\d|\w)"),
    # "- 3 -" at the start or the end
    re.compile(r"^[-–—]\s?(\d{1,4})\s?[-–—](?!\S)"),
    re.compile(r"(?<!\S)[-–—]\s?(\d{1,4})\s?[-–—]$"),
    # "Merkblatt | 3", "3 | Merkblatt"
    re.compile(r"[|•·]\s?(\d{1,4})$"),
    re.compile(r"^(\d{1,4})\s?[|•·]"),
)
# "3 von 12", "3/12"
_COUNTED_PAGE_NUMBER: Final = re.compile(
    r"(?<![\w.,/])(\d{1,4})\s?(?:von|/|of)\s?(\d{1,3})(?![\w/]|[.,]\d)"
)


class _CharacterTable(dict[int, str | None]):
    # What `str.translate` puts in the place of each character. An entry is
    # made at the first use, because Unicode has over a million of them.
    def __missing__(self, code_point: int) -> str | None:
        character = chr(code_point)
        self[code_point] = result = _choose_character(character)
        return result


def _choose_character(character: str) -> str | None:
    if character in _LINE_BREAKS:
        return "\n"
    if character in _LIGATURES:
        return _LIGATURES[character]
    if character in _HYPHENS:
        return "-"
    if character in _PRIVATE_LIST_SIGNS:
        return "•"
    category = unicodedata.category(character)
    if character == "\t" or category == "Zs":
        return " "
    # Control characters, invisible signs, halves of characters and signs that
    # only one font knows. The database refuses some of them.
    return None if category in ("Cc", "Cf", "Cs", "Co") else character


_CHARACTER_TABLE: Final = _CharacterTable()


def clean_text(text: str) -> str:
    """Clean a text with its lines.

    Args:
        text: Any text, for example the text block of an admin.

    Returns:
        The text. Its lines have no space at the start and end, and at most
        one empty line stands between two lines.
    """
    return "\n".join(_join_split_words(_clean_lines(text)))


def clean_blocks(blocks: Iterable[TextBlock]) -> list[TextBlock]:
    """Clean the blocks of a web page.

    Args:
        blocks: The blocks in reading order.

    Returns:
        The cleaned blocks. A block without text is left out.
    """
    cleaned_blocks = (_clean_block(block) for block in blocks)
    return [block for block in cleaned_blocks if block is not None]


def clean_pages(pages: Sequence[str]) -> list[str]:
    """Clean the pages of a PDF and remove what repeats on them.

    Args:
        pages: The text of each page in its order.

    Returns:
        One text for each page, so the position still gives the page number.
        A page without text is an empty string. A word that was split between
        two pages stands whole on the first of them.
    """
    page_lines = [_clean_lines(page) for page in pages]
    repeated_lines = _find_repeated_lines(page_lines)
    number_offsets = _find_page_number_offsets(page_lines)

    def is_removable(line: str, page_index: int) -> bool:
        if _RULE_SIGN.search(line) is not None:
            return False
        if _hide_numbers(line) in repeated_lines:
            return True
        if _NAMED_PAGE_NUMBER.fullmatch(line) is not None:
            return True
        number = _read_bare_number(line)
        return number is not None and number - page_index in number_offsets

    remaining_pages = [
        _trim_edges(lines, page_index, is_removable)
        for page_index, lines in enumerate(page_lines)
    ]
    _join_words_between_pages(remaining_pages)
    return ["\n".join(_join_split_words(lines)) for lines in remaining_pages]


def _clean_characters(text: str) -> str:
    text = text.replace("\r\n", "\n")
    text = _SPLIT_BY_SOFT_HYPHEN.sub("", text)
    # First the invisible signs, because they can stand between a letter and
    # its accent. NFC keeps "m²" and "½".
    return unicodedata.normalize("NFC", text.translate(_CHARACTER_TABLE))


def _clean_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw_line in _clean_characters(text).split("\n"):
        line = " ".join(raw_line.split())
        if line or (lines and lines[-1]):
            lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _join_split_words(lines: Sequence[str]) -> list[str]:
    joined_lines: list[list[str]] = []
    for line in lines:
        connection = (
            _find_connection(joined_lines[-1][-1], line) if joined_lines else None
        )
        if connection is None:
            joined_lines.append([line])
        else:
            joined_lines[-1][-1] = joined_lines[-1][-1][:-1] + connection
            joined_lines[-1].append(line)
    return ["".join(parts) for parts in joined_lines]


def _find_connection(line: str, next_line: str) -> str | None:
    # What stands in the place of the hyphen at the end of a line. `None` means
    # that the line does not end inside of a word.
    match = _LAST_WORD.search(line[-_MAX_WORD_CHARACTERS:])
    if match is None or not next_line[:1].isalnum() or LINE_MARKER.match(next_line):
        return None
    if next_line[:_MAX_WORD_CHARACTERS].split()[0] in _JOINING_WORDS:
        return "- "
    last_part = match[1]
    # "EU-" + "weit" and "18-" + "jährig" keep their hyphen.
    is_split_word = (
        next_line[0].islower()
        and not last_part.isupper()
        and not last_part[-1].isdigit()
    )
    return "" if is_split_word else "-"


def _join_words_between_pages(pages: Sequence[list[str]]) -> None:
    # A page without text, for example with a picture, may stand between.
    last_lines: list[str] = []
    for lines in pages:
        if last_lines and lines:
            connection = _find_connection(last_lines[-1], lines[0])
            if connection is not None and connection != "- ":
                word, _, rest = lines[0].partition(" ")
                last_lines[-1] = last_lines[-1][:-1] + connection + word
                lines[0] = rest
                while lines and not lines[0]:
                    del lines[0]
        last_lines = lines or last_lines


def _clean_block(block: TextBlock) -> TextBlock | None:
    match block:
        case HeadingBlock():
            text = _clean_single_line(block.text)
            return replace(block, text=text) if text else None
        case ParagraphBlock():
            text = clean_text(block.text)
            return replace(block, text=text) if text else None
        case ListBlock():
            items = tuple(
                replace(item, text=text)
                for item in block.items
                if (text := _clean_single_line(item.text))
            )
            return replace(block, items=items) if items else None
        case _:
            # An empty cell stays, because it holds the place of its column.
            cleaned_rows = (
                tuple(replace(cell, text=_clean_single_line(cell.text)) for cell in row)
                for row in block.rows
            )
            rows = tuple(row for row in cleaned_rows if any(cell.text for cell in row))
            return replace(block, rows=rows) if rows else None


def _clean_single_line(text: str) -> str:
    return " ".join(clean_text(text).split())


def _hide_numbers(line: str) -> str:
    return _NUMBER.sub("#", line)


def _get_edge_lines(lines: Sequence[str]) -> set[str]:
    filled_lines = [line for line in lines if line]
    return {*filled_lines[:_EDGE_LINES], *filled_lines[-_EDGE_LINES:]}


def _find_repeated_lines(page_lines: Sequence[Sequence[str]]) -> set[str]:
    # The lines come back with "#" in the place of each number.
    if len(page_lines) < _MIN_PAGES_FOR_REPEATED_LINES:
        return set()
    places_by_line: defaultdict[str, list[tuple[int, str]]] = defaultdict(list)
    for page_index, lines in enumerate(page_lines):
        for line in _get_edge_lines(lines):
            places_by_line[_hide_numbers(line)].append((page_index, line))
    return {
        repeated_line
        for repeated_line, places in places_by_line.items()
        # A line of only numbers can be an amount. See the page numbers.
        if len({page_index for page_index, _ in places}) > len(page_lines) / 2
        and any(sign.isalpha() for sign in repeated_line)
        and _has_only_header_numbers(places)
    }


def _has_only_header_numbers(places: Sequence[tuple[int, str]]) -> bool:
    # Whether each number of a repeated line is the same everywhere or is the
    # page number. Any other number can be a rule: "Haushalt mit 2 Personen".
    page_number_positions = set.intersection(
        *(_find_page_number_positions(line) for _, line in places)
    )
    numbers_by_position = zip(
        *(_NUMBER.findall(line) for _, line in places), strict=True
    )
    for position, numbers in enumerate(numbers_by_position):
        if len(set(numbers)) == 1:
            continue
        if position not in page_number_positions:
            return False
        offsets = {
            int(number) - page_index
            for number, (page_index, _) in zip(numbers, places, strict=True)
        }
        if len(offsets) > 1:
            return False
    return True


def _find_page_number_positions(line: str) -> set[int]:
    # Which numbers of the line, counted from 0, stand like a page number.
    starts = {
        match.start(1)
        for pattern in _PAGE_NUMBER_PLACES
        for match in pattern.finditer(line)
    }
    starts |= {
        match.start(1)
        for match in _COUNTED_PAGE_NUMBER.finditer(line)
        if int(match[1]) <= int(match[2])
    }
    return {
        position
        for position, match in enumerate(_NUMBER.finditer(line))
        if match.start() in starts
    }


def _read_bare_number(line: str) -> int | None:
    match = _BARE_PAGE_NUMBER.fullmatch(line)
    return int(match[1]) if match is not None else None


def _find_page_number_offsets(page_lines: Sequence[Sequence[str]]) -> set[int]:
    # A page number grows by one with each page, an amount does not.
    if len(page_lines) < _MIN_PAGES_FOR_REPEATED_LINES:
        return set()
    counts: Counter[int] = Counter()
    for page_index, lines in enumerate(page_lines):
        numbers = {_read_bare_number(line) for line in _get_edge_lines(lines)}
        counts.update(number - page_index for number in numbers if number is not None)
    return {offset for offset, count in counts.items() if count > len(page_lines) / 2}


def _trim_edges(
    lines: list[str], page_index: int, is_removable: Callable[[str, int], bool]
) -> list[str]:
    # Only from the edge on, so a line in the middle of a page always stays.
    start, end = 0, len(lines)
    for _ in range(_EDGE_LINES):
        while start < end and not lines[start]:
            start += 1
        if start < end and is_removable(lines[start], page_index):
            start += 1
    for _ in range(_EDGE_LINES):
        while start < end and not lines[end - 1]:
            end -= 1
        if start < end and is_removable(lines[end - 1], page_index):
            end -= 1
    while start < end and not lines[start]:
        start += 1
    while start < end and not lines[end - 1]:
        end -= 1
    return lines[start:end]
