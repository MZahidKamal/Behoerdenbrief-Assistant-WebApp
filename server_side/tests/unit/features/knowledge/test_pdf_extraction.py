"""Unit tests: the text of each page of a PDF (RAG §4 step 2, MEMORY D-079).

All texts are invented.
"""

import base64
import logging
import time
import zlib
from collections.abc import Callable

import allure
import pytest
from pypdf._text_extraction._text_extractor import TextExtraction

from app.core.config import Settings
from app.core.logging import configure_logging
from app.core.pdf_checks import count_pages_of_allowed_pdf
from app.features.knowledge import pdf_extraction
from app.features.knowledge.pdf_extraction import (
    PdfHasNoTextError,
    PdfNotReadableError,
    PdfTextError,
    extract_pdf_pages,
)
from app.features.knowledge.plain_text_blocks import build_blocks_from_pages
from app.features.knowledge.text_cleaning import clean_pages
from tests.support.logging_state import keep_logging_state
from tests.support.pdf_samples import build_stream
from tests.support.pdf_text_samples import (
    FIRST_CONTENT_NUMBER,
    FIRST_TEST_NUMBER,
    WINDOWS_FONT,
    build_font_part,
    build_letter_table,
    build_page,
    build_text_pdf,
    build_two_byte_font,
    show_lines,
    show_text,
)

pytestmark = [allure.feature("knowledge")]

TEXT_STORY = "RAG §4"
LIMIT_STORY = "SECURITY §8"

FORM_ENTRY = b"/XObject<</X1 %d 0 R>>" % FIRST_TEST_NUMBER
SHOW_FORM = b"q /X1 Do Q\n"


def _build_plain_stream(content: bytes, entries: bytes = b"") -> bytes:
    return b"<<%s/Length %d>>\nstream\n%s\nendstream" % (
        entries,
        len(content),
        content,
    )


def _build_form(content: bytes, entries: bytes = b"") -> bytes:
    return build_stream(content, b"/Type/XObject/Subtype/Form%s" % entries)


def _build_two_byte_pdf(content: bytes, letter_table: bytes | None) -> bytes:
    table_number = FIRST_TEST_NUMBER + 1
    more_objects = {FIRST_TEST_NUMBER: build_font_part()}
    entry = b""
    if letter_table is not None:
        more_objects[table_number] = build_stream(letter_table)
        entry = b"/ToUnicode %d 0 R" % table_number
    return build_text_pdf(
        [content], font=build_two_byte_font(entry), more_objects=more_objects
    )


def _assert_not_readable(file_content: bytes) -> None:
    with pytest.raises(PdfNotReadableError):
        extract_pdf_pages(file_content)


# Text of normal pages.


def test_extract_pdf_pages_gives_one_text_for_each_page() -> None:
    allure.dynamic.story(TEXT_STORY)

    pdf = build_text_pdf(
        [
            show_lines(["Größe § 7: 1.250,50 €", "Straße, Äpfel, Öl, Übung"]),
            None,
            b"",
            # A page with only a drawing.
            b"0 0 100 100 re f",
            show_text("Letzte Seite"),
        ]
    )

    assert extract_pdf_pages(pdf) == [
        "Größe § 7: 1.250,50 €\nStraße, Äpfel, Öl, Übung",
        "",
        "",
        "",
        "Letzte Seite",
    ]
    assert count_pages_of_allowed_pdf(pdf) == 5


def test_extract_pdf_pages_reads_a_font_with_a_letter_table() -> None:
    allure.dynamic.story(TEXT_STORY)

    # The codes say nothing: only the table knows the letters.
    table = build_letter_table({3: "Gr", 4: "ö", 5: "ß", 6: "e ", 7: "§", 8: "€"})
    content = b"BT /F1 10 Tf 50 700 Td <000300040005000600070008> Tj ET"

    assert extract_pdf_pages(_build_two_byte_pdf(content, table)) == ["Größe §€"]


