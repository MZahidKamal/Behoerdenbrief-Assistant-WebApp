"""Reads the text of each page of a PDF (RAG §4 step 2, MEMORY D-079).

pypdf reads the text, but where it finds a problem it leaves the text out and
goes on: a font that it cannot read, a form with an error, a stream that is cut
off. For us a lost rule is worse than a source that fails, so here every such
problem is an error for the whole file. No page is skipped, and no part of a
document is ever returned.

A small PDF can cause a huge work, for example with 90 pages that all share one
large content. So one budget counts the work of the whole file: the unpacked
bytes each time they are read, the characters of the result, the forms and the
time. The time is checked at every step inside a page, because nobody can stop
a thread from outside.

The function is plain and synchronous, and its caller uses a thread. The file
must have passed `count_pages_of_allowed_pdf` and the malware scan before.
"""

import re
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from pypdf import apply_configuration
from pypdf._codecs import charset_encoding
from pypdf._text_extraction._text_extractor import TextExtraction
from pypdf.errors import LimitReachedError, PdfReadError
from pypdf.filters import ASCII85Decode
from pypdf.generic import (
    ArrayObject,
    ContentStream,
    DecodedStreamObject,
    DictionaryObject,
    EncodedStreamObject,
    NameObject,
    NullObject,
    PdfObject,
    StreamObject,
)
from pypdf.generic._font import Font

from app.core.pdf_checks import (
    MAX_PDF_OBJECTS,
    MAX_PDF_PAGE_TREE_ENTRIES,
    MAX_PDF_READ_BYTES,
    MAX_PDF_READING_STEPS,
    LimitedPdfReader,
    PdfWorkBudget,
)
from app.core.request_size_limit import BYTES_PER_MEGABYTE

# The limits for one file. The numbers and how they were measured: MEMORY D-079.
MAX_EXTRACTION_SECONDS: Final = 20.0
MAX_EXTRACTED_CHARACTERS: Final = 5_000_000
MAX_UNPACKED_CONTENT_BYTES: Final = 100 * BYTES_PER_MEGABYTE
MAX_UNPACKED_STREAM_BYTES: Final = 20 * BYTES_PER_MEGABYTE
MAX_CONTENT_STREAM_TOKENS: Final = 2_000_000
MAX_FORMS: Final = 10_000
MAX_FORM_DEPTH: Final = 20

# Content without one of these operators shows no text and no form. Large
# drawings are not read any further then. The letters can also stand in
# another place; that only means that the content is read.
_TEXT_OPERATOR: Final = re.compile(rb"T[jJ]|Do|['\"]")

# Encodings with two bytes whose codes are letters of Unicode.
_LETTER_ENCODING: Final = re.compile(r"/Uni\w+-(?:UTF16|UCS2)-[HV]\Z")

_FLATE: Final = "/FlateDecode"
_ASCII85: Final = "/ASCII85Decode"


class PdfTextError(Exception):
    """The base of both errors. No text of an error holds content of the file."""


class PdfHasNoTextError(PdfTextError):
    """No page has a text layer, for example in a scan (`no_text_layer`)."""


class PdfNotReadableError(PdfTextError):
    """The text cannot be read completely and safely.

    The PDF is encrypted, damaged or too complex, or it has text without saying
    which letters it shows. The same file fails again.
    """


@dataclass(slots=True)
class _ExtractionBudget(PdfWorkBudget):
    characters: int
    forms: int
    end_time: float

    def use_characters(self, count: int) -> None:
        self.characters -= count
        self.check()

    def use_form(self) -> None:
        self.forms -= 1
        self.check()

    def check(self) -> None:
        PdfWorkBudget.check(self)
        if self.characters < 0 or self.forms < 0 or time.monotonic() > self.end_time:
            raise LimitReachedError("The PDF needs too much work.")


@dataclass(frozen=True, kw_only=True)
class _KnownFont:
    font: Font
    # Keeps the object alive, because its `id` is the key of the cache.
    dictionary: DictionaryObject
    # The longest text that one character code can show.
    longest_text: int
    # Whether the PDF says which letters a character code shows.
    is_readable: Callable[[str], bool]


