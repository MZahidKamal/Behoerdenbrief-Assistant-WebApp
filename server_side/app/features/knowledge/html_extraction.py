"""Takes the main text out of an HTML page (RAG §4 step 2, MEMORY D-078).

Our own reader takes everything in the main part of a page. A lost rule is
worse than a few foreign lines, because nobody notices that an answer misses
it. A page that marks no main part is read whole, without its menus.

Nothing here opens a link or a file. The functions are synchronous and can
take seconds for a hostile page, so the caller runs them in a thread.
"""

import codecs
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Final

from lxml import etree
from lxml.html import HtmlElement, HTMLParser, document_fromstring

from app.features.knowledge.html_block_reading import read_blocks
from app.features.knowledge.html_page_preparation import INVISIBLE_TAGS, prepare_page
from app.features.knowledge.text_blocks import (
    HeadingBlock,
    ListBlock,
    ParagraphBlock,
    TextBlock,
)

# Below one of these, a source needs a look: the site was changed, or its text
# comes only with JavaScript. The lowest share of the pages that were checked
# is written in MEMORY D-078.
MIN_EXPECTED_TEXT_SHARE: Final = 0.8
MIN_EXPECTED_CHARACTERS: Final = 500

# A browser looks for `<meta charset>` only at the start of a page.
_CHARSET_SEARCH_BYTES: Final = 4096
_META_CHARSET: Final = re.compile(rb"<meta[^>]{0,200}?charset\s*=\s*[\"']?([\w.:-]+)")

# Python has text codecs that are very slow for large input or that are no
# charset of a page, for example `punycode`.
_CHARSET_NAMES: Final = re.compile(
    r"utf-8|utf-8-sig|utf-16|utf-16-le|utf-16-be|cp125\d|iso8859-\d+|koi8-[ru]"
)
_BYTE_ORDER_MARKS: Final = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
# A UTF-8 page with a few broken bytes is still a UTF-8 page.
_MAX_BROKEN_SHARE: Final = 0.1

# The name of the element, or its role.
_DIALOG_NAMES: Final = frozenset({"dialog", "alertdialog"})

# lxml cannot read these. A NUL would also end the page.
_CONTROL_CHARACTERS: Final = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True, kw_only=True)
class ExtractedPage:
    """The main text of a page.

    Attributes:
        blocks: The text in reading order. Empty when the page has no main
            text.
        kept_text_share: How much of the visible text of the part that was
            read is in the blocks, from 0 to 1. Menus and links count as
            visible. A low number means that text was lost. It is 0 when the
            page is nested so deeply that the parser stopped before its end.
        character_count: The characters in the blocks, without spaces.
        has_main_part: Whether the page marks its main part. Without it, the
            menus count as visible, so a low share can come without a loss.
    """

    blocks: tuple[TextBlock, ...] = field(repr=False)
    kept_text_share: float
    character_count: int
    has_main_part: bool


def extract_html_page(content: bytes, header_charset: str | None) -> ExtractedPage:
    """Take the main text with its headings, lists and tables out of a page.

    Args:
        content: The page as the server sent it.
        header_charset: The charset of the `Content-Type` header. It can be
            missing or wrong.

    Returns:
        The blocks and how much of the visible text they hold.
    """
    page, is_complete = _parse_page(decode_html(content, header_charset))
    if page is None:
        return ExtractedPage(
            blocks=(), kept_text_share=0.0, character_count=0, has_main_part=False
        )

    main_part = _find_main_part(page)
    part = page if main_part is None else main_part
    visible_character_count = _count_characters(_iterate_visible_texts(part))
    prepare_page(part, is_whole_page=main_part is None)
    blocks = read_blocks(part)

    # A question from an attribute is no visible text, so the share could
    # become more than 1.
    character_count = _count_characters(_iterate_block_texts(blocks))
    share = min(character_count / max(visible_character_count, 1), 1.0)
    if not is_complete:
        # Nobody knows how much is missing.
        share = 0.0
    return ExtractedPage(
        blocks=tuple(blocks),
        kept_text_share=share,
        character_count=character_count,
        has_main_part=main_part is not None,
    )