def test_extracted_pages_fit_into_the_next_steps() -> None:
    allure.dynamic.story(TEXT_STORY)

    pdf = build_text_pdf(
        [
            show_lines(["Amt für Hilfe", f"Regel {name} gilt.", f"Seite {number}"])
            for number, name in enumerate(["Eins", "Zwei", "Drei"], start=1)
        ]
    )

    pages = clean_pages(extract_pdf_pages(pdf))

    assert pages == ["Regel Eins gilt.", "Regel Zwei gilt.", "Regel Drei gilt."]
    blocks = build_blocks_from_pages(pages)
    assert [block.page_number for block in blocks] == [1, 2, 3]


LEFT_LINES = ["Der Antrag ist kostenlos.", "Die Frist ist kurz."]
RIGHT_LINES = ["Das Amt prüft alles.", "Danach zahlt es Geld."]


def test_extract_pdf_pages_keeps_two_columns_apart() -> None:
    allure.dynamic.story(TEXT_STORY)

    pdf = build_text_pdf([show_lines(LEFT_LINES) + show_lines(RIGHT_LINES, 320)])

    assert extract_pdf_pages(pdf) == ["\n".join(LEFT_LINES + RIGHT_LINES)]


def test_extract_pdf_pages_keeps_the_amount_in_its_table_row() -> None:
    allure.dynamic.story(TEXT_STORY)

    rows = [("Personen", "Betrag"), ("1", "450 €"), ("3 und mehr", "750 €")]
    pdf = build_text_pdf(
        [
            b"".join(
                show_text(cell, x, 700 - 20 * position)
                for position, row in enumerate(rows)
                for x, cell in zip((50, 250), row, strict=True)
            )
        ]
    )

    assert extract_pdf_pages(pdf) == ["Personen Betrag\n1 450 €\n3 und mehr 750 €"]


@pytest.mark.parametrize(
    ("before", "after"), [(b"", b""), (b"q 0 1 -1 0 595 0 cm ", b"Q")]
)
def test_extract_pdf_pages_reads_rotated_pages(before: bytes, after: bytes) -> None:
    allure.dynamic.story(TEXT_STORY)

    content = before + show_lines(LEFT_LINES, 50, 500) + after
    pdf = build_text_pdf([content], page_entries=b"/Rotate 90")

    assert extract_pdf_pages(pdf) == ["\n".join(LEFT_LINES)]


def test_extract_pdf_pages_reads_every_text_operator() -> None:
    allure.dynamic.story(TEXT_STORY)

    content = (
        b"BT /F1 10 Tf 12 TL 50 700 Td [(Kinder) -20 (geld)] TJ "
        b"(Zeile zwei) ' 0 0 (Zeile drei) \" [] TJ () Tj ET"
    )

    assert extract_pdf_pages(build_text_pdf([content])) == [
        "Kindergeld\nZeile zwei\nZeile drei"
    ]


def test_extract_pdf_pages_joins_the_parts_of_a_page() -> None:
    allure.dynamic.story(TEXT_STORY)

    # The parts are cut in the middle of a text block. `null` is no part.
    parts = {
        FIRST_TEST_NUMBER: build_stream(b"BT /F1 10 Tf 50 700 Td"),
        FIRST_TEST_NUMBER + 1: _build_plain_stream(b"(Eine Regel) Tj ET"),
    }
    page = build_page(b"/Contents[110 0 R null 111 0 R]")
    pdf = build_text_pdf([None], more_objects={**parts, 3: page})

    assert extract_pdf_pages(pdf) == ["Eine Regel"]


# Forms: parts of a page that can be used again.


def test_extract_pdf_pages_reads_the_text_of_forms() -> None:
    allure.dynamic.story(TEXT_STORY)

    # The first form uses the font of its page, the second one its own font.
    inner_form = FIRST_TEST_NUMBER + 1
    pdf = build_text_pdf(
        [show_text("Vorher") + SHOW_FORM + show_text("Nachher", y=600)],
        resource_entries=b"/XObject<</X1 110 0 R/X2 111 0 R>>",
        more_objects={
            FIRST_TEST_NUMBER: _build_form(show_text("Kasten") + b"/X2 Do"),
            inner_form: _build_form(
                show_text("Innen").replace(b"/F1", b"/F9"),
                b"/Resources<</Font<</F9 %s>>>>" % WINDOWS_FONT,
            ),
        },
    )

    assert extract_pdf_pages(pdf)[0].split() == ["Vorher", "Kasten", "Innen", "Nachher"]


