"""Check an uploaded PDF for dangerous parts and count its pages (SECURITY §8).

A PDF can do more than show pages: it can run JavaScript, start a program,
carry other files or ask for input. An official letter needs none of that, so
such a PDF is refused. A dangerous part can hide anywhere, so every object of
the file is checked and not only the usual places.

A PDF can also be built to keep the reader busy for hours or to fill the
memory. The API runs this check in a thread, and nobody can stop a thread from
outside. So the work itself has limits: the number of objects, the reading
steps and the unpacked bytes. pypdf has limits for one stream or one list, but
not for the whole file, so the budget here is our own.

The function is plain and synchronous: no database, no storage, no settings.
It never runs content of the PDF and never unpacks the content of a page.
"""

import re
from collections.abc import Iterator, Set
from dataclasses import dataclass
from io import BytesIO
from typing import Final

from pypdf import PdfReader, apply_configuration
from pypdf.errors import LimitReachedError, PdfReadError
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    EncodedStreamObject,
    IndirectObject,
    NameObject,
    NullObject,
    NumberObject,
    PdfObject,
    StreamObject,
    read_object,
)

from app.core.request_size_limit import BYTES_PER_MEGABYTE

# The limits for one file. The numbers and how they were measured: MEMORY D-213.
MAX_PDF_OBJECTS: Final = 100_000
MAX_PDF_READING_STEPS: Final = 5_000_000
MAX_PDF_READ_BYTES: Final = 40 * BYTES_PER_MEGABYTE
MAX_PDF_UNPACKED_BYTES: Final = 20 * BYTES_PER_MEGABYTE
MAX_PDF_PAGE_TREE_ENTRIES: Final = 10_000

# A key that only exists in a PDF with JavaScript, other files, an XFA form or
# rich media.
_REFUSED_KEYS: Final = (
    "/JS",
    "/JavaScript",
    "/EmbeddedFiles",
    "/EF",
    "/XFA",
    "/RichMediaContent",
    "/RichMediaSettings",
)

# What an action does (`/S`), and what an object or an annotation is.
_REFUSED_NAMES_BY_KEY: Final = {
    "/S": frozenset(
        {
            "/JavaScript",
            "/Launch",
            "/RichMediaExecute",
            "/Rendition",
            "/Movie",
            "/Sound",
        }
    ),
    "/Type": frozenset({"/EmbeddedFile"}),
    "/Subtype": frozenset(
        {"/FileAttachment", "/RichMedia", "/Screen", "/Movie", "/Sound", "/3D"}
    ),
}

# The type of a form field. Offices send signed letters, so a signature field
# is allowed. A person can fill in or click every other field.
_FIELD_TYPE_KEY: Final = "/FT"
_SIGNATURE_FIELD_TYPE: Final = "/Sig"

# The start of an object, such as `12 0 obj`. The `++` never goes back, so the
# search stays fast in a file that has only digits.
_OBJECT_START: Final = re.compile(
    rb"(?<![0-9])([0-9]++)[\x00\t\n\f\r ]++([0-9]++)[\x00\t\n\f\r ]++obj"
)

# The number and the generation of an object. Together they are its name.
type _ObjectKey = tuple[int, int]


class PdfNotAllowedError(Exception):
    """The PDF is encrypted, damaged, too complex, or has a refused part.

    The text never says more, because an error of pypdf can repeat content of
    the file (SECURITY §15).
    """


@dataclass(slots=True)
class PdfWorkBudget:
    """What is left of the work that one file may cause.

    A budget that is used up stays used up. pypdf catches some errors itself,
    so whoever works with a file calls `check` once more at the end.
    """

    reading_steps: int
    read_bytes: int
    unpacked_bytes: int

    def use_reading_step(self, byte_count: int) -> None:
        """Count one reading step and the bytes that it read."""
        self.reading_steps -= 1
        self.read_bytes -= byte_count
        self.check()

    def use_unpacked_bytes(self, byte_count: int) -> None:
        """Count unpacked bytes, each time they are unpacked."""
        self.unpacked_bytes -= byte_count
        self.check()

    def check(self) -> None:
        """Stop the work when a part of the budget is used up."""
        if self.reading_steps < 0 or self.read_bytes < 0 or self.unpacked_bytes < 0:
            raise LimitReachedError("The PDF needs too much work.")