class _LimitedContentStream(ContentStream):
    """The content of a page that checks the time at every token."""

    def __init__(
        self, content: bytes, reader: LimitedPdfReader, budget: PdfWorkBudget
    ) -> None:
        super().__init__(None, reader, "bytes")
        self._budget = budget
        self.set_data(content)

    def _check_limits(self, **limits: Any) -> int | None:  # type: ignore[override]
        self._budget.check()
        return super()._check_limits(**limits)


class _LimitedTextExtraction(TextExtraction):
    """The text reader of pypdf, with our budget and without guessed letters.

    Every shown text goes through `_handle_tj_operation`, also the text of the
    operators `TJ`, `'` and `"`.
    """

    def __init__(self, budget: _ExtractionBudget) -> None:
        super().__init__()
        self._budget = budget
        self._known_fonts: dict[int, _KnownFont] = {}

    def add_font(self, name: str, known_font: _KnownFont) -> None:
        self.font_resources[name] = known_font.dictionary
        self.fonts[name] = known_font.font
        self._known_fonts[id(known_font.font)] = known_font

    def add_form_text(self, text: str) -> None:
        self.output += self.text
        self.text = ""
        for part in (text, ""):
            if self.output and not self.output.endswith("\n"):
                self.output += "\n"
            self.output += part

    def _handle_tj_operation(self, operands: list[Any]) -> float:
        # A `str` is only the space that pypdf adds for a gap between words.
        if operands and isinstance(operands[0], bytes) and operands[0]:
            self._check_string(operands[0])
        length = len(self.output) + len(self.text)
        str_widths = super()._handle_tj_operation(operands)
        self._budget.use_characters(len(self.output) + len(self.text) - length)
        return str_widths

    def _check_string(self, string: bytes) -> None:
        known_font = self._known_fonts.get(id(self.font))
        if known_font is None:
            raise PdfReadError("A text of the PDF has no font.")
        # Before the text is built, because one code can become 256 characters.
        if len(string) * known_font.longest_text > self._budget.characters:
            raise LimitReachedError("The PDF has too much text.")
        if not all(map(known_font.is_readable, set(known_font.font.decode(string)))):
            raise PdfReadError("A font does not say which letters it shows.")