def test_extract_pdf_pages_ignores_pictures() -> None:
    allure.dynamic.story(TEXT_STORY)

    # The filter of a picture is no problem, because nobody unpacks it.
    picture = _build_plain_stream(
        b"\xff\xd8", b"/Type/XObject/Subtype/Image/Filter/DCTDecode"
    )
    pdf = build_text_pdf(
        [SHOW_FORM + show_text("Text")],
        resource_entries=FORM_ENTRY,
        more_objects={FIRST_TEST_NUMBER: picture},
    )

    assert extract_pdf_pages(pdf)[0].strip() == "Text"


@pytest.mark.parametrize("depth", [20, 21])
def test_extract_pdf_pages_limits_the_depth_of_forms(depth: int) -> None:
    allure.dynamic.story(LIMIT_STORY)

    numbers = range(FIRST_TEST_NUMBER, FIRST_TEST_NUMBER + depth)
    entries = b"".join(b"/X%d %d 0 R" % (number, number) for number in numbers)
    forms = {number: _build_form(b"/X%d Do" % (number + 1)) for number in numbers}
    forms[numbers[-1]] = _build_form(show_text("Unten"))
    pdf = build_text_pdf(
        [b"/X%d Do" % FIRST_TEST_NUMBER],
        resource_entries=b"/XObject<<%s>>" % entries,
        more_objects=forms,
    )

    if depth > 20:
        _assert_not_readable(pdf)
    else:
        assert extract_pdf_pages(pdf)[0].strip() == "Unten"


# What pypdf would leave out without a word is an error here.


def _build_pdf_with_form(form: bytes) -> bytes:
    return build_text_pdf(
        [show_text("Vorher") + SHOW_FORM],
        resource_entries=FORM_ENTRY,
        more_objects={FIRST_TEST_NUMBER: form},
    )


def _build_pdf_with_content(content_object: bytes) -> bytes:
    # The first page is fine, so a skipped page would show.
    return build_text_pdf(
        [show_text("Gute Seite"), b""],
        more_objects={FIRST_CONTENT_NUMBER + 1: content_object},
    )


PACKED_TEXT = zlib.compress(show_text("Zweite Seite") * 50)

UNREADABLE_PDFS: dict[str, Callable[[], bytes]] = {
    "no PDF": lambda: b"Das ist kein PDF.",
    "empty file": lambda: b"",
    "form that shows itself": lambda: _build_pdf_with_form(_build_form(SHOW_FORM)),
    "form with an unknown font": lambda: _build_pdf_with_form(
        _build_form(b"BT /F7 10 Tf (Text) Tj ET")
    ),
    "missing form": lambda: build_text_pdf([show_text("Vorher") + SHOW_FORM]),
    "form without content": lambda: _build_pdf_with_form(b"<</Subtype/Form>>"),
    "missing font": lambda: build_text_pdf([b"BT /F2 10 Tf (Text) Tj ET"]),
    "broken font": lambda: build_text_pdf([show_text("Text")], font=b"(no font)"),
    "text without a font": lambda: build_text_pdf([b"BT 50 700 Td (Text) Tj ET"]),
    "page without resources": lambda: build_text_pdf(
        [show_text("Text")],
        more_objects={3: b"<</Type/Page/Parent 2 0 R/Contents 1000 0 R>>"},
    ),
    "content that is no stream": lambda: _build_pdf_with_content(b"(Text)"),
    "content that is cut off": lambda: _build_pdf_with_content(
        _build_plain_stream(PACKED_TEXT[:-20], b"/Filter/FlateDecode")
    ),
    "content that is damaged": lambda: _build_pdf_with_content(
        _build_plain_stream(b"no packed bytes", b"/Filter/FlateDecode")
    ),
    "unusual filter": lambda: _build_pdf_with_content(
        _build_plain_stream(b"\x80\x0b\x60\x50", b"/Filter/LZWDecode")
    ),
    "filter two times": lambda: _build_pdf_with_content(
        _build_plain_stream(
            zlib.compress(PACKED_TEXT), b"/Filter[/FlateDecode/FlateDecode]"
        )
    ),
    "predictor": lambda: _build_pdf_with_content(
        build_stream(show_text("Text"), b"/DecodeParms<</Predictor 12/Columns 5>>")
    ),
}