class _LimitedStream(BytesIO):
    """Bytes in memory that stop when the budget is used up.

    pypdf reads every token with `read`, so this one place limits its time and
    the number of objects that it can create.
    """

    def __init__(self, content: bytes, budget: PdfWorkBudget) -> None:
        super().__init__(content)
        self._budget = budget

    def read(self, size: int | None = -1, /) -> bytes:
        content = super().read(size)
        self._budget.use_reading_step(len(content))
        return content


class LimitedPdfReader(PdfReader):
    """The strict reader of pypdf, without repairs and with our budget.

    It replaces private methods of pypdf, so the version of pypdf is fixed in
    `pyproject.toml`. The tests fail when an update moves one of them.
    """

    def __init__(self, file_content: bytes, budget: PdfWorkBudget) -> None:
        self._budget = budget
        self._finished_table_count = 0
        self._unfinished_table_count = 0
        self._recovered_keys: set[_ObjectKey] = set()
        super().__init__(
            _LimitedStream(file_content, budget),
            strict=True,
            root_object_recovery_limit=0,
            xref_stream_maximum_entries=MAX_PDF_OBJECTS,
        )

        # pypdf goes on when an older table of the file is broken. Then we do
        # not know all objects, so we stop.
        if self._unfinished_table_count > 0:
            raise PdfReadError("A table of the PDF cannot be read.")

    def list_object_references(self) -> list[IndirectObject]:
        """List every object in the tables of the file, used or not."""
        references = [
            IndirectObject(object_number, generation, self)
            for generation, offsets in self.xref.items()
            for object_number in offsets
        ]
        references += [
            IndirectObject(object_number, 0, self) for object_number in self.xref_objStm
        ]
        return references

    def read_lost_objects(
        self, listed_keys: Set[_ObjectKey]
    ) -> Iterator[PdfObject | None]:
        """Read every object that is in the file but in no table.

        Args:
            listed_keys: The objects that are in a table.

        Yields:
            Each lost object, in every version that is in the file.
        """
        found_keys = listed_keys - self._recovered_keys
        self.stream.seek(0)
        matches = _OBJECT_START.finditer(self.stream.read())
        for match_count, match in enumerate(matches, start=1):
            if match_count > MAX_PDF_OBJECTS:
                raise LimitReachedError("The PDF has too many objects.")
            if (int(match[1]), int(match[2])) in found_keys:
                continue
            self.stream.seek(match.start())
            self.read_object_header(self.stream)
            yield read_object(self.stream, self)

    def _get_object_recovery_offset(self, idnum: int, generation: int) -> int | None:
        # pypdf adds a lost object to its table when something asks for it. It
        # takes the first version in the file, so remember to check all of them.
        self._recovered_keys.add((idnum, generation))
        return super()._get_object_recovery_offset(idnum, generation)

    def _handle_encryption(self, password: str | bytes | None) -> None:
        # pypdf would try an empty password here. We refuse every encrypted
        # PDF, so no key is tried at all.
        raise PdfReadError("The PDF is encrypted.")

    def _rebuild_xref_table(self, stream: BytesIO) -> None:  # type: ignore[override]
        # pypdf would guess the objects of a damaged file.
        raise PdfReadError("The PDF is damaged.")

    def _read_xref_other_error(  # type: ignore[override]
        self, stream: BytesIO, startxref: int
    ) -> int | None:
        # Some programs write `/Prev 0` when there is no older table.
        if startxref == 0:
            return None
        return super()._read_xref_other_error(stream, startxref)

    def _try_read_xref_stm(  # type: ignore[override]
        self, stream: BytesIO, xref_stm: int
    ) -> None:
        # pypdf goes on when the address of this extra table is wrong.
        earlier_count = self._finished_table_count
        super()._try_read_xref_stm(stream, xref_stm)
        if self._finished_table_count == earlier_count:
            raise PdfReadError("An extra table of the PDF cannot be read.")

    def _read_pdf15_xref_stream(  # type: ignore[override]
        self, stream: BytesIO
    ) -> StreamObject:
        self._unfinished_table_count += 1

        # pypdf unpacks the table without a limit for all tables together. So
        # we unpack it first and count the bytes.
        start = stream.tell()
        stream.seek(-1, 1)
        object_number, generation = self.read_object_header(stream)
        self._unpack(read_object(stream, self))
        stream.seek(start)
        xref_stream = super()._read_pdf15_xref_stream(stream)

        # A later save can use the number of this table again, for its own table
        # or for any other object. pypdf keeps the table in its cache and would
        # return it for that number, so the new object stays unseen. So we take
        # the table out of the cache.
        self.resolved_objects.pop((generation, object_number), None)

        self._unfinished_table_count -= 1
        self._finished_table_count += 1
        return xref_stream

    def _get_object_from_stream(self, indirect_reference: IndirectObject) -> PdfObject:
        # An object stream is a packed list of objects. pypdf lets the objects
        # overlap, and then the work grows with the square of the size. Here
        # every object ends where the next one starts.
        stream_number, _ = self.xref_objStm[indirect_reference.idnum]
        if stream_number in self.xref_objStm:
            raise PdfReadError("An object stream is inside an object stream.")
        object_stream = self.get_object(IndirectObject(stream_number, 0, self))
        if not isinstance(object_stream, StreamObject) or not _has_name(
            object_stream, "/Type", {"/ObjStm"}
        ):
            raise PdfReadError("The object stream is missing.")

        # The stream starts with pairs of numbers: object number and offset.
        content = self._unpack(object_stream)
        first_offset = _read_number(object_stream, "/First")
        numbers = [int(number) for number in content[:first_offset].split()]
        object_count = _read_number(object_stream, "/N")
        if object_count < 0 or len(numbers) != 2 * object_count:
            raise PdfReadError("The list of the object stream is wrong.")
        object_numbers = numbers[::2]
        offsets = [first_offset + offset for offset in numbers[1::2]]
        ends = [*offsets[1:], len(content)]

        # Only the table says which stream has the valid version of an object.
        for object_number, start, end in zip(
            object_numbers, offsets, ends, strict=True
        ):
            if not first_offset <= start < end:
                raise PdfReadError("The objects of the object stream overlap.")
            table_entry = self.xref_objStm.get(object_number)
            if table_entry is not None and table_entry[0] == stream_number:
                packed_object = _LimitedStream(content[start:end], self._budget)
                self.cache_indirect_object(
                    0, object_number, read_object(packed_object, self)
                )

        found_object = self.resolved_objects.get((0, indirect_reference.idnum))
        if found_object is None:
            raise PdfReadError("The object is not in its object stream.")
        return found_object

    def _unpack(self, stream_object: PdfObject | None) -> bytes:
        # Only the usual packing is allowed for the inner parts of a PDF. The
        # other filters of pypdf are slow, and no known program uses them here.
        if not isinstance(stream_object, StreamObject):
            raise PdfReadError("The packed part is no stream.")
        filters = stream_object.get("/Filter", NullObject()).get_object()
        if isinstance(filters, ArrayObject) and len(filters) == 1:
            filters = filters[0].get_object()
        if not isinstance(filters, NullObject) and filters != "/FlateDecode":
            raise PdfReadError("The packed part has an unusual filter.")

        content = stream_object.get_data()
        self._budget.use_unpacked_bytes(len(content))

        # pypdf keeps a second copy. We do not need it.
        if isinstance(stream_object, EncodedStreamObject):
            stream_object.decoded_self = None
        return content


