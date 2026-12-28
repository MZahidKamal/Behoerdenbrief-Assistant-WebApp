"""The three sections of a reply preview: purpose, content and attachments.

The check of the German letter counts the attachments, and the tool of the reply
chat changes single sentences. Both read the same headings here.

The patterns work on a stored text as it is. "য়" and "ো" have two forms in Unicode,
so the patterns accept both, and no caller must change the text before.
"""

import re
import unicodedata
from enum import StrEnum
from typing import Final


class PreviewSection(StrEnum):
    """One section. The value is the name of its group in the patterns."""

    PURPOSE = "purpose"
    CONTENT = "content"
    ATTACHMENTS = "attachments"


# What our own code writes.
ATTACHMENTS_HEADING: Final = "সংযুক্তি:"
NO_ATTACHMENT: Final = "নেই"

_YA_WITH_DOT: Final = "(?:\u09df|\u09af\u09bc)"
_VOWEL_O: Final = "(?:\u09cb|\u09c7\u09be)"
_SECTION_NAME: Final = (
    f"(?:(?P<{PreviewSection.PURPOSE}>উদ্দেশ্য)"
    f"|(?P<{PreviewSection.CONTENT}>বিষ{_YA_WITH_DOT}বস্তু)"
    f"|(?P<{PreviewSection.ATTACHMENTS}>সংযুক্তি))(?:সমূহ|গুল{_VOWEL_O}|গুলি)?"
)
_COLON: Final = "[:ঃ：]"
# At the start of a line, also with bold signs or without the colon.
SECTION_HEADING: Final = re.compile(
    rf"^[ \t*#_-]*{_SECTION_NAME}[ \t*_]*(?:{_COLON}[ \t*_]*|$)", re.MULTILINE
)
_NAME_WITH_COLON: Final = re.compile(rf"{_SECTION_NAME}[ \t*_]*{_COLON}")

_NONE_WORDS: Final = frozenset({NO_ATTACHMENT, "নাই"})
# "কোনো সংযুক্তি নেই", "এখনও কিছু নেই", "আপাতত নেই"
_FIRST_WORDS_BEFORE_NONE: Final = frozenset(
    {"কোনো", "কোন", "কিছু", "কিছুই", "এখন", "এখনো", "এখনও", "আপাতত", "সংযুক্তি"}
)
_WORD_LIMITS: Final = re.compile(r"[\s.,;:।()\[\]*_\"'“”‘’–—•-]+")


def read_section(heading: re.Match[str]) -> PreviewSection:
    """Tell which section a heading starts.

    Args:
        heading: A match of `SECTION_HEADING`.

    Returns:
        The section.
    """
    return next(section for section in PreviewSection if heading[section] is not None)


def has_section_name(text: str) -> bool:
    """Find out whether a text would start a section or look like it.

    Args:
        text: One line of a model.

    Returns:
        Whether it starts like a heading, or has a name of a section with a colon.
        The bare word inside a sentence is allowed.
    """
    return (
        SECTION_HEADING.search(text) is not None
        or _NAME_WITH_COLON.search(text) is not None
    )


def is_attachment_line(line: str) -> bool:
    """Find out whether a line of the section of the attachments names a document.

    Args:
        line: The line without the heading.

    Returns:
        False for an empty line and for "নেই" (none).
    """
    normal_line = unicodedata.normalize("NFC", line)
    words = [word for word in _WORD_LIMITS.split(normal_line) if word]
    if not words or words[0] in _NONE_WORDS:
        return False
    return not (words[-1] in _NONE_WORDS and words[0] in _FIRST_WORDS_BEFORE_NONE)