@pytest.mark.parametrize("name", UNREADABLE_PDFS)
def test_extract_pdf_pages_fails_for_the_whole_file(name: str) -> None:
    allure.dynamic.story(TEXT_STORY)

    _assert_not_readable(UNREADABLE_PDFS[name]())


@pytest.mark.parametrize(
    ("entries", "pack"),
    [
        (b"", bytes),
        (b"/Filter null", bytes),
        (b"/Filter[/FlateDecode]", zlib.compress),
        (b"/Filter/FlateDecode/DecodeParms<</Predictor 1>>", zlib.compress),
        (b"/Filter/FlateDecode/DecodeParms[null]", zlib.compress),
        (
            b"/Filter[/ASCII85Decode/FlateDecode]",
            lambda content: base64.a85encode(zlib.compress(content)) + b"~>",
        ),
    ],
)
def test_extract_pdf_pages_unpacks_the_usual_filters(
    entries: bytes, pack: Callable[[bytes], bytes]
) -> None:
    allure.dynamic.story(TEXT_STORY)

    content_object = _build_plain_stream(pack(show_text("Zweite Seite")), entries)

    assert extract_pdf_pages(_build_pdf_with_content(content_object)) == [
        "Gute Seite",
        "Zweite Seite",
    ]


# Letters that the PDF does not explain.


@pytest.mark.parametrize("letter_table", [None, build_letter_table({3: "A"})])
def test_extract_pdf_pages_refuses_codes_without_a_letter(
    letter_table: bytes | None,
) -> None:
    allure.dynamic.story(TEXT_STORY)

    content = b"BT /F1 10 Tf 50 700 Td <00030004> Tj ET"

    _assert_not_readable(_build_two_byte_pdf(content, letter_table))


@pytest.mark.parametrize(
    ("font", "expected_text"),
    [
        # The names of the letters are known, and "/g23" is only a number.
        (b"/Subtype/Type1/Encoding<</Differences[65/adieresis/Euro]>>", "ä€"),
        (b"/Subtype/Type1/Encoding<</Differences[65/adieresis/g23]>>", None),
        # pypdf would guess the letters of an encoding that it does not know.
        (b"/Subtype/TrueType/Encoding/MacRomanEncoding", "AB"),
        (b"/Subtype/TrueType/Encoding/InventedEncoding", None),
        (b"/Subtype/Type1/Encoding<</BaseEncoding/WinAnsiEncoding>>", "AB"),
        (b"/Subtype/Type1/Encoding<</BaseEncoding/InventedEncoding>>", None),
        # The letters of a Type3 font are drawings. TeX uses such names for
        # normal letters, and pypdf would show scissors.
        (
            b"/Subtype/Type3/FontBBox[0 0 9 9]/FontMatrix[.1 0 0 .1 0 0]"
            b"/CharProcs<</a1 110 0 R/a2 110 0 R>>/FirstChar 65/LastChar 66"
            b"/Widths[9 9]/Encoding<</Differences[65/a1/a2]>>",
            None,
        ),
        # Two bytes for each code: "AB" is one Chinese letter, if the encoding
        # says that the codes are letters.
        (b"/Subtype/Type0/Encoding/UniGB-UTF16-H", "\u4142"),
        (b"/Subtype/Type0/Encoding/UniGB-UTF8-H", None),
    ],
)
def test_extract_pdf_pages_checks_the_names_of_letters(
    font: bytes, expected_text: str | None
) -> None:
    allure.dynamic.story(TEXT_STORY)

    pdf = build_text_pdf(
        [show_text("AB")], font=b"<</Type/Font/BaseFont/Invented%s>>" % font
    )

    if expected_text is None:
        _assert_not_readable(pdf)
    else:
        assert extract_pdf_pages(pdf) == [expected_text]