def count_pages_of_allowed_pdf(file_content: bytes) -> int:
    """Refuse a PDF with a dangerous part and count the pages of a good one.

    Args:
        file_content: The bytes of the PDF.

    Returns:
        The number of pages, at least 1.

    Raises:
        PdfNotAllowedError: The PDF is encrypted (also with an empty password),
            damaged or too complex, it has no page, or it has JavaScript, a
            launch action, other files, rich media, an XFA form or a form field
            that is no signature.
    """
    page_count = _check_and_count_pages(file_content)

    # Raised here and not in the `except` block: so the error of pypdf, which
    # can repeat content of the file, is not attached to it.
    if page_count is None or page_count < 1:
        raise PdfNotAllowedError("The PDF is not allowed.")
    return page_count


def _check_and_count_pages(file_content: bytes) -> int | None:
    budget = PdfWorkBudget(
        reading_steps=MAX_PDF_READING_STEPS,
        read_bytes=MAX_PDF_READ_BYTES,
        unpacked_bytes=MAX_PDF_UNPACKED_BYTES,
    )
    limits = apply_configuration(
        maximum_declared_stream_length=MAX_PDF_READ_BYTES,
        zlib_maximum_output_length=MAX_PDF_UNPACKED_BYTES,
        # No slow repair of damaged packed data.
        zlib_maximum_recovery_input_length=0,
        stream_filters_maximum_length=1,
        page_tree_maximum_entries=MAX_PDF_PAGE_TREE_ENTRIES,
        page_tree_maximum_page_entries=MAX_PDF_OBJECTS,
        # pypdf would start this outside program for some images.
        jbig2dec_binary=None,
    )

    # A damaged or hostile file can cause any error in pypdf: a wrong type, a
    # too deep recursion, too little memory. All of them mean the same for us:
    # we cannot read the file safely. So this is one of the few places that
    # catch every `Exception`.
    try:
        with limits:
            reader = LimitedPdfReader(file_content, budget)
            _check_all_objects(reader)
            page_count = len(reader.pages)
        # pypdf catches some errors itself, so look at the budget again.
        budget.check()
    except Exception:
        return None
    return page_count


