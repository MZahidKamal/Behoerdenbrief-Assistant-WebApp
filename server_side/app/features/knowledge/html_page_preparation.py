"""Prepares an HTML page, so that no question or number is lost (RAG §4 step 2).

Official pages hide questions in buttons, in `<summary>` or only in an
attribute of an own element. An answer without its question is dangerous: "No,
you must insure yourself" alone says nothing about when. So this code makes
real headings of them first. The rules follow HTML, ARIA and common names of
web components, never one site (MEMORY D-078).

The page comes from outside and can be hostile. So nothing here moves text
between elements, because that becomes very slow with many elements: an element
that is not wanted is emptied, and another one only gets a new name.
"""

import re
from typing import Final

from lxml.html import HtmlElement

from app.features.knowledge.text_blocks import LINE_MARKER, MAX_HEADING_LEVEL

HEADING_TAGS: Final = ("h1", "h2", "h3", "h4", "h5", "h6")
LIST_TAGS: Final = ("ul", "ol", "dl")
# Elements that stand inside a line. Every other one starts a new line.
INLINE_TAGS: Final = frozenset(
    {
        *("a", "abbr", "acronym", "b", "bdi", "bdo", "big", "br", "button", "cite"),
        *("code", "data", "del", "dfn", "em", "font", "i", "img", "input", "ins"),
        *("kbd", "label", "mark", "meter", "nobr", "output", "progress", "q", "s"),
        *("samp", "small", "span", "strike", "strong", "sub", "sup", "time", "tt"),
        *("u", "var", "wbr"),
    }
)
_BOX_TAGS: Final = frozenset(
    {
        *("html", "body", "main", "article", "section", "header", "hgroup", "div"),
        *("p", "blockquote", "pre", "address", "center", "details", "summary"),
        *("figure", "figcaption", "picture", "fieldset", "legend", "hr", "form"),
        *("table", "caption", "colgroup", "col", "thead", "tbody", "tfoot", "tr"),
        *("td", "th", "li", "dt", "dd", *HEADING_TAGS, *LIST_TAGS),
    }
)

# Nobody can see the text of these elements. `<head>` is not here: the parser
# puts visible text into it when a page forgets its own `<head>`.
INVISIBLE_TAGS: Final = ("script", "style", "noscript", "template", "svg", "title")
# Menus, forms and boxes beside the main text.
_UNWANTED_TAGS: Final = (
    *INVISIBLE_TAGS,
    *("nav", "footer", "aside", "form", "dialog", "iframe", "select", "textarea"),
)
_UNWANTED_ROLES: Final = frozenset(
    {
        *("navigation", "contentinfo", "complementary", "search"),
        *("dialog", "alertdialog", "menu", "menubar"),
    }
)
# The path to the page ("Home > Family"), as an own element. In HTML it is a
# `<nav>`, which is not wanted either.
_UNWANTED_CUSTOM_NAME: Final = re.compile(r"-breadcrumbs?$")

_CUSTOM_HEADING_NAME: Final = re.compile(r"-head(?:line|ing)$")
_CUSTOM_QUESTION_NAME: Final = re.compile(r"^(?=.*-).*(?:accordion|expandable)")
_CUSTOM_LINK_NAME: Final = re.compile(r"-(?:link|button)$")
_QUESTION_ATTRIBUTES: Final = ("summary", "heading", "headline", "title", "label")
_MAX_START_CHARACTERS: Final = 5_000

_RAISED_DIGITS: Final = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_LOWERED_DIGITS: Final = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def squeeze_spaces(text: str | None) -> str:
    """Turn every run of spaces and line breaks into one space.

    Args:
        text: Any text, or `None` for no text.

    Returns:
        The text in one line, without a space at its start and end.
    """
    return " ".join((text or "").split())