def test_extract_pdf_pages_reads_the_letters_of_a_font_file() -> None:
    allure.dynamic.story(TEXT_STORY)

    # Without an encoding in the PDF, only the font file knows the letters.
    font_file = (
        b"%!PS-AdobeFont-1.0: Invented\n/Encoding 256 array\n"
        b"0 1 255 {1 index exch /.notdef put} for\n"
        b"dup 65 /odieresis put\ndup 66 /germandbls put\nreadonly def\neexec\n"
    )
    font = (
        b"<</Type/Font/Subtype/Type1/BaseFont/ABCDEF+Invented"
        b"/FontDescriptor<</Type/FontDescriptor/FontName/ABCDEF+Invented"
        b"/Flags 4/FontFile 110 0 R>>>>"
    )
    entries = b"/Length1 %d" % len(font_file)
    pdf = build_text_pdf(
        [show_text("AB")] * 2,
        font=font,
        more_objects={FIRST_TEST_NUMBER: build_stream(font_file, entries)},
    )

    assert extract_pdf_pages(pdf) == ["öß"] * 2


# No text at all.


def test_extract_pdf_pages_has_its_own_error_for_a_scan() -> None:
    allure.dynamic.story(TEXT_STORY)

    spaces = show_text("   ")

    for contents in ([None], [b"0 0 9 9 re f", None], [spaces, None]):
        with pytest.raises(PdfHasNoTextError):
            extract_pdf_pages(build_text_pdf(contents))
    assert not issubclass(PdfHasNoTextError, PdfNotReadableError)


# The limits for the whole file.


def _build_pdf_with_shared_content(page_count: int, content: bytes) -> bytes:
    page = build_page(b"/Contents %d 0 R" % FIRST_CONTENT_NUMBER)
    pages = dict.fromkeys(range(3, 3 + page_count), page)
    return build_text_pdf([content, *[None] * (page_count - 1)], more_objects=pages)


