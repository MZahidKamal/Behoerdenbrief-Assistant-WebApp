"""Build small PDFs by hand, so a test can put any part at any place.

A PDF is a list of numbered objects and a table that says where each object
starts. All content is invented (SECURITY §16a).
"""

import zlib
from collections.abc import Mapping

CATALOG_NUMBER = 1
PAGE_TREE_NUMBER = 2
FIRST_PAGE_NUMBER = 3

# Tests can use every number from here on for their own objects.
FIRST_FREE_NUMBER = 100


def build_pdf_objects(
    *,
    page_count: int = 1,
    catalog_entries: bytes = b"",
    page_entries: bytes = b"",
    more_objects: Mapping[int, bytes] | None = None,
) -> dict[int, bytes]:
    """Build the objects of a normal PDF, with extra parts of the test.

    Args:
        page_count: The number of empty pages.
        catalog_entries: More entries for the main object of the document.
        page_entries: More entries for every page.
        more_objects: More objects, by their number.

    Returns:
        The content of each object, by its number.
    """
    page_numbers = range(FIRST_PAGE_NUMBER, FIRST_PAGE_NUMBER + page_count)
    kids = b" ".join(b"%d 0 R" % number for number in page_numbers)
    page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]%s>>" % page_entries
    return {
        CATALOG_NUMBER: b"<</Type/Catalog/Pages 2 0 R%s>>" % catalog_entries,
        PAGE_TREE_NUMBER: b"<</Type/Pages/Count %d/Kids[%s]>>" % (page_count, kids),
        **dict.fromkeys(page_numbers, page),
        **(more_objects or {}),
    }


def write_pdf(objects: Mapping[int, bytes], *, trailer_entries: bytes = b"") -> bytes:
    """Write the objects one after the other, with a table in plain text.

    Args:
        objects: The content of each object, by its number.
        trailer_entries: More entries for the last part of the file.

    Returns:
        The bytes of the PDF.
    """
    content, offsets = _write_objects(objects)
    table_start = len(content)
    size = max(objects) + 1
    content += b"xref\n0 %d\n" % size
    for number in range(size):
        if number in offsets:
            content += b"%010d 00000 n \n" % offsets[number]
        else:
            content += b"0000000000 65535 f \n"
    content += b"trailer\n<</Size %d/Root 1 0 R%s>>\n" % (size, trailer_entries)
    content += b"startxref\n%d\n%%%%EOF\n" % table_start
    return bytes(content)


def write_packed_pdf(objects: Mapping[int, bytes]) -> bytes:
    """Write all objects into one compressed object stream.

    So no object can be found in the plain bytes of the file.

    Args:
        objects: The content of each object, by its number.

    Returns:
        The bytes of the PDF.
    """
    stream_number = max(objects) + 1
    object_stream = build_object_stream(objects)
    return write_pdf_with_object_streams(
        {stream_number: object_stream}, dict.fromkeys(objects, stream_number)
    )


def write_pdf_with_object_streams(
    plain_objects: Mapping[int, bytes], stream_numbers: Mapping[int, int]
) -> bytes:
    """Write a PDF whose table is a compressed stream.

    Args:
        plain_objects: The objects outside of object streams, by their number.
        stream_numbers: The objects inside of object streams: the number of the
            object and the number of its stream.

    Returns:
        The bytes of the PDF.
    """
    content, offsets = _write_objects(plain_objects)
    table_number = max([*plain_objects, *stream_numbers]) + 1
    offsets[table_number] = table_start = len(content)

    # One row per object: a kind (0 free, 1 plain, 2 in a stream), then the
    # offset or the number of the stream, then the place in the stream.
    rows = bytearray()
    for number in range(table_number + 1):
        if number in offsets:
            rows += b"\x01" + offsets[number].to_bytes(4, "big") + bytes(2)
        elif number in stream_numbers:
            rows += b"\x02" + stream_numbers[number].to_bytes(4, "big") + bytes(2)
        else:
            rows += bytes(7)
    entries = b"/Type/XRef/W[1 4 2]/Root 1 0 R/Size %d" % (table_number + 1)
    table = build_stream(bytes(rows), entries)
    content += b"%d 0 obj\n%s\nendobj\n" % (table_number, table)
    content += b"startxref\n%d\n%%%%EOF\n" % table_start
    return bytes(content)


def build_object_stream(objects: Mapping[int, bytes], entries: bytes = b"") -> bytes:
    """Build an object stream: a packed list of objects.

    Args:
        objects: The content of each object, by its number.
        entries: More entries for the stream.

    Returns:
        The object, ready to be written into a PDF.
    """
    pairs = []
    body = bytearray()
    for number, content in objects.items():
        pairs.append(b"%d %d" % (number, len(body)))
        body += content + b"\n"
    header = b" ".join(pairs) + b" "
    stream_entries = b"/Type/ObjStm/N %d/First %d%s" % (
        len(objects),
        len(header),
        entries,
    )
    return build_stream(header + bytes(body), stream_entries)


def build_stream(content: bytes, entries: bytes = b"") -> bytes:
    """Build a compressed stream.

    Args:
        content: The bytes before the compression.
        entries: The entries that say what the stream is.

    Returns:
        The object, ready to be written into a PDF.
    """
    packed_content = zlib.compress(content)
    return b"<<%s/Filter/FlateDecode/Length %d>>\nstream\n%s\nendstream" % (
        entries,
        len(packed_content),
        packed_content,
    )


def build_pdf(page_count: int = 1) -> bytes:
    """Build a normal PDF with empty pages.

    Args:
        page_count: The number of pages.

    Returns:
        The bytes of the PDF.
    """
    return write_pdf(build_pdf_objects(page_count=page_count))


def _write_objects(objects: Mapping[int, bytes]) -> tuple[bytearray, dict[int, int]]:
    content = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for number, object_content in objects.items():
        offsets[number] = len(content)
        content += b"%d 0 obj\n%s\nendobj\n" % (number, object_content)
    return content, offsets
