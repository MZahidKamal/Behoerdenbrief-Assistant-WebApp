"""Build PDFs with text by hand, in the structure of real ones.

All sentences are invented (SECURITY §16a).
"""

from collections.abc import Mapping, Sequence

from tests.support.pdf_samples import (
    FIRST_FREE_NUMBER,
    FIRST_PAGE_NUMBER,
    build_pdf_objects,
    build_stream,
    write_pdf,
)

FONT_NUMBER = FIRST_FREE_NUMBER
RESOURCES_NUMBER = FIRST_FREE_NUMBER + 1
# Tests can use the numbers from here up to the first content for their objects.
FIRST_TEST_NUMBER = FIRST_FREE_NUMBER + 10
FIRST_CONTENT_NUMBER = 1000

# The usual font of a simple PDF: one byte is one letter of Windows.
WINDOWS_FONT = (
    b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"
)


def build_text_pdf(
    page_contents: Sequence[bytes | None],
    *,
    font: bytes = WINDOWS_FONT,
    resource_entries: bytes = b"",
    page_entries: bytes = b"",
    more_objects: Mapping[int, bytes] | None = None,
) -> bytes:
    """Build a PDF with one compressed content for each page.

    Args:
        page_contents: The text operators of each page. `None` is a page
            without any content. At most 97 pages, because the numbers from 100
            on belong to the font and the objects of the test.
        font: The font with the name `/F1`.
        resource_entries: More entries for the resources of all pages.
        page_entries: More entries for every page.
        more_objects: More objects, by their number. They can also replace a
            page, a content or the font.

    Returns:
        The bytes of the PDF.
    """
    objects = {
        FONT_NUMBER: font,
        RESOURCES_NUMBER: b"<</Font<</F1 %d 0 R>>%s>>"
        % (FONT_NUMBER, resource_entries),
    }
    for position, content in enumerate(page_contents):
        contents_entry = b""
        if content is not None:
            content_number = FIRST_CONTENT_NUMBER + position
            objects[content_number] = build_stream(content)
            contents_entry = b"/Contents %d 0 R" % content_number
        objects[FIRST_PAGE_NUMBER + position] = build_page(
            contents_entry + page_entries
        )
    return write_pdf(
        build_pdf_objects(
            page_count=len(page_contents),
            more_objects={**objects, **(more_objects or {})},
        )
    )


def build_page(entries: bytes) -> bytes:
    """Build a page that uses the shared resources.

    Args:
        entries: The entries of the page, such as its content.

    Returns:
        The object, ready to be written into a PDF.
    """
    return b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources %d 0 R%s>>" % (
        RESOURCES_NUMBER,
        entries,
    )


def show_text(text: str, x: int = 50, y: int = 700, size: int = 10) -> bytes:
    """Build the operators that show one line in the Windows font.

    Args:
        text: The text of the line.
        x: The distance from the left side of the page.
        y: The distance from the bottom of the page.
        size: The size of the font.

    Returns:
        The operators.
    """
    codes = text.encode("cp1252").hex().encode()
    return b"BT /F1 %d Tf %d %d Td <%s> Tj ET\n" % (size, x, y, codes)


def show_lines(lines: Sequence[str], x: int = 50, y: int = 700) -> bytes:
    """Build the operators that show lines below each other.

    Args:
        lines: The lines from top to bottom.
        x: The distance from the left side of the page.
        y: The distance of the first line from the bottom of the page.

    Returns:
        The operators.
    """
    return b"".join(
        show_text(line, x, y - 14 * position) for position, line in enumerate(lines)
    )


def build_two_byte_font(
    letter_table_entry: bytes = b"", first_part_number: int = FIRST_TEST_NUMBER
) -> bytes:
    """Build the font that Word and LibreOffice write.

    Its codes are numbers of pictures in the font, not letters. Only a
    `/ToUnicode` table says which letters they show.

    Args:
        letter_table_entry: The entry with the table.
        first_part_number: The number of the object from `build_font_part`.

    Returns:
        The object, ready to be written into a PDF.
    """
    return (
        b"<</Type/Font/Subtype/Type0/BaseFont/ABCDEF+Invented/Encoding/Identity-H"
        b"/DescendantFonts[%d 0 R]%s>>" % (first_part_number, letter_table_entry)
    )


def build_font_part() -> bytes:
    """Build the inner part of the font with two bytes for each code.

    Returns:
        The object, ready to be written into a PDF.
    """
    return (
        b"<</Type/Font/Subtype/CIDFontType2/BaseFont/ABCDEF+Invented/DW 500"
        b"/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>>>"
    )


def build_letter_table(texts_by_code: Mapping[int, str]) -> bytes:
    """Build a `/ToUnicode` table.

    Args:
        texts_by_code: The text that each code shows, at most 100 codes.

    Returns:
        The content of the table.
    """
    rows = b"".join(
        b"<%04x> <%s>\n" % (code, text.encode("utf-16-be").hex().encode())
        for code, text in texts_by_code.items()
    )
    return (
        b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        b"1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n"
        b"%d beginbfchar\n%sendbfchar\nendcmap\nend\nend\n" % (len(texts_by_code), rows)
    )
