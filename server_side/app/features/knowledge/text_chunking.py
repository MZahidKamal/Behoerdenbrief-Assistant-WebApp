"""Cuts the blocks of a knowledge source into chunks (RAG §5, MEMORY D-078).

A chunk never crosses a heading. Inside a section, whole units are packed
together: a paragraph, a list, a table, or a legal paragraph such as "(2)" with
everything that belongs to it. Only a unit that is too large is split, at the
best place that there is: blocks, items and rows, sentences, words.

No text is lost. Every text below a heading is in the chunks, exactly once when
the repeated start of each chunk is left out. A heading is in `section_title`,
or in the content when no title shows it in full.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Final

from app.features.knowledge.german_sentences import find_sentence_starts
from app.features.knowledge.text_blocks import (
    HeadingBlock,
    ListBlock,
    ParagraphBlock,
    TableBlock,
    TextBlock,
    build_block_lines,
)

# German text has about four characters for each token (RAG §5.2).
CHARACTERS_PER_TOKEN: Final = 4

SECTION_TITLE_SEPARATOR: Final = " › "
CHUNK_HEADER_SEPARATOR: Final = " · "
# The header is embedded with every chunk and has room for about 148 tokens.
_MAX_TITLE_PART_CHARACTERS: Final = 150

# A legal paragraph: "(2)", "§ 10", "Abs. 1", "Art. 6".
_LEGAL_START: Final = re.compile(
    r"\(\d{1,3}[a-z]?\)(?=\s|$)|(?:§{1,2}|Abs\.|Art\.)\s?\d"
)
_BETWEEN_WORDS: Final = re.compile(r"\s+(?=\S)")
# A sentence that is too long is split into parts of about this size.
_WORD_PART_CHARACTERS: Final = 200
# How much text before a place shows whether a sentence ends there.
_SENTENCE_CONTEXT_CHARACTERS: Final = 50


@dataclass(frozen=True, kw_only=True)
class ChunkSizes:
    """The sizes from the settings, in tokens (RAG §5.2).

    Attributes:
        target_tokens: A chunk that has reached this size gets no more units.
        max_tokens: No chunk is larger, its repeated start included.
        overlap_tokens: How much of the chunk before is repeated at most.
    """

    target_tokens: int
    max_tokens: int
    overlap_tokens: int


@dataclass(frozen=True, kw_only=True)
class TextChunk:
    """One piece of a text for the search.

    Attributes:
        content: The text, without a heading that the title shows in full.
        section_title: The nearest heading, for example "Voraussetzungen ›
            Kinder". `None` when no heading stands above the text.
        page_number: The page of a PDF where the new text starts, from 1.
        token_count: The estimated number of tokens of the content.
        repeated_character_count: How many characters at the start of the
            content repeat the end of the chunk before.
    """

    content: str = field(repr=False)
    section_title: str | None = field(repr=False)
    page_number: int | None
    token_count: int
    repeated_character_count: int


def estimate_token_count(text: str) -> int:
    """Estimate the number of tokens of a German text.

    Args:
        text: Any text.

    Returns:
        The characters divided by 4, rounded up. So it is 0 only for an empty
        text.
    """
    return -(-len(text) // CHARACTERS_PER_TOKEN)


def build_chunk_header(
    authority_name: str | None, source_title: str | None, section_title: str | None
) -> str:
    """Build the line that is embedded together with a chunk (RAG §5.3).

    Args:
        authority_name: The display name of the authority.
        source_title: The title of the knowledge source.
        section_title: The section title of the chunk.

    Returns:
        The parts with a separator between them. An empty part is left out.
    """
    parts = (authority_name, source_title, section_title)
    return CHUNK_HEADER_SEPARATOR.join(
        part.strip() for part in parts if part and part.strip()
    )


def build_chunks(blocks: Sequence[TextBlock], sizes: ChunkSizes) -> list[TextChunk]:
    """Cut a text into chunks.

    Args:
        blocks: The cleaned blocks in reading order.
        sizes: The sizes. The settings check that they fit together.

    Returns:
        The chunks in reading order. Every word of the blocks is in the
        section title or in the content of at least one of them.
    """
    chunks: list[TextChunk] = []
    for section in _build_sections(blocks):
        builder = _SectionChunkBuilder(section.title, sizes)
        chunks.extend(builder.build(section.blocks))
    return chunks


@dataclass(frozen=True, kw_only=True)
class _Section:
    title: str | None = field(repr=False)
    blocks: list[ParagraphBlock | ListBlock | TableBlock] = field(repr=False)


def _build_sections(blocks: Sequence[TextBlock]) -> list[_Section]:
    if not blocks:
        # A source without text. The list of the following blocks below always
        # ends with `None`, so it would be longer than an empty list.
        return []
    sections: list[_Section] = []
    # The headings above the current place, from the outside to the inside.
    path: tuple[HeadingBlock, ...] = ()
    # The headings of the path that no section has yet.
    new_headings: list[HeadingBlock] = []
    previous: TextBlock | None = None
    for block, following in zip(blocks, [*blocks[1:], None], strict=True):
        text_block: ParagraphBlock | ListBlock | TableBlock
        if not isinstance(block, HeadingBlock):
            text_block = block
            goes_on = previous is not None and not isinstance(previous, HeadingBlock)
        else:
            outer_path = tuple(
                heading for heading in path if heading.level < block.level
            )
            if _has_something_below(block, following):
                path = (*outer_path, block)
                new_headings.append(block)
                previous = block
                continue
            # Often a short fact and no heading, for example "Frist: ein Monat".
            # Several in a row share a section while the same heading is above.
            text_block = _turn_into_paragraph(block)
            goes_on = (
                isinstance(previous, HeadingBlock)
                and not new_headings
                and outer_path == path
            )
            path = outer_path
        if not goes_on:
            sections.append(_open_section(path, new_headings))
            new_headings = []
        sections[-1].blocks.append(text_block)
        previous = block
    return sections


def _has_something_below(heading: HeadingBlock, following: TextBlock | None) -> bool:
    if isinstance(following, HeadingBlock):
        return following.level > heading.level
    return following is not None


def _open_section(
    path: Sequence[HeadingBlock], new_headings: Sequence[HeadingBlock]
) -> _Section:
    # The nearest heading, with the h2 above it for h3 and h4.
    title_parts = [
        _shorten_title(heading.text)
        for heading in path
        if heading.level == 2 or heading is path[-1]
    ]
    return _Section(
        title=SECTION_TITLE_SEPARATOR.join(title_parts) or None,
        # What the title does not show in full stands at the start of the text.
        blocks=[
            _turn_into_paragraph(heading)
            for heading in new_headings
            if heading.text not in title_parts
        ],
    )


def _turn_into_paragraph(heading: HeadingBlock) -> ParagraphBlock:
    return ParagraphBlock(text=heading.text, page_number=heading.page_number)


def _shorten_title(title: str) -> str:
    if len(title) <= _MAX_TITLE_PART_CHARACTERS:
        return title
    start = title[:_MAX_TITLE_PART_CHARACTERS]
    return f"{start.rpartition(' ')[0] or start}…"


@dataclass(frozen=True, kw_only=True)
class _Piece:
    # A text that is not split any more, or not yet.
    text: str = field(repr=False)
    # What stands between this piece and the one before, in one chunk.
    separator: str
    page_number: int | None = None
    # The pages that begin inside the text, as in `ParagraphBlock`.
    later_pages: tuple[tuple[int, int], ...] = ()

    def split_at(self, positions: Sequence[int]) -> list[_Piece]:
        pieces = []
        separator = self.separator
        starts = [0, *positions]
        page_positions = [position for position, _ in self.later_pages]
        for start, end in zip(starts, [*positions, len(self.text)], strict=True):
            part = self.text[start:end]
            text = part.rstrip()
            if not text:
                # Only the spaces at the start of an inner item.
                continue
            first = bisect_right(page_positions, start)
            last = bisect_right(page_positions, end - 1)
            page_number = self.later_pages[first - 1][1] if first else self.page_number
            pieces.append(
                _Piece(
                    text=text,
                    separator=separator,
                    page_number=page_number,
                    later_pages=tuple(
                        (position - start, number)
                        for position, number in self.later_pages[first:last]
                    ),
                )
            )
            separator = part[len(text) :]
        return pieces


@dataclass(frozen=True, kw_only=True)
class _BlockPieces:
    # A block with its lines, and what decides about the blocks beside it.
    pieces: tuple[_Piece, ...]
    is_paragraph: bool
    is_legal_start: bool
    is_introduction: bool

    @property
    def length(self) -> int:
        return _count_length(self.pieces)


def _count_length(pieces: Sequence[_Piece]) -> int:
    return sum(len(piece.separator) + len(piece.text) for piece in pieces)


def _read_block(block: ParagraphBlock | ListBlock | TableBlock) -> _BlockPieces:
    lines = build_block_lines(block)
    page_numbers = (
        [item.page_number for item in block.items]
        if isinstance(block, ListBlock)
        else [block.page_number] * len(lines)
    )
    is_paragraph = isinstance(block, ParagraphBlock)
    return _BlockPieces(
        pieces=tuple(
            _Piece(
                text=line,
                separator="\n" if position else "\n\n",
                page_number=page_number,
                later_pages=(
                    block.later_pages if isinstance(block, ParagraphBlock) else ()
                ),
            )
            for position, (line, page_number) in enumerate(
                zip(lines, page_numbers, strict=True)
            )
        ),
        is_paragraph=is_paragraph,
        is_legal_start=is_paragraph and _LEGAL_START.match(lines[0]) is not None,
        is_introduction=is_paragraph and lines[0].endswith(":"),
    )


class _SectionChunkBuilder:
    def __init__(self, section_title: str | None, sizes: ChunkSizes) -> None:
        self._section_title = section_title
        self._target_length = sizes.target_tokens * CHARACTERS_PER_TOKEN
        self._max_length = sizes.max_tokens * CHARACTERS_PER_TOKEN
        self._overlap_length = sizes.overlap_tokens * CHARACTERS_PER_TOKEN
        self._chunks: list[TextChunk] = []
        # The chunk that is open.
        self._parts: list[str] = []
        self._length = 0
        self._repeated_length = 0
        self._page_number: int | None = None

    def build(
        self, blocks: Sequence[ParagraphBlock | ListBlock | TableBlock]
    ) -> list[TextChunk]:
        block_pieces = [_read_block(block) for block in blocks]
        for unit in self._group_legal_paragraphs(block_pieces):
            self._add_unit(unit)
        self._close_chunk()
        return self._chunks

    def _group_legal_paragraphs(
        self, blocks: Sequence[_BlockPieces]
    ) -> Iterator[list[_BlockPieces]]:
        # "(2)" with everything until the next one is one unit.
        legal_unit: list[_BlockPieces] = []
        other_blocks: list[_BlockPieces] = []
        for block in blocks:
            if block.is_legal_start:
                yield from self._group_introductions(other_blocks)
                other_blocks = []
                if legal_unit:
                    yield legal_unit
                legal_unit = [block]
            elif legal_unit:
                legal_unit.append(block)
            else:
                other_blocks.append(block)
        yield from self._group_introductions(other_blocks)
        if legal_unit:
            yield legal_unit

    def _group_introductions(
        self, blocks: Sequence[_BlockPieces]
    ) -> Iterator[list[_BlockPieces]]:
        # "You need:" stays with its list or table, when both fit together.
        introduction: _BlockPieces | None = None
        for block in blocks:
            if introduction is not None:
                if (
                    not block.is_paragraph
                    and introduction.length + block.length <= self._max_length
                ):
                    yield [introduction, block]
                    introduction = None
                    continue
                yield [introduction]
            introduction = block if block.is_introduction else None
            if introduction is None:
                yield [block]
        if introduction is not None:
            yield [introduction]

    def _add_unit(self, blocks: Sequence[_BlockPieces]) -> None:
        pieces = [piece for block in blocks for piece in block.pieces]
        if self._add_together(pieces):
            return
        if len(blocks) > 1:
            for unit in self._group_introductions(blocks):
                self._add_unit(unit)
            return
        for piece in pieces:
            self._add_piece(piece)

    def _add_piece(self, piece: _Piece) -> None:
        if self._add_together([piece]):
            return
        # The best kind of place that gives more than one part.
        positions = (
            find_sentence_starts(piece.text)
            or _find_word_positions(
                piece.text, min(_WORD_PART_CHARACTERS, self._target_length)
            )
            or range(self._target_length, len(piece.text), self._target_length)
        )
        for part in piece.split_at(positions):
            self._add_piece(part)

    def _add_together(self, pieces: Sequence[_Piece]) -> bool:
        # Adds the pieces to one chunk. `False` when no chunk can hold them.
        length = _count_length(pieces)
        if length - len(pieces[0].separator) > self._max_length:
            return False
        if self._parts and (
            self._length >= self._target_length
            or self._length + length > self._max_length
        ):
            self._close_chunk()
        if not self._parts:
            self._open_chunk(pieces[0], self._max_length - length)
            pieces = [_Piece(text=pieces[0].text, separator=""), *pieces[1:]]
        for piece in pieces:
            self._parts += (piece.separator, piece.text)
            self._length += len(piece.separator) + len(piece.text)
        return True

    def _open_chunk(self, first_piece: _Piece, free_length: int) -> None:
        self._page_number = first_piece.page_number
        overlap = self._find_overlap(min(self._overlap_length, free_length))
        self._parts = [overlap, first_piece.separator] if overlap else [""]
        self._length = sum(map(len, self._parts))
        self._repeated_length = self._length

    def _find_overlap(self, max_length: int) -> str:
        if not self._chunks or max_length <= 0:
            return ""
        # A chunk is closed only when it has reached the target, which is larger
        # than the overlap, or when it does not fit together with the next
        # unit. So it is always longer than its repeated part.
        content = self._chunks[-1].content
        earliest = len(content) - max_length
        context_start = max(earliest - _SENTENCE_CONTEXT_CHARACTERS, 0)
        for start in find_sentence_starts(content[context_start:]):
            if context_start + start >= earliest:
                return content[context_start + start :]
        match = _BETWEEN_WORDS.search(content, earliest - 1)
        return content[match.end() :] if match is not None else ""

    def _close_chunk(self) -> None:
        content = "".join(self._parts)
        self._chunks.append(
            TextChunk(
                content=content,
                section_title=self._section_title,
                page_number=self._page_number,
                token_count=estimate_token_count(content),
                repeated_character_count=self._repeated_length,
            )
        )
        self._parts = []
        self._length = 0


def _find_word_positions(text: str, part_length: int) -> list[int]:
    # Parts of many words, so that a very long line does not become a million
    # pieces. A single word is never cut here.
    positions: list[int] = []
    part_start = word_start = 0
    ends = [(match.start(), match.end()) for match in _BETWEEN_WORDS.finditer(text)]
    for word_end, next_word_start in [*ends, (len(text), len(text))]:
        if word_end - part_start > part_length and word_start > part_start:
            positions.append(word_start)
            part_start = word_start
        word_start = next_word_start
    return positions
