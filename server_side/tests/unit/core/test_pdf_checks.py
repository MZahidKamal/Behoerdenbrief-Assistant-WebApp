"""Unit tests for the PDF check in `app/core/pdf_checks.py`."""

import random
import tracemalloc
import zlib
from collections.abc import Callable, Mapping
from io import BytesIO

import allure
import pytest
from pypdf import PdfWriter, filters
from pypdf.annotations import FreeText
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    StreamObject,
    TextStringObject,
)

from app.core import pdf_checks
from app.core.pdf_checks import PdfNotAllowedError, count_pages_of_allowed_pdf
from tests.support.pdf_samples import (
    FIRST_FREE_NUMBER,
    build_object_stream,
    build_pdf,
    build_pdf_objects,
    build_stream,
    write_packed_pdf,
    write_pdf,
    write_pdf_with_object_streams,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
UPLOAD_STORY = "SECURITY §8"
LOG_STORY = "SECURITY §15"

ONE_MEGABYTE = 1024 * 1024

# Every PDF is written in two ways: plain, and with all objects compressed.
WRITERS = [
    pytest.param(write_pdf, id="plain"),
    pytest.param(write_packed_pdf, id="packed"),
]
WriterFunction = Callable[[Mapping[int, bytes]], bytes]


def _catch_error(file_content: bytes) -> Exception | None:
    # Any error is returned, so a wrong one fails on the assert of the test.
    try:
        count_pages_of_allowed_pdf(file_content)
    except Exception as error:
        return error
    return None


def _in_catalog(entries: bytes) -> dict[int, bytes]:
    return build_pdf_objects(catalog_entries=entries)


def _in_page(entries: bytes) -> dict[int, bytes]:
    return build_pdf_objects(page_entries=entries)


def _in_annotation(entries: bytes) -> dict[int, bytes]:
    return _in_page(b"/Annots[<</Type/Annot/Rect[0 0 9 9]%s>>]" % entries)


def _in_unused_object(content: bytes) -> dict[int, bytes]:
    return build_pdf_objects(more_objects={FIRST_FREE_NUMBER: content})


def _in_form(field: bytes, form_entries: bytes = b"") -> dict[int, bytes]:
    return build_pdf_objects(
        catalog_entries=b"/AcroForm<</Fields[100 0 R]%s>>" % form_entries,
        page_entries=b"/Annots[100 0 R]",
        more_objects={FIRST_FREE_NUMBER: field},
    )


JAVASCRIPT_CASES = {
    "open_action": _in_catalog(b"/OpenAction<</S/JavaScript>>"),
    "only_the_script": _in_catalog(b"/OpenAction<</JS(invented)>>"),
    "annotation": _in_annotation(b"/Subtype/Link/A<</S/JavaScript>>"),
    "annotation_event": _in_annotation(b"/Subtype/Link/AA<</E<</S/JavaScript>>>>"),
    "page_event": _in_page(b"/AA<</O<</S/JavaScript>>>>"),
    "next_action": _in_annotation(
        b"/Subtype/Link/A<</S/URI/URI(https://example.test)/Next[<</S/JavaScript>>]>>"
    ),
    "name_tree": _in_catalog(b"/Names<</JavaScript<</Names[]>>>>"),
    "deep_in_name_tree": build_pdf_objects(
        catalog_entries=b"/Names<</Dests<</Kids[100 0 R]>>>>",
        more_objects={100: b"<</Kids[101 0 R]>>", 101: b"<</Names[(a)102 0 R]>>"}
        | {102: b"<</S/JavaScript>>"},
    ),
    "unused_object": _in_unused_object(b"<</S/JavaScript>>"),
    "deep_list": _in_unused_object(b"[" * 40 + b"<</S/JavaScript>>" + b"]" * 40),
    "name_behind_a_reference": build_pdf_objects(
        catalog_entries=b"/OpenAction<</S 100 0 R>>",
        more_objects={100: b"/JavaScript"},
    ),
    "name_with_escaped_letters": _in_catalog(b"/OpenAction<</S/Java#53cript>>"),
    "key_with_escaped_letters": _in_catalog(b"/OpenAction<</#4aS(invented)>>"),
}

LAUNCH_CASES = {
    "open_action": _in_catalog(b"/OpenAction<</S/Launch/F(invented.exe)>>"),
    "annotation": _in_annotation(b"/Subtype/Link/A<</S/Launch>>"),
    "page_event": _in_page(b"/AA<</C<</S/Launch>>>>"),
    "unused_object": _in_unused_object(b"<</S/Launch>>"),
}

EMBEDDED_FILE_CASES = {
    "name_tree": _in_catalog(b"/Names<</EmbeddedFiles<</Names[]>>>>"),
    "file_entry": _in_unused_object(b"<</Type/Filespec/F(a)/EF<</F 3 0 R>>>>"),
    "file_stream": _in_unused_object(build_stream(b"invented", b"/Type/EmbeddedFile")),
    "attachment": _in_annotation(b"/Subtype/FileAttachment"),
}

RICH_MEDIA_CASES = {
    "rich_media": _in_annotation(b"/Subtype/RichMedia"),
    "content": _in_annotation(b"/RichMediaContent<<>>"),
    "settings": _in_annotation(b"/RichMediaSettings<<>>"),
    "action": _in_annotation(b"/Subtype/Link/A<</S/RichMediaExecute>>"),
    "screen": _in_annotation(b"/Subtype/Screen"),
    "rendition": _in_annotation(b"/Subtype/Link/A<</S/Rendition>>"),
    "movie": _in_annotation(b"/Subtype/Movie"),
    "movie_action": _in_annotation(b"/Subtype/Link/A<</S/Movie>>"),
    "sound": _in_annotation(b"/Subtype/Sound"),
    "sound_action": _in_annotation(b"/Subtype/Link/A<</S/Sound>>"),
    "three_dimensions": _in_annotation(b"/Subtype/3D"),
}

FORM_CASES = {
    "xfa": _in_catalog(b"/AcroForm<</Fields[]/XFA(invented)>>"),
    "text_field": _in_form(b"<</Subtype/Widget/FT/Tx/T(name)>>"),
    "button_field": _in_form(b"<</Subtype/Widget/FT/Btn/T(name)>>"),
    "choice_field": _in_form(b"<</Subtype/Widget/FT/Ch/T(name)>>"),
    "unknown_field": _in_form(b"<</Subtype/Widget/FT/Other/T(name)>>"),
    "field_type_is_a_text": _in_form(b"<</Subtype/Widget/FT(Sig)/T(name)>>"),
    "type_in_the_parent": build_pdf_objects(
        catalog_entries=b"/AcroForm<</Fields[100 0 R]>>",
        page_entries=b"/Annots[101 0 R]",
        more_objects={
            100: b"<</FT/Tx/T(name)/Kids[101 0 R]>>",
            101: b"<</Subtype/Widget/Parent 100 0 R>>",
        },
    ),
    "field_outside_of_the_form": _in_annotation(b"/Subtype/Widget/FT/Tx/T(name)"),
    "signature_and_text_field": build_pdf_objects(
        catalog_entries=b"/AcroForm<</Fields[100 0 R 101 0 R]>>",
        more_objects={100: b"<</FT/Sig/T(a)>>", 101: b"<</FT/Tx/T(b)>>"},
    ),
}

REFUSED_CASES = [
    pytest.param(objects, id=f"{group}-{name}")
    for group, cases in {
        "javascript": JAVASCRIPT_CASES,
        "launch": LAUNCH_CASES,
        "embedded_file": EMBEDDED_FILE_CASES,
        "rich_media": RICH_MEDIA_CASES,
        "form": FORM_CASES,
    }.items()
    for name, objects in cases.items()
]

SIGNED_FORM = _in_form(
    b"<</Type/Annot/Subtype/Widget/FT/Sig/T(Signature)/Rect[0 0 9 9]/V<</Type/Sig"
    b"/Filter/Adobe.PPKLite/SubFilter/adbe.pkcs7.detached/ByteRange[0 9 99 9]"
    b"/Contents<00000000>/Name(Invented Office)>>>>",
    form_entries=b"/SigFlags 3",
)

ALLOWED_CASES = {
    "plain": build_pdf_objects(),
    "signed": SIGNED_FORM,
    "empty_signature_field": _in_form(b"<</Subtype/Widget/FT/Sig/T(Signature)>>"),
    "empty_form": _in_catalog(b"/AcroForm<<>>"),
    "form_without_fields": _in_catalog(b"/AcroForm<</Fields[]>>"),
    "web_link": _in_annotation(
        b"/Subtype/Link/A<</S/URI/URI(https://www.example.test)>>"
    ),
    "link_to_a_page": _in_annotation(b"/Subtype/Link/A<</S/GoTo/D[3 0 R/Fit]>>"),
    "empty_values": _in_catalog(b"/OpenAction<</JS null>>/AcroForm<</XFA null>>"),
    "word_in_a_text": _in_page(b"/Note(/S/JavaScript /JS /Launch)"),
    # An official rule of the format: a reference to nothing means "empty".
    "reference_to_nothing": _in_page(b"/Note 900 0 R"),
}


@pytest.mark.parametrize("write", WRITERS)
@pytest.mark.parametrize("objects", REFUSED_CASES)
def test_check_refuses_pdf_when_it_has_a_dangerous_part(
    objects: dict[int, bytes], write: WriterFunction
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    error = _catch_error(write(objects))

    assert type(error) is PdfNotAllowedError


@pytest.mark.parametrize("write", WRITERS)
@pytest.mark.parametrize("case", list(ALLOWED_CASES))
def test_check_returns_page_count_when_pdf_is_harmless(
    case: str, write: WriterFunction
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = write(ALLOWED_CASES[case])

    error = _catch_error(file_content)

    assert error is None
    assert count_pages_of_allowed_pdf(file_content) == 1


@pytest.mark.parametrize("write", WRITERS)
@pytest.mark.parametrize("page_count", [1, 2, 10, 11, 250])
def test_check_counts_every_page_when_pdf_has_many(
    page_count: int, write: WriterFunction
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    objects = build_pdf_objects(page_count=page_count)

    assert count_pages_of_allowed_pdf(write(objects)) == page_count


def test_check_counts_real_pages_when_the_file_names_a_wrong_number() -> None:
    allure.dynamic.story(UPLOAD_STORY)
    objects = build_pdf_objects(page_count=11)
    objects[2] = objects[2].replace(b"/Count 11", b"/Count 1")

    assert count_pages_of_allowed_pdf(write_pdf(objects)) == 11


def test_check_reads_pdf_when_another_program_wrote_it() -> None:
    allure.dynamic.story(UPLOAD_STORY)
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=595, height=842)
    output = BytesIO()
    writer.write(output)

    assert count_pages_of_allowed_pdf(output.getvalue()) == 3


@pytest.mark.parametrize("algorithm", ["RC4-128", "AES-256"])
@pytest.mark.parametrize("user_password", ["", "invented"])
def test_check_refuses_pdf_when_it_is_encrypted(
    user_password: str, algorithm: str
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.encrypt(user_password, algorithm=algorithm)
    output = BytesIO()
    writer.write(output)

    assert type(_catch_error(output.getvalue())) is PdfNotAllowedError


NO_PAGE = build_pdf_objects(page_count=0)
DAMAGED_CASES = {
    "no_page": write_pdf(NO_PAGE),
    "no_page_tree": write_pdf({1: b"<</Type/Catalog>>"}),
    "page_tree_is_a_number": write_pdf({1: b"<</Type/Catalog/Pages 7>>"}),
    "no_catalog": write_pdf({2: b"<<>>"}),
    "page_tree_in_a_circle": write_pdf(
        {**NO_PAGE, 2: b"<</Type/Pages/Count 1/Kids[2 0 R]>>"}
    ),
    "only_the_start": b"%PDF-1.7\n",
    "table_is_missing": b"%PDF-1.7\n1 0 obj<<>>endobj\nstartxref\n9999\n%%EOF\n",
    "table_size_is_no_number": build_pdf().replace(b"xref\n0 4", b"xref\n0 (a)", 1),
    "same_key_twice": write_pdf(_in_catalog(b"/OpenAction 3 0 R/OpenAction 2 0 R")),
    "too_deep_list": write_pdf(_in_unused_object(b"[" * 90_000 + b"]" * 90_000)),
}


@pytest.mark.parametrize("case", list(DAMAGED_CASES))
def test_check_refuses_pdf_when_it_is_damaged(case: str) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    assert type(_catch_error(DAMAGED_CASES[case])) is PdfNotAllowedError


@pytest.mark.parametrize("write", WRITERS)
def test_check_refuses_pdf_when_it_is_cut_off_anywhere(write: WriterFunction) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = write(SIGNED_FORM)

    # Without the last line the file is complete for every program, so the
    # last cut is before the word `startxref`.
    last_cut = file_content.rindex(b"startxref")
    errors = {
        type(_catch_error(file_content[:cut_position]))
        for cut_position in range(last_cut + 1)
    }

    assert errors == {PdfNotAllowedError}


@pytest.mark.parametrize("write", WRITERS)
def test_check_raises_only_own_error_when_bytes_are_random(
    write: WriterFunction,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    number_generator = random.Random(132)  # noqa: S311  (test data, no secret)
    file_content = write(SIGNED_FORM)
    errors = set()

    # Half of the files are only random, half are a PDF with some wrong bytes.
    for _ in range(300):
        errors.add(type(_catch_error(b"%PDF-" + number_generator.randbytes(400))))
        changed_content = bytearray(file_content)
        for _ in range(number_generator.randint(1, 8)):
            position = number_generator.randrange(len(changed_content))
            changed_content[position] = number_generator.randrange(256)
        errors.add(type(_catch_error(bytes(changed_content))))

    # A wrong byte can also be harmless, for example in a name.
    assert errors <= {PdfNotAllowedError, type(None)}


@pytest.mark.parametrize(
    "error_class", [ValueError, AssertionError, RecursionError, MemoryError, KeyError]
)
def test_check_hides_every_error_when_pypdf_fails(
    monkeypatch: pytest.MonkeyPatch, error_class: type[Exception]
) -> None:
    allure.dynamic.story(LOG_STORY)

    def fail(reader: object) -> None:
        raise error_class("Invented text of a letter")

    monkeypatch.setattr(pdf_checks, "_check_all_objects", fail)

    error = _catch_error(build_pdf())

    # The text of the first error must not reach a log line.
    assert type(error) is PdfNotAllowedError
    assert "Invented" not in str(error)
    assert (error.__cause__, error.__context__) == (None, None)


def _add_lost_objects(file_content: bytes, lost_objects: bytes) -> bytes:
    # The tables stay as they are, so they do not know the new objects.
    start, end = file_content.split(b"startxref\n")
    return start + lost_objects + b"startxref\n" + end


SCRIPT = b"<</S/JavaScript>>"
REFUSED_LOST_OBJECTS = {
    "used": (b"/OpenAction 900 0 R", b"900 0 obj%sendobj\n" % SCRIPT),
    "not_used": (b"", b"900 0 obj%sendobj\n" % SCRIPT),
    "head_with_line_ends": (b"", b"900\r\n0\nobj%sendobj\n" % SCRIPT),
    "form_field": (b"", b"900 0 obj<</FT/Tx/T(name)>>endobj\n"),
    "second_version": (
        b"/OpenAction 900 0 R",
        b"900 0 obj<</S/URI>>endobj\n900 0 obj%sendobj\n" % SCRIPT,
    ),
    # pypdf looks up this name, finds the first version and is content.
    "second_version_of_a_name": (
        b"/OpenAction<</S 900 0 R>>",
        b"900 0 obj/URI endobj\n900 0 obj/JavaScript endobj\n",
    ),
    "found_by_pypdf_first": (
        b"/OpenAction<</S 900 0 R/Next 900 0 R>>",
        b"900 0 obj<<>>endobj\n900 0 obj%sendobj\n" % SCRIPT,
    ),
    "not_readable": (b"", b"900 0 obj<</Note(without an end>>endobj\n"),
}


@pytest.mark.parametrize("case", list(REFUSED_LOST_OBJECTS))
def test_check_refuses_pdf_when_an_object_in_no_table_is_dangerous(case: str) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    catalog_entries, lost_objects = REFUSED_LOST_OBJECTS[case]
    file_content = write_pdf(_in_catalog(catalog_entries))

    error = _catch_error(_add_lost_objects(file_content, lost_objects))

    assert type(error) is PdfNotAllowedError


def test_check_reads_every_version_when_an_address_in_the_table_is_wrong() -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = write_pdf(_in_unused_object(b"<<>>"))
    address = file_content.index(b"100 0 obj")
    wrong_content = file_content.replace(b"%010d" % address, b"%010d" % (address + 2))
    other_version = b"100 0 obj%sendobj\n" % SCRIPT

    # pypdf searches the file and uses the first version.
    assert _catch_error(wrong_content) is None
    error = _catch_error(_add_lost_objects(wrong_content, other_version))
    assert type(error) is PdfNotAllowedError


def test_check_refuses_pdf_when_a_table_needs_an_unknown_object() -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = write_pdf_with_object_streams(build_pdf_objects(), {})
    start, length_entry, end = file_content.rpartition(b"/Length ")
    length, rest = end.split(b">>", 1)

    # The length of the table is in an object that no table lists yet. pypdf
    # cannot search for it at that time, so nobody can choose a wrong version.
    changed_content = start + length_entry + b"900 0 R>>" + rest
    changed_content = _add_lost_objects(
        changed_content, b"900 0 obj %s endobj\n" % length
    )

    assert _catch_error(file_content) is None
    assert type(_catch_error(changed_content)) is PdfNotAllowedError


@pytest.mark.parametrize("address", [b"3 0 R", b"9999999", b"-5", b"9", b"(a)"])
def test_check_refuses_pdf_when_address_of_the_extra_table_is_wrong(
    address: bytes,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    file_content = write_pdf(
        build_pdf_objects(), trailer_entries=b"/XRefStm %s" % address
    )

    assert type(_catch_error(file_content)) is PdfNotAllowedError


@pytest.mark.parametrize(
    ("packed_object", "expected_error"),
    [(b"(a)", type(None)), (SCRIPT, PdfNotAllowedError)],
)
def test_check_reads_the_extra_table_when_its_address_is_right(
    packed_object: bytes, expected_error: type[object]
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # Word writes a table in plain text and a second one for packed objects.
    row = b"\x02" + (101).to_bytes(4, "big") + bytes(2)
    extra_table = build_stream(row, b"/Type/XRef/W[1 4 2]/Index[100 1]/Size 103")
    objects = build_pdf_objects(
        more_objects={101: build_object_stream({100: packed_object}), 102: extra_table}
    )
    address = write_pdf(objects).index(b"102 0 obj")
    file_content = write_pdf(objects, trailer_entries=b"/XRefStm %d" % address)

    assert type(_catch_error(file_content)) is expected_error


def test_check_reads_every_version_when_the_main_object_is_in_no_table() -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = build_pdf().replace(b"/Root 1 0 R", b"/Root 900 0 R")
    catalog = b"900 0 obj<</Type/Catalog/Pages 2 0 R%s>>endobj\n"
    first_version = _add_lost_objects(file_content, catalog % b"")
    both_versions = _add_lost_objects(
        file_content, catalog % b"" + catalog % (b"/OpenAction" + SCRIPT)
    )

    # pypdf uses the first version, other programs may use the last one.
    assert _catch_error(first_version) is None
    assert type(_catch_error(both_versions)) is PdfNotAllowedError


@pytest.mark.parametrize("page_entries", [b"", b"/Annots[900 0 R]"])
def test_check_accepts_pdf_when_an_object_in_no_table_is_harmless(
    page_entries: bytes,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # A deleted note: the page can still name it or not.
    file_content = write_pdf(_in_page(page_entries))
    note = b"900 0 obj<</Type/Annot/Subtype/Text/Contents(a)/Next 900 0 R>>endobj\n"

    assert _catch_error(_add_lost_objects(file_content, note)) is None


def test_check_refuses_pdf_when_too_many_objects_are_in_no_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = _add_lost_objects(build_pdf(), b"900 0 obj<<>>endobj\n" * 10)
    assert _catch_error(file_content) is None

    monkeypatch.setattr(pdf_checks, "MAX_PDF_OBJECTS", 9)

    assert type(_catch_error(file_content)) is PdfNotAllowedError


def _save_again(file_content: bytes, change: Callable[[PdfWriter], None]) -> bytes:
    # An incremental update: the old bytes stay, the changes go to the end.
    writer = PdfWriter(BytesIO(file_content), incremental=True)
    change(writer)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _add_note(writer: PdfWriter) -> None:
    writer.add_annotation(0, FreeText(text="invented", rect=(50, 550, 200, 650)))


def _remove_notes(writer: PdfWriter) -> None:
    writer.pages[0][NameObject("/Annots")] = ArrayObject()


def _add_form_field(field_type: str) -> Callable[[PdfWriter], None]:
    def change(writer: PdfWriter) -> None:
        field = DictionaryObject(
            {
                NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/FT"): NameObject(field_type),
                NameObject("/T"): TextStringObject("Signature"),
            }
        )
        fields = ArrayObject([writer._add_object(field)])
        form = DictionaryObject({NameObject("/Fields"): fields})
        writer.root_object[NameObject("/AcroForm")] = form
        writer.pages[0][NameObject("/Annots")] = fields

    return change


@pytest.mark.parametrize("write", WRITERS)
def test_check_accepts_pdf_when_it_was_saved_often_and_signed_twice(
    write: WriterFunction,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = write(build_pdf_objects(page_count=2))

    # pypdf gives the table of every save the same number, as programs may do.
    sign = _add_form_field("/Sig")
    for change in (_add_note, _remove_notes, _add_note, sign, sign):
        file_content = _save_again(file_content, change)

    assert file_content.count(b"startxref") == 6
    assert _catch_error(file_content) is None
    assert count_pages_of_allowed_pdf(file_content) == 2


@pytest.mark.parametrize("write", WRITERS)
def test_check_refuses_pdf_when_a_later_save_adds_a_text_field(
    write: WriterFunction,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = write(build_pdf_objects())

    # The field gets the number that the table of the save before had.
    for change in (_add_note, _add_form_field("/Tx"), _add_note):
        file_content = _save_again(file_content, change)

    assert type(_catch_error(file_content)) is PdfNotAllowedError


def test_check_accepts_pdf_when_older_table_is_given_as_zero() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # Some programs write this when there is no older table.
    file_content = write_pdf(build_pdf_objects(), trailer_entries=b"/Prev 0")

    assert _catch_error(file_content) is None


@pytest.mark.parametrize("wrong_distance", [0, 1, 4])
def test_check_finds_object_when_an_older_table_lists_it(wrong_distance: int) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    first_version = write_pdf(_in_unused_object(b"<</S/JavaScript>>"))

    # A second version at the end changes nothing and points to the first one.
    # Some programs give an address that is a few bytes too small.
    first_table = first_version.rindex(b"xref\n0 ") - wrong_distance
    new_trailer = b"trailer\n<</Size 101/Root 1 0 R/Prev %d>>\n" % first_table
    second_version = first_version + (
        b"xref\n0 0\n%sstartxref\n%d\n%%%%EOF\n" % (new_trailer, len(first_version))
    )

    assert type(_catch_error(second_version)) is PdfNotAllowedError


def test_check_refuses_pdf_when_an_older_table_is_broken() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # The new table is complete and names an older one, but there is only the
    # first object (at byte 9). pypdf goes on without it and without an error.
    objects = build_pdf_objects()
    file_content = write_pdf_with_object_streams(objects, {})
    broken_content = file_content.replace(
        b"/Root 1 0 R/Size", b"/Prev 9/Root 1 0 R/Size"
    )

    assert type(_catch_error(file_content)) is type(None)
    assert type(_catch_error(broken_content)) is PdfNotAllowedError


def _write_with_object_stream(object_stream: bytes) -> bytes:
    # The normal objects are plain; object 100 is in the object stream 101.
    return write_pdf_with_object_streams(
        {**build_pdf_objects(), 101: object_stream}, {FIRST_FREE_NUMBER: 101}
    )


def _build_raw_object_stream(content: bytes, *, count: int, first: int) -> bytes:
    return build_stream(content, b"/Type/ObjStm/N %d/First %d" % (count, first))


OBJECT_STREAM_CASES = {
    "objects_overlap": _build_raw_object_stream(b"100 3 7 0 (a)(b)", count=2, first=10),
    "same_offset": _build_raw_object_stream(b"100 0 7 0 (a)(b)", count=2, first=10),
    "offset_after_the_end": _build_raw_object_stream(b"100 99 (a)", count=1, first=7),
    "offset_in_the_list": _build_raw_object_stream(b"100 -3 (a)", count=1, first=7),
    "wrong_count": _build_raw_object_stream(b"100 0 (a)", count=2, first=6),
    "negative_count": _build_raw_object_stream(b"(a)", count=-1, first=0),
    "list_is_no_number": _build_raw_object_stream(b"100 a (a)", count=1, first=6),
    "object_is_missing": build_object_stream({7: b"(a)"}),
    "other_type": build_stream(b"100 0 (a)", b"/Type/Other/N 1/First 6"),
    "no_stream": b"<</Type/ObjStm/N 1/First 6>>",
    "count_is_a_text": build_stream(b"100 0 (a)", b"/Type/ObjStm/N(1)/First 6"),
    "unusual_filter": (
        b"<</Type/ObjStm/N 1/First 6/Filter/ASCIIHexDecode/Length 19>>\n"
        b"stream\n313030203020286129>\nendstream"
    ),
    "two_filters": build_stream(b"100 0 (a)", b"/Type/ObjStm/N 1/First 6").replace(
        b"/Filter/FlateDecode", b"/Filter[/FlateDecode/FlateDecode]"
    ),
}


@pytest.mark.parametrize("case", list(OBJECT_STREAM_CASES))
def test_check_refuses_pdf_when_an_object_stream_is_wrong(case: str) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    error = _catch_error(_write_with_object_stream(OBJECT_STREAM_CASES[case]))

    assert type(error) is PdfNotAllowedError


def test_check_accepts_object_stream_when_filter_is_a_list_or_missing() -> None:
    allure.dynamic.story(UPLOAD_STORY)
    packed_stream = build_object_stream({100: b"(a)"})
    list_stream = packed_stream.replace(b"/FlateDecode", b"[/FlateDecode]")
    plain_stream = (
        b"<</Type/ObjStm/N 1/First 6/Length 9>>\nstream\n100 0 (a)\nendstream"
    )

    for object_stream in (list_stream, plain_stream):
        assert _catch_error(_write_with_object_stream(object_stream)) is None


def test_check_refuses_pdf_when_object_streams_are_nested() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # The table says that the stream 101 is itself inside the stream 102.
    file_content = write_pdf_with_object_streams(
        {**build_pdf_objects(), 102: build_object_stream({101: b"<<>>"})},
        {FIRST_FREE_NUMBER: 101, 101: 102},
    )

    assert type(_catch_error(file_content)) is PdfNotAllowedError


def test_check_reads_valid_version_when_a_stream_has_an_old_one() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # The table says that object 3, the page, is outside of the stream. The
    # old version in the stream is never used by a program.
    object_stream = build_object_stream({100: b"(a)", 3: b"<</S/JavaScript>>"})

    assert _catch_error(_write_with_object_stream(object_stream)) is None


@pytest.mark.parametrize(
    ("limit_name", "limit"),
    [
        ("MAX_PDF_OBJECTS", 3),
        ("MAX_PDF_PAGE_TREE_ENTRIES", 1),
    ],
)
def test_check_refuses_pdf_when_it_is_over_a_number_limit(
    monkeypatch: pytest.MonkeyPatch, limit_name: str, limit: int
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = build_pdf(page_count=2)
    assert _catch_error(file_content) is None

    monkeypatch.setattr(pdf_checks, limit_name, limit)

    assert type(_catch_error(file_content)) is PdfNotAllowedError


def _build_packed_list(item: bytes, count: int) -> bytes:
    # Many short lists, because pypdf already limits the length of one list.
    short_list = b"[" + item * 90_000 + b"]"
    return write_packed_pdf(_in_unused_object(b"[" + short_list * count + b"]"))


def _build_same_big_stream_many_times() -> bytes:
    # Each of these streams says that it goes on until the end of the file.
    objects: dict[int, bytes] = build_pdf_objects()
    stream_count = 60
    filler = b" " * ONE_MEGABYTE
    head = b"<</Length %07d>>stream\n"
    distance = len(b"100 0 obj\n" + head % 0 + b"\nendobj\n")
    for index in range(stream_count):
        streams_after_this = stream_count - index - 1
        objects[100 + index] = head % (streams_after_this * distance + len(filler))
    objects[100 + stream_count - 1] += filler + b"\nendstream"
    return write_pdf(objects)


def _build_many_big_streams() -> bytes:
    # Each stream is below the limit of pypdf for one stream.
    content = b"%d 0 (a)" + bytes(8 * ONE_MEGABYTE)
    stream_numbers = range(200, 210)
    streams = {
        number: _build_raw_object_stream(content % (number - 100), count=1, first=6)
        for number in stream_numbers
    }
    return write_pdf_with_object_streams(
        build_pdf_objects() | streams,
        {number - 100: number for number in stream_numbers},
    )


BOMBS: dict[str, Callable[[], bytes]] = {
    # 64 MB of zeros become about 64 KB.
    "unpacked_bytes": lambda: _write_with_object_stream(
        _build_raw_object_stream(b"100 0 " + bytes(64 * ONE_MEGABYTE), count=1, first=6)
    ),
    "many_big_streams": _build_many_big_streams,
    "small_lists": lambda: _build_packed_list(b"[]", 110),
    "small_numbers": lambda: _build_packed_list(b"1 ", 110),
    "small_dictionaries": lambda: _build_packed_list(b"<<>>", 50),
    "same_bytes_again": _build_same_big_stream_many_times,
}


@pytest.mark.parametrize("bomb", list(BOMBS))
def test_check_stops_with_little_memory_when_pdf_is_a_bomb(
    monkeypatch: pytest.MonkeyPatch, bomb: str
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = BOMBS[bomb]()

    # A tenth of the real limit, because measuring the memory is slow. The
    # numbers with the real limit are in MEMORY D-213.
    monkeypatch.setattr(pdf_checks, "MAX_PDF_READING_STEPS", 500_000)

    tracemalloc.start()
    try:
        error = _catch_error(file_content)
        _, peak_memory = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert type(error) is PdfNotAllowedError
    assert peak_memory < 60 * ONE_MEGABYTE


def test_check_never_unpacks_page_content_when_it_is_a_bomb() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # The page itself is not our business here: nothing unpacks it, so the
    # file passes with almost no memory.
    page_content = build_stream(bytes(64 * ONE_MEGABYTE))
    file_content = write_pdf(
        build_pdf_objects(
            page_entries=b"/Contents 100 0 R", more_objects={100: page_content}
        )
    )

    tracemalloc.start()
    try:
        error = _catch_error(file_content)
        _, peak_memory = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert error is None
    assert peak_memory < 5 * ONE_MEGABYTE


def _use_slow_filter(stream: bytes, filter_entry: bytes) -> bytes:
    # `z` stands for four zero bytes, so 8 MB of text become 32 MB.
    entries = stream[2 : stream.index(b"/Filter/FlateDecode")]
    content = b"z" * (8 * ONE_MEGABYTE) + b"~>"
    return b"<<%s/Filter%s/Length %d>>\nstream\n%s\nendstream" % (
        entries,
        filter_entry,
        len(content),
        content,
    )


def _build_table_with_slow_filter(filter_entry: bytes, place: str) -> bytes:
    table = _use_slow_filter(
        build_stream(b"", b"/Type/XRef/W[1 4 2]/Root 1 0 R/Size 9"), filter_entry
    )
    first_part = b"%%PDF-1.7\n8 0 obj\n%s\nendobj\n" % table
    if place == "newest_table":
        return first_part + b"startxref\n9\n%%EOF\n"

    # A second table in plain text names the slow one.
    objects = build_pdf_objects()
    content, offsets = bytearray(first_part), []
    for number, object_content in objects.items():
        offsets.append(b"%010d 00000 n \n" % len(content))
        content += b"%d 0 obj\n%s\nendobj\n" % (number, object_content)
    entry = {"older_table": b"/Prev 9", "extra_table": b"/XRefStm 9"}[place]
    table_start = len(content)
    content += b"xref\n1 3\n%s" % b"".join(offsets)
    content += b"trailer\n<</Size 9/Root 1 0 R%s>>\n" % entry
    content += b"startxref\n%d\n%%%%EOF\n" % table_start
    return bytes(content)


@pytest.mark.parametrize(
    "filter_entry",
    [
        b"/ASCII85Decode",
        b"/A85",
        b"[/ASCII85Decode]",
        b"[/FlateDecode/ASCII85Decode]",
        b"/ASCII#385Decode",
        b" 3 0 R",
    ],
)
@pytest.mark.parametrize(
    "place", ["object_stream", "newest_table", "older_table", "extra_table"]
)
def test_check_never_runs_ascii85_filter_when_an_inner_part_asks_for_it(
    monkeypatch: pytest.MonkeyPatch, place: str, filter_entry: bytes
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    if place == "object_stream":
        object_stream = _use_slow_filter(
            build_object_stream({100: b"(a)"}), filter_entry
        )
        file_content = _write_with_object_stream(object_stream)
    else:
        file_content = _build_table_with_slow_filter(filter_entry, place)
    decoded_lengths: list[int] = []

    def remember(data: bytes, *arguments: object, **options: object) -> bytes:
        decoded_lengths.append(len(data))
        return b""

    monkeypatch.setattr(filters.ASCII85Decode, "decode", remember)

    error = _catch_error(file_content)

    # The limit of this filter came with pypdf 7.4.1 (MEMORY K-97).
    assert type(error) is PdfNotAllowedError
    assert decoded_lengths == []


def test_check_never_runs_ascii85_filter_when_a_page_uses_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    page_content = _use_slow_filter(build_stream(b""), b"/ASCII85Decode")
    objects = build_pdf_objects(
        page_entries=b"/Contents 100 0 R", more_objects={100: page_content}
    )
    decoded_lengths: list[int] = []

    def remember(data: bytes, *arguments: object, **options: object) -> bytes:
        decoded_lengths.append(len(data))
        return b""

    monkeypatch.setattr(filters.ASCII85Decode, "decode", remember)

    error = _catch_error(write_pdf(objects))
    assert error is None
    assert decoded_lengths == []

    # The replacement works: pypdf calls it when someone asks for the content.
    stream = StreamObject.initialize_from_dictionary(
        {"__streamdata__": b"z~>", NameObject("/Filter"): NameObject("/ASCII85Decode")}
    )
    stream.get_data()
    assert decoded_lengths == [3]


def test_check_does_not_repair_packed_data_when_it_is_damaged() -> None:
    allure.dynamic.story(UPLOAD_STORY)
    object_stream = build_object_stream({100: b"(a)"})
    packed_content = zlib.compress(b"100 0 (a)\n")
    assert packed_content in object_stream

    damaged_stream = object_stream.replace(
        packed_content, bytes(len(packed_content) - 1) + b"x"
    )

    error = _catch_error(_write_with_object_stream(damaged_stream))

    assert type(error) is PdfNotAllowedError