def decode_html(content: bytes, header_charset: str | None) -> str:
    """Turn the bytes of a page into text. It never fails.

    The charset of the header counts first, then the one in the page. A
    charset that does not fit the bytes is not used.

    Args:
        content: The page as the server sent it.
        header_charset: The charset of the `Content-Type` header.

    Returns:
        The text.
    """
    for mark, charset in _BYTE_ORDER_MARKS:
        if content.startswith(mark):
            return content.removeprefix(mark).decode(charset, "replace")

    meta_match = _META_CHARSET.search(content[:_CHARSET_SEARCH_BYTES].lower())
    meta_charset = meta_match[1].decode("ascii", "replace") if meta_match else None
    found_charsets = (_find_charset(name) for name in (header_charset, meta_charset))
    charsets = [charset for charset in found_charsets if charset is not None]

    # Bytes with umlauts are almost never correct UTF-8 by chance. A charset
    # with one byte for each letter fits every page, so it proves nothing.
    is_utf_16 = bool(charsets) and charsets[0].startswith("utf-16")
    for charset in charsets if is_utf_16 else ["utf-8", *charsets]:
        try:
            return content.decode(charset)
        except UnicodeDecodeError:
            continue

    if "utf-8" in charsets:
        text = content.decode("utf-8", "replace")
        foreign_character_count = sum(character > "\x7f" for character in text)
        if text.count("\ufffd") <= foreign_character_count * _MAX_BROKEN_SHARE:
            return text
    # The usual charset of old German pages.
    return content.decode("cp1252", "replace")


def _find_charset(name: str | None) -> str | None:
    if name is None:
        return None
    try:
        charset = codecs.lookup(name).name
    except LookupError, ValueError:
        return None
    # A browser reads these as Windows-1252 too, for example for „ and €.
    if charset in ("iso8859-1", "ascii"):
        return "cp1252"
    return charset if _CHARSET_NAMES.fullmatch(charset) else None


def _parse_page(text: str) -> tuple[HtmlElement | None, bool]:
    # The page comes from outside. The parser never uses the network, and the
    # limits of lxml for depth and size stay on (`huge_tree`). The HTML parser
    # does not read a DTD and knows only the entities of HTML. The second value
    # tells whether the parser came to the end of the page.
    parser = HTMLParser(
        encoding="utf-8",
        no_network=True,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
    )
    cleaned_text = _CONTROL_CHARACTERS.sub("", text)
    try:
        page = document_fromstring(cleaned_text.encode(), parser=parser)
    except etree.LxmlError:
        # There is no element at all, for example in an empty page.
        return None, True
    return page, len(parser.error_log.filter_from_fatals()) == 0


def _find_main_part(page: HtmlElement) -> HtmlElement | None:
    main_parts = [
        element
        for element in page.iter("*")
        if _is_main_part(element)
        # One inside another one is never longer.
        and not any(_is_main_part(ancestor) for ancestor in element.iterancestors())
    ]
    if main_parts:
        return max(
            main_parts,
            key=lambda element: _count_characters(_iterate_visible_texts(element)),
        )
    articles = list(page.iter("article"))
    return articles[0] if len(articles) == 1 else None


def _is_main_part(element: HtmlElement) -> bool:
    return "main" in (element.tag, element.get("role"))


def _is_dialog(element: HtmlElement) -> bool:
    return not _DIALOG_NAMES.isdisjoint((element.tag, element.get("role")))


def _iterate_visible_texts(root: HtmlElement) -> Iterator[str]:
    walker = etree.iterwalk(root, events=("start", "end"))
    for event, element in walker:
        if event == "end":
            # The text after the root does not belong to it.
            yield (element.tail or "") if element is not root else ""
        elif element.tag in INVISIBLE_TAGS or _is_dialog(element):
            # A dialog is closed until somebody opens it.
            walker.skip_subtree()
        else:
            yield element.text or ""


def _iterate_block_texts(blocks: Sequence[TextBlock]) -> Iterator[str]:
    for block in blocks:
        match block:
            case HeadingBlock() | ParagraphBlock():
                yield block.text
            case ListBlock():
                yield from (item.text for item in block.items)
            case _:
                yield from (cell.text for row in block.rows for cell in row)


def _count_characters(texts: Iterator[str]) -> int:
    return sum(len(part) for text in texts for part in text.split())