def prepare_page(root: HtmlElement, *, is_whole_page: bool) -> None:
    """Prepare a page or its main part for reading. It changes the elements.

    After it, the part has only elements with normal HTML names.

    Args:
        root: The main part of a page or a whole page.
        is_whole_page: Whether the page marks no main part. Then the header
            of the site goes away too.
    """
    _empty_elements(
        [element for element in root.iterdescendants("*") if _is_unwanted(element)]
    )
    _keep_raised_and_lowered_digits(root)
    _make_headings(root)
    if is_whole_page:
        # The header of a site has only its menus and its name. A header with
        # a heading outside of the menus belongs to the text.
        _empty_elements(
            [
                header
                for header in root.iter("header")
                if next(header.iter(*HEADING_TAGS), None) is None
            ]
        )
    _write_list_numbers(root)
    _rename_unknown_elements(root)


def _is_unwanted(element: HtmlElement) -> bool:
    if element.tag == "form" and next(element.iter("h1", "main"), None) is not None:
        # Some systems put the whole page into one form.
        return False
    return (
        element.tag in _UNWANTED_TAGS
        or element.get("role") in _UNWANTED_ROLES
        or _UNWANTED_CUSTOM_NAME.search(element.tag) is not None
    )


def _empty_elements(elements: list[HtmlElement]) -> None:
    for element in elements:
        # The text after the element belongs to the page and stays.
        element.clear(keep_tail=True)
        element.tag = "span"


def _keep_raised_and_lowered_digits(root: HtmlElement) -> None:
    # Without this, "590<sup>1</sup> Euro" becomes "5901 Euro".
    for element in root.iter("sup", "sub"):
        digits = squeeze_spaces(element.text)
        if len(element) == 0 and digits.isascii() and digits.isdecimal():
            table = _RAISED_DIGITS if element.tag == "sup" else _LOWERED_DIGITS
            element.text = digits.translate(table)


def _make_headings(root: HtmlElement) -> None:
    regions = _find_controlled_regions(root)
    last_level = 1
    questions_in_attributes: list[tuple[HtmlElement, str, int]] = []
    for position, element in enumerate(root.iter("*")):
        level = _read_heading_level(element)
        if level is not None:
            element.tag = f"h{level}"
            last_level = level
            continue

        # A question stands one level below the last real heading.
        question_level = min(last_level + 1, MAX_HEADING_LEVEL)
        if element.tag == "summary" or _is_button(element):
            if _has_heading_around(element):
                element.tag = "span"
            elif next(element.iter(*HEADING_TAGS), None) is not None:
                element.tag = "div"
            elif element.tag == "summary" or _opens_region(element, position, regions):
                element.tag = f"h{question_level}"
        elif _CUSTOM_QUESTION_NAME.search(element.tag):
            question = _find_question_in_attributes(element)
            if question:
                questions_in_attributes.append((element, question, question_level))

    # Only now, because a new element would change the positions above.
    for element, question, level in questions_in_attributes:
        heading = element.makeelement(f"h{level}")
        heading.text = question
        heading.tail = element.text
        element.text = None
        element.insert(0, heading)


def _read_heading_level(element: HtmlElement) -> int | None:
    # A real heading: `<h2>`, role="heading", or an own element with a level.
    if element.tag in HEADING_TAGS:
        return min(int(element.tag[1]), MAX_HEADING_LEVEL)
    if element.get("role") == "heading":
        # Without a level, ARIA counts it as 2.
        return _parse_level(element.get("aria-level")) or 2
    if _CUSTOM_HEADING_NAME.search(element.tag):
        return _parse_level(element.get("level") or element.get("aria-level"))
    return None


def _parse_level(value: str | None) -> int | None:
    if value is None or re.fullmatch(r"[1-9]", value.strip(), re.ASCII) is None:
        return None
    return min(int(value), MAX_HEADING_LEVEL)


def _is_button(element: HtmlElement) -> bool:
    return "button" in (element.tag, element.get("role"))


def _has_heading_around(element: HtmlElement) -> bool:
    return next(element.iterancestors(*HEADING_TAGS), None) is not None