@pytest.mark.parametrize(
    ("limit_name", "limit", "is_allowed"),
    [
        # Ten pages share one text with 100 letters.
        ("MAX_EXTRACTED_CHARACTERS", 1_000, True),
        ("MAX_EXTRACTED_CHARACTERS", 999, False),
        ("MAX_UNPACKED_CONTENT_BYTES", 10 * 232, True),
        ("MAX_UNPACKED_CONTENT_BYTES", 10 * 232 - 1, False),
        ("MAX_UNPACKED_STREAM_BYTES", 232, True),
        ("MAX_UNPACKED_STREAM_BYTES", 231, False),
        ("MAX_PDF_READING_STEPS", 10, False),
        ("MAX_PDF_READ_BYTES", 100, False),
        ("MAX_CONTENT_STREAM_TOKENS", 2, False),
        ("MAX_EXTRACTION_SECONDS", -1.0, False),
    ],
)
def test_extract_pdf_pages_counts_the_work_of_the_whole_file(
    monkeypatch: pytest.MonkeyPatch, limit_name: str, limit: float, is_allowed: bool
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    content = show_text("a" * 100)
    assert len(content) == 232
    pdf = _build_pdf_with_shared_content(10, content)
    monkeypatch.setattr(pdf_extraction, limit_name, limit)

    if is_allowed:
        assert extract_pdf_pages(pdf) == ["a" * 100] * 10
    else:
        _assert_not_readable(pdf)


@pytest.mark.parametrize(("limit", "is_allowed"), [(6, True), (5, False)])
def test_extract_pdf_pages_counts_every_use_of_a_form(
    monkeypatch: pytest.MonkeyPatch, limit: int, is_allowed: bool
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    pdf = build_text_pdf(
        [SHOW_FORM * 3] * 2,
        resource_entries=FORM_ENTRY,
        more_objects={FIRST_TEST_NUMBER: _build_form(show_text("Regel"))},
    )
    monkeypatch.setattr(pdf_extraction, "MAX_FORMS", limit)

    if is_allowed:
        assert " ".join(extract_pdf_pages(pdf)).split() == ["Regel"] * 6
    else:
        _assert_not_readable(pdf)


def test_extract_pdf_pages_counts_the_table_of_a_font(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    content = b"BT /F1 10 Tf 50 700 Td <0003> Tj ET"
    table = build_letter_table({3: "A"})
    pdf = _build_two_byte_pdf(content, table)
    needed_bytes = len(content) + len(table)

    monkeypatch.setattr(pdf_extraction, "MAX_UNPACKED_CONTENT_BYTES", needed_bytes)
    assert extract_pdf_pages(pdf) == ["A"]
    monkeypatch.setattr(pdf_extraction, "MAX_UNPACKED_CONTENT_BYTES", needed_bytes - 1)
    _assert_not_readable(pdf)


def test_extract_pdf_pages_stops_before_a_code_with_long_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # One code shows 200 letters, so 100 codes would show 20,000.
    shown_lengths: list[int] = []
    get_text = TextExtraction._handle_tj_operation  # noqa: SLF001

    def record_length(self: TextExtraction, operands: list[bytes]) -> float:
        shown_lengths.append(len(operands[0]))
        return get_text(self, operands)

    monkeypatch.setattr(TextExtraction, "_handle_tj_operation", record_length)
    monkeypatch.setattr(pdf_extraction, "MAX_EXTRACTED_CHARACTERS", 1_000)
    content = b"BT /F1 10 Tf 50 700 Td <0003> Tj <%s> Tj ET" % (b"0003" * 100)

    _assert_not_readable(
        _build_two_byte_pdf(content, build_letter_table({3: "a" * 200}))
    )
    assert shown_lengths == [2]


def test_extract_pdf_pages_looks_at_the_time_inside_a_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LIMIT_STORY)

    # Each look at the clock costs one second, so one long page is too slow.
    seconds = iter(range(10**9))
    monkeypatch.setattr(time, "monotonic", lambda: float(next(seconds)))
    monkeypatch.setattr(pdf_extraction, "MAX_EXTRACTION_SECONDS", 2_000.0)

    assert extract_pdf_pages(build_text_pdf([show_text("Kurz")])) == ["Kurz"]
    _assert_not_readable(build_text_pdf([show_text("Lang") * 500]))


# Nothing of the file reaches an error or the log.


def test_pdf_text_errors_hold_nothing_of_the_file() -> None:
    allure.dynamic.story("SECURITY §15")

    pdf = build_text_pdf([b"BT /Geheim 10 Tf (Geheimtext) Tj ET"])

    with pytest.raises(PdfTextError) as error_info:
        extract_pdf_pages(pdf)

    assert str(error_info.value) == "The text of the PDF cannot be read."
    assert error_info.value.__cause__ is None
    assert error_info.value.__context__ is None


def test_extraction_writes_nothing_of_the_file_to_the_log(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story("SECURITY §15")

    # pypdf repeats the unknown name of this encoding in its warning.
    font = b"<</Type/Font/Subtype/Type1/BaseFont/Invented/Encoding/Geheimtext>>"
    pdf = build_text_pdf([show_text("Text")], font=font)

    with caplog.at_level(logging.DEBUG, logger="pypdf"):
        _assert_not_readable(pdf)
    assert "Geheimtext" in caplog.text

    with keep_logging_state():
        configure_logging(Settings(app_env="production", log_level="DEBUG"))
        _assert_not_readable(pdf)
        logging.getLogger("app.test").info("The extraction is done")

    output = capsys.readouterr().out
    assert "The extraction is done" in output
    assert "pypdf" not in output
    assert "Geheimtext" not in output