def _check_all_objects(reader: LimitedPdfReader) -> None:
    references = reader.list_object_references()
    if len(references) > MAX_PDF_OBJECTS:
        raise LimitReachedError("The PDF has too many objects.")

    _check_object(reader.trailer)
    for reference in references:
        _check_object(reader.get_object(reference))

    # A file that was saved again can still hold an object that is in no table
    # any more. Most viewers never use it, but some search the whole file for
    # it. So a lost object follows the same rules.
    listed_keys = {(reference.idnum, reference.generation) for reference in references}
    for lost_object in reader.read_lost_objects(listed_keys):
        # A name alone, such as `/JavaScript`, only has a meaning at the place
        # that uses it. No known program writes this.
        if isinstance(lost_object, NameObject):
            raise PdfReadError("A name of the PDF is in no table.")
        _check_object(lost_object)


def _check_object(pdf_object: PdfObject | None) -> None:
    # A list instead of recursion, so a deep object is no problem. A reference
    # is not followed, because every object of the file gets its own turn.
    open_objects = [pdf_object]
    while open_objects:
        current_object = open_objects.pop()
        if isinstance(current_object, DictionaryObject):
            _check_dictionary(current_object)
            open_objects.extend(current_object.values())
        elif isinstance(current_object, ArrayObject):
            open_objects.extend(current_object)


def _check_dictionary(dictionary: DictionaryObject) -> None:
    for key in _REFUSED_KEYS:
        if _has_value(dictionary, key):
            raise PdfReadError("The PDF has a refused part.")

    for key, refused_names in _REFUSED_NAMES_BY_KEY.items():
        if _has_name(dictionary, key, refused_names):
            raise PdfReadError("The PDF has a refused part.")

    if _has_value(dictionary, _FIELD_TYPE_KEY) and not _has_name(
        dictionary, _FIELD_TYPE_KEY, {_SIGNATURE_FIELD_TYPE}
    ):
        raise PdfReadError("The PDF has a form that a person can fill in.")


def _has_value(dictionary: DictionaryObject, key: str) -> bool:
    # An empty value (`null`) means the same as a missing key.
    return key in dictionary and not isinstance(dictionary[key], NullObject)


def _has_name(dictionary: DictionaryObject, key: str, names: Set[str]) -> bool:
    # `dictionary[key]` follows a reference, so a name cannot hide behind one.
    if key not in dictionary:
        return False
    name = dictionary[key]
    return isinstance(name, NameObject) and name in names


def _read_number(dictionary: DictionaryObject, key: str) -> int:
    number = dictionary[key]
    if not isinstance(number, NumberObject):
        raise PdfReadError("A number is missing.")
    return int(number)