class _PdfTextReader:
    """Reads the pages of one PDF."""

    def __init__(self, reader: LimitedPdfReader, budget: _ExtractionBudget) -> None:
        self._reader = reader
        self._budget = budget
        # Most pages use the same fonts, and reading a font is slow.
        self._known_fonts: dict[int, _KnownFont] = {}

    def read_pages(self) -> list[str]:
        pages = []
        for page in self._reader.pages:
            self._budget.check()
            resources = _resolve(page.get_inherited("/Resources", NullObject()))
            content = self._unpack_page_content(_resolve(page.get("/Contents")))
            pages.append(self._read_content(content, resources, open_forms=()))
        return pages

    def _unpack_page_content(self, contents: PdfObject) -> bytes:
        # The content of a page can be cut into parts, at any place between two
        # words. Together they are one text.
        parts = contents if isinstance(contents, ArrayObject) else [contents]
        streams = [_resolve(part) for part in parts]
        return b"\n".join(
            self._unpack(stream)
            for stream in streams
            if not isinstance(stream, NullObject)
        )

    def _read_content(
        self, content: bytes, resources: PdfObject, *, open_forms: tuple[int, ...]
    ) -> str:
        if _TEXT_OPERATOR.search(content) is None:
            return ""
        extraction = _LimitedTextExtraction(self._budget)
        stream = _LimitedContentStream(content, self._reader, self._budget)
        for operands, operator in stream.operations:
            self._budget.check()
            if operator == b"Do":
                form = _find_resource(resources, "/XObject", operands[0])
                extraction.add_form_text(self._read_form(form, resources, open_forms))
                continue
            if operator == b"Tf" and operands[0] not in extraction.fonts:
                font_dictionary = _find_resource(resources, "/Font", operands[0])
                extraction.add_font(operands[0], self._read_font(font_dictionary))
            extraction.process_operation(operator, operands)
        return extraction.output + extraction.text

    def _read_form(
        self, form: DictionaryObject, resources: PdfObject, open_forms: tuple[int, ...]
    ) -> str:
        # A form is a part of a page that can be used again. An image is the
        # other kind of object here, and it has no text.
        if form.get("/Subtype") == "/Image":
            return ""
        if id(form) in open_forms or len(open_forms) >= MAX_FORM_DEPTH:
            raise PdfReadError("The forms of the PDF have no end.")
        self._budget.use_form()
        # Old programs let a form use the fonts of its page.
        form_resources = _resolve(form.get("/Resources"))
        if isinstance(form_resources, NullObject):
            form_resources = resources
        return self._read_content(
            self._unpack(form), form_resources, open_forms=(*open_forms, id(form))
        )

    def _read_font(self, dictionary: DictionaryObject) -> _KnownFont:
        known_font = self._known_fonts.get(id(dictionary))
        if known_font is None:
            # pypdf unpacks these streams while it reads the font. Unpacked
            # here before, they follow our limits.
            streams = [
                stream
                for stream in _list_streams_of_font(dictionary)
                if isinstance(stream, EncodedStreamObject)
            ]
            for stream in streams:
                stream.decoded_self = DecodedStreamObject()
                stream.decoded_self.set_data(self._unpack(stream))
            font = Font.from_font_resource(dictionary)
            for stream in streams:
                stream.decoded_self = None
            self._budget.check()
            known_font = _describe_font(font, dictionary)
            self._known_fonts[id(dictionary)] = known_font
        return known_font

    def _unpack(self, stream: PdfObject) -> bytes:
        # Real PDFs pack their pages with Flate. Some programs write the result
        # as text (ASCII85). The other filters are for pictures or very old.
        if not isinstance(stream, StreamObject):
            raise PdfReadError("A part of a page is no stream.")
        filters = _resolve(stream.get("/Filter"))
        names = [
            str(_resolve(name))
            for name in (filters if isinstance(filters, ArrayObject) else [filters])
            if not isinstance(name, NullObject)
        ]
        if names not in ([], [_FLATE], [_ASCII85, _FLATE]) or _has_predictor(stream):
            raise PdfReadError("A part of a page has an unusual filter.")

        content: bytes = stream._data  # noqa: SLF001
        if _ASCII85 in names:
            content = ASCII85Decode.decode(content)
            self._budget.use_unpacked_bytes(len(content))
        if _FLATE in names:
            content = self._inflate(content)
        self._budget.use_unpacked_bytes(len(content))
        return content

    def _inflate(self, packed_content: bytes) -> bytes:
        limit = min(MAX_UNPACKED_STREAM_BYTES, self._budget.unpacked_bytes)
        decompressor = zlib.decompressobj()
        content = decompressor.decompress(packed_content, max_length=limit + 1)
        if len(content) > limit:
            raise LimitReachedError("The PDF has too much content.")
        # pypdf would return the first half of a stream that is cut off.
        if not decompressor.eof:
            raise PdfReadError("A part of a page is cut off.")
        return content


def extract_pdf_pages(file_content: bytes) -> list[str]:
    """Read the text of each page.

    Args:
        file_content: The bytes of the PDF.

    Returns:
        One text for each page in its order, for `clean_pages`. A page without
        text, for example with only a picture, is an empty string.

    Raises:
        PdfHasNoTextError: No page has text. The admin can add the content as a
            text block instead.
        PdfNotReadableError: The file is encrypted, damaged or too complex, or
            a part of its text cannot be read. Nothing of it is returned.
    """
    pages = _read_all_pages(file_content)

    # Raised here and not in the `except` block: so the error of pypdf, which
    # can repeat content of the file, is not attached to it.
    if pages is None:
        raise PdfNotReadableError("The text of the PDF cannot be read.")
    if not any(page.strip() for page in pages):
        raise PdfHasNoTextError("The PDF has no text layer.")
    return pages