def _find_controlled_regions(root: HtmlElement) -> dict[str, int]:
    # The parts of the page that a button opens, with their positions. A part
    # without text has the position -1, so no button stands above it.
    controlled_ids = {
        element_id
        for element in root.iter("*")
        if _is_button(element)
        for element_id in (element.get("aria-controls") or "").split()
    }
    regions: dict[str, int] = {}
    for position, element in enumerate(root.iter("*")):
        element_id = element.get("id")
        if element_id in controlled_ids and element_id not in regions:
            regions[element_id] = position if _has_text(element) else -1
    return regions


def _opens_region(button: HtmlElement, position: int, regions: dict[str, int]) -> bool:
    # A question stands above its answer. "Show more" stands below the part
    # that it opens, and a menu was emptied before, so both are no heading.
    controlled_ids = (button.get("aria-controls") or "").split()
    region_positions = [regions[name] for name in controlled_ids if name in regions]
    if region_positions:
        return max(region_positions) > position
    if button.get("aria-expanded") is None:
        return False
    following = button.getnext()
    if following is None and button.getparent() is not None:
        following = button.getparent().getnext()
    return following is not None and _has_text(following)


def _has_text(element: HtmlElement) -> bool:
    return any(text.strip() for text in element.itertext())


def _find_question_in_attributes(element: HtmlElement) -> str:
    for attribute in _QUESTION_ATTRIBUTES:
        question = squeeze_spaces(element.get(attribute))
        if question:
            return "" if question in _read_start_of_text(element) else question
    return ""


def _read_start_of_text(element: HtmlElement) -> str:
    # Own elements can stand in each other, so reading all of their text again
    # and again would be slow. A question stands at the start.
    parts: list[str] = []
    length = 0
    for text in element.itertext():
        parts.append(text)
        length += len(text)
        if length > _MAX_START_CHARACTERS:
            break
    return squeeze_spaces("".join(parts)[:_MAX_START_CHARACTERS])


def _rename_unknown_elements(root: HtmlElement) -> None:
    # Sites make their own elements, for a box or for one word in a sentence.
    # The outer element comes first, so its new name is already known.
    for element in root.iter("*"):
        if element is root or element.tag in INLINE_TAGS or element.tag in _BOX_TAGS:
            continue
        if _CUSTOM_LINK_NAME.search(element.tag) and element.get("role") is None:
            element.set("role", "link")
        element.tag = "span" if _is_in_a_line(element) else "div"


def _is_in_a_line(element: HtmlElement) -> bool:
    parent = element.getparent()
    if parent.tag in INLINE_TAGS or parent.tag in ("p", "dt", *HEADING_TAGS):
        return True
    previous = element.getprevious()
    text_before = parent.text if previous is None else previous.tail
    return bool(squeeze_spaces(text_before) or squeeze_spaces(element.tail))


def _write_list_numbers(root: HtmlElement) -> None:
    # The browser draws the numbers of a list. Other rules refer to them
    # ("number 2"), so they become text.
    for ordered_list in root.iter("ol"):
        # A list of whole sections has its headings, it needs no numbers.
        if next(ordered_list.iter(*HEADING_TAGS), None) is not None:
            continue
        number = _parse_whole_number(ordered_list.get("start"), default=1)
        for item in ordered_list.iterchildren("li"):
            number = _parse_whole_number(item.get("value"), default=number)
            text = (item.text or "").lstrip()
            if LINE_MARKER.match(text) is None:
                marker = _build_list_marker(number, ordered_list.get("type"))
                item.text = f"{marker} {text}"
            number += 1


def _parse_whole_number(value: str | None, *, default: int) -> int:
    if value is None or re.fullmatch(r"\d{1,6}", value.strip(), re.ASCII) is None:
        return default
    return int(value)


def _build_list_marker(number: int, list_type: str | None) -> str:
    if list_type in ("a", "A") and 1 <= number <= 26:
        return f"{chr(ord(list_type) + number - 1)})"
    return f"{number}."