def _read_all_pages(file_content: bytes) -> list[str] | None:
    budget = _ExtractionBudget(
        reading_steps=MAX_PDF_READING_STEPS,
        read_bytes=MAX_PDF_READ_BYTES,
        unpacked_bytes=MAX_UNPACKED_CONTENT_BYTES,
        characters=MAX_EXTRACTED_CHARACTERS,
        forms=MAX_FORMS,
        end_time=time.monotonic() + MAX_EXTRACTION_SECONDS,
    )
    limits = apply_configuration(
        maximum_declared_stream_length=MAX_PDF_READ_BYTES,
        zlib_maximum_output_length=MAX_UNPACKED_STREAM_BYTES,
        zlib_maximum_recovery_input_length=0,
        ascii85_maximum_output_length=MAX_UNPACKED_STREAM_BYTES,
        stream_filters_maximum_length=1,
        stream_parsing_work_maximum_count=MAX_CONTENT_STREAM_TOKENS,
        page_tree_maximum_entries=MAX_PDF_PAGE_TREE_ENTRIES,
        page_tree_maximum_page_entries=MAX_PDF_OBJECTS,
        jbig2dec_binary=None,
    )

    # As in `pdf_checks`: a hostile file can cause any error in pypdf, and all
    # of them mean that we cannot read the file.
    try:
        with limits:
            pages = _PdfTextReader(
                LimitedPdfReader(file_content, budget), budget
            ).read_pages()
        # pypdf catches some errors itself, so look at the budget again.
        budget.check()
    except Exception:
        return None
    return pages


def _resolve(value: Any) -> PdfObject:
    # Follows a reference. A missing value is the same as an empty one.
    if value is None:
        return NullObject()
    resolved_value = value.get_object()
    return NullObject() if resolved_value is None else resolved_value


def _find_resource(resources: PdfObject, kind: str, name: object) -> DictionaryObject:
    found: PdfObject = resources
    for key in (kind, name):
        if not isinstance(found, DictionaryObject):
            break
        found = _resolve(found.get(key))
    else:
        if isinstance(found, DictionaryObject):
            return found
    raise PdfReadError("A page of the PDF uses something that is missing.")


def _has_predictor(stream: StreamObject) -> bool:
    # A predictor changes the bytes after the unpacking. It is for pictures.
    parameters = _resolve(stream.get("/DecodeParms"))
    items = parameters if isinstance(parameters, ArrayObject) else [parameters]
    return any(
        isinstance(item, DictionaryObject) and item.get("/Predictor", 1) != 1
        for item in map(_resolve, items)
    )


def _list_streams_of_font(dictionary: DictionaryObject) -> list[PdfObject]:
    streams = [_resolve(dictionary.get("/ToUnicode"))]
    # pypdf reads the letters from the font file only when the PDF names no
    # known list of letters.
    encoding = _resolve(dictionary.get("/Encoding"))
    has_known_letters = isinstance(encoding, NameObject) or (
        isinstance(encoding, DictionaryObject) and "/BaseEncoding" in encoding
    )
    descriptor = _resolve(dictionary.get("/FontDescriptor"))
    if not has_known_letters and isinstance(descriptor, DictionaryObject):
        streams.append(_resolve(descriptor.get("/FontFile")))
    return streams


def _describe_font(font: Font, dictionary: DictionaryObject) -> _KnownFont:
    letters = font.character_map
    texts = [*letters.values()]
    own_letters: set[str] = set()
    if isinstance(font.encoding, dict):
        texts += font.encoding.values()
        # One byte is one code. A name such as "/g23" is the number of a
        # picture in the font, and a zero stands for "no letter".
        if _has_known_letter_names(dictionary):
            own_letters = {
                chr(code)
                for code, text in font.encoding.items()
                if text not in ("", "\x00") and not (len(text) > 1 and text[0] == "/")
            }

    # Two bytes are one code. It is the number of a picture in the font, when
    # the name of the encoding does not say that it is a letter already.
    encoding_name = str(_resolve(dictionary.get("/Encoding")))
    is_letter_code = font.encoding == "utf-16-be" and (
        _LETTER_ENCODING.match(encoding_name) is not None
    )
    return _KnownFont(
        font=font,
        dictionary=dictionary,
        longest_text=max(map(len, texts), default=1) or 1,
        is_readable=lambda code: (
            is_letter_code or code in letters or code in own_letters
        ),
    )


def _has_known_letter_names(dictionary: DictionaryObject) -> bool:
    # The letters of a Type3 font are drawings, and their names are free: TeX
    # calls them "/a65", and pypdf would show a picture of the Dingbats font.
    if dictionary.get("/Subtype") not in ("/Type1", "/MMType1", "/TrueType"):
        return False
    # For an unknown name pypdf would guess the letters.
    encoding = _resolve(dictionary.get("/Encoding"))
    if isinstance(encoding, DictionaryObject):
        encoding = _resolve(encoding.get("/BaseEncoding"))
    return isinstance(encoding, NullObject) or str(encoding) in charset_encoding
