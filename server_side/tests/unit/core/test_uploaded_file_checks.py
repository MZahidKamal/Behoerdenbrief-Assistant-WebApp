"""Unit tests for the upload checks in `app/core/uploaded_file_checks.py`."""

import inspect

import allure
import pytest

from app.core import uploaded_file_checks
from app.core.exceptions import AppException
from app.core.uploaded_file_checks import (
    MAX_LETTER_PAGES,
    MAX_UPLOADED_FILE_BYTES,
    CheckedFile,
    FileTooLargeError,
    InvalidPdfError,
    TooManyPagesError,
    UnsupportedFileTypeError,
    UploadedFileError,
    UploadedFileType,
    check_file_size_and_type,
    check_uploaded_files,
    detect_file_type,
)
from tests.support.pdf_samples import build_pdf, build_pdf_objects, write_pdf
from tests.support.uploaded_file_samples import (
    HEIC_START,
    JPEG_START,
    PDF_START,
    PNG_START,
    build_file_type_box,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
UPLOAD_STORY = "SECURITY §8"
ERROR_STORY = "API_DESIGN §4.5"

# The same meaning of MB as the limit of the whole request (MEMORY D-113).
TEN_MEGABYTES = 10 * 1024 * 1024

FILE_STARTS = {
    UploadedFileType.JPEG: JPEG_START,
    UploadedFileType.PNG: PNG_START,
    UploadedFileType.HEIC: HEIC_START,
    UploadedFileType.PDF: PDF_START,
}


@pytest.mark.parametrize("file_type", list(UploadedFileType))
def test_detect_file_type_returns_type_when_content_is_allowed(
    file_type: UploadedFileType,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    detected_type = detect_file_type(FILE_STARTS[file_type])

    assert detected_type == file_type


def test_file_types_are_the_content_types_of_letter_pages() -> None:
    allure.dynamic.story("DATA_MODEL §3.5")

    content_types = {file_type.value for file_type in UploadedFileType}

    assert content_types == {
        "image/jpeg",
        "image/png",
        "image/heic",
        "application/pdf",
    }


@pytest.mark.parametrize("function", [detect_file_type, check_file_size_and_type])
def test_type_check_takes_no_file_name_and_no_browser_type(function: object) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    assert callable(function)

    parameter_names = set(inspect.signature(function).parameters)

    assert parameter_names <= {"file_content", "file_position"}


@pytest.mark.parametrize(
    ("main_brand", "compatible_brands"),
    [
        (b"heic", (b"mif1", b"heic")),
        (b"heix", (b"mif1", b"heix")),
        (b"mif1", (b"mif1", b"heic")),
        (b"mif1", (b"heix", b"miaf")),
        (b"heic", ()),
        (b"heic", (b"mif1", b"heic", b"tmap")),
        # The largest box that is allowed: 1024 bytes.
        (b"heic", (b"mif1",) * 252),
    ],
)
def test_detect_file_type_returns_heic_when_brands_are_a_still_image(
    main_brand: bytes, compatible_brands: tuple[bytes, ...]
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    detected_type = detect_file_type(
        build_file_type_box(main_brand, *compatible_brands)
    )

    assert detected_type == UploadedFileType.HEIC


REFUSED_BRANDS = [
    # AVIF, one image and a sequence.
    b"avif",
    b"avis",
    # Image sequences.
    b"msf1",
    b"hevc",
    b"hevx",
    b"hevm",
    b"hevs",
    # Videos.
    b"isom",
    b"iso2",
    b"iso3",
    b"iso4",
    b"iso5",
    b"iso6",
    b"mp41",
    b"mp42",
    b"avc1",
    b"qt  ",
    b"M4V ",
    b"3gp4",
    b"3gp5",
]


@pytest.mark.parametrize("brand", REFUSED_BRANDS)
def test_detect_file_type_returns_none_when_main_brand_is_refused(
    brand: bytes,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # The file also says that it is HEIC, but its main content is not.
    detected_type = detect_file_type(build_file_type_box(brand, b"mif1", b"heic"))

    assert detected_type is None


@pytest.mark.parametrize("brand", REFUSED_BRANDS)
def test_detect_file_type_returns_none_when_heic_also_has_refused_brand(
    brand: bytes,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    detected_type = detect_file_type(build_file_type_box(b"heic", b"mif1", brand))

    assert detected_type is None


@pytest.mark.parametrize(
    "file_content",
    [
        pytest.param(build_file_type_box(b"mif1", b"miaf"), id="no_heic_brand"),
        pytest.param(build_file_type_box(b"jpeg", b"mif1", b"heic"), id="other_main"),
        pytest.param(build_file_type_box(b"HEIC", b"mif1"), id="capital_letters"),
        pytest.param(HEIC_START[:12], id="cut_off_box"),
        pytest.param(HEIC_START[:7], id="cut_off_word"),
        pytest.param(b"\x00\x00\x00\x00" + HEIC_START[4:], id="size_zero"),
        pytest.param(b"\x00\x00\x00\x01" + HEIC_START[4:], id="size_one"),
        pytest.param(b"\x00\x00\x00\x0c" + HEIC_START[4:], id="size_too_small"),
        pytest.param(b"\x00\x00\x00\x22" + HEIC_START[4:], id="size_not_in_fours"),
        pytest.param(b"\x7f\xff\xff\xff" + HEIC_START[4:], id="size_too_large"),
        pytest.param(b"x" + HEIC_START, id="box_not_at_the_start"),
        pytest.param(
            build_file_type_box(b"heic", *[b"mif1"] * 253), id="too_many_brands"
        ),
    ],
)
def test_detect_file_type_returns_none_when_heic_box_is_wrong(
    file_content: bytes,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    assert detect_file_type(file_content) is None


@pytest.mark.parametrize(
    "file_content",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\xff\xd8", id="jpeg_cut_off"),
        pytest.param(PNG_START[:7], id="png_cut_off"),
        pytest.param(b"%PDF", id="pdf_cut_off"),
        pytest.param(b"\n" + PDF_START, id="pdf_after_one_byte"),
        pytest.param(b"%pdf-1.7\n", id="pdf_small_letters"),
        pytest.param(b"GIF89a invented", id="gif"),
        pytest.param(b"II*\x00 invented", id="tiff"),
        pytest.param(b"RIFF\x00\x00\x00\x00WEBPVP8 ", id="webp"),
        pytest.param(b"PK\x03\x04 invented", id="zip"),
        pytest.param(b"<html>invented</html>", id="html"),
        pytest.param(b"invented text", id="text"),
    ],
)
def test_check_raises_unsupported_when_content_is_not_allowed(
    file_content: bytes,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    with pytest.raises(UnsupportedFileTypeError) as error_information:
        check_file_size_and_type(file_content, file_position=3)

    error = error_information.value
    assert (error.code, error.status) == ("unsupported_file_type", 415)
    assert error.file_position == 3


@pytest.mark.parametrize(
    ("file_content", "expected_type"),
    [
        pytest.param(JPEG_START + PDF_START, UploadedFileType.JPEG, id="jpeg_and_pdf"),
        pytest.param(PNG_START + PDF_START, UploadedFileType.PNG, id="png_and_pdf"),
        pytest.param(PDF_START + JPEG_START, UploadedFileType.PDF, id="pdf_and_jpeg"),
        pytest.param(HEIC_START + PDF_START, UploadedFileType.HEIC, id="heic_and_pdf"),
        pytest.param(
            b"\xff\xd8\xff\xe0" + HEIC_START[4:],
            UploadedFileType.JPEG,
            id="jpeg_start_and_heic_word",
        ),
    ],
)
def test_detect_file_type_uses_first_bytes_when_file_is_two_types(
    file_content: bytes, expected_type: UploadedFileType
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # The start decides, and every later step reads the file only as this type.
    assert detect_file_type(file_content) == expected_type


@pytest.mark.parametrize("file_type", list(UploadedFileType))
def test_check_returns_type_when_file_has_exactly_10_megabytes(
    file_type: UploadedFileType,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    file_content = FILE_STARTS[file_type].ljust(TEN_MEGABYTES, b"\x00")

    checked_type = check_file_size_and_type(file_content, file_position=0)

    assert checked_type == file_type
    assert MAX_UPLOADED_FILE_BYTES == TEN_MEGABYTES


def test_check_raises_too_large_when_file_has_one_byte_more() -> None:
    allure.dynamic.story(ERROR_STORY)
    file_content = JPEG_START.ljust(TEN_MEGABYTES + 1, b"\x00")

    with pytest.raises(FileTooLargeError) as error_information:
        check_file_size_and_type(file_content, file_position=2)

    error = error_information.value
    assert (error.code, error.status) == ("file_too_large", 413)
    assert error.file_position == 2


def test_check_raises_too_large_first_when_type_is_wrong_too() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # The order of SECURITY §8: first the size, then the type.
    with pytest.raises(FileTooLargeError):
        check_file_size_and_type(b"x" * (TEN_MEGABYTES + 1), file_position=0)


def _catch_upload_error(
    file_contents: list[bytes], maximum_page_count: int = MAX_LETTER_PAGES
) -> UploadedFileError | None:
    try:
        check_uploaded_files(file_contents, maximum_page_count=maximum_page_count)
    except UploadedFileError as error:
        return error
    return None


def test_check_files_returns_type_and_pages_when_all_are_allowed() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    checked_files = check_uploaded_files(
        [JPEG_START, build_pdf(page_count=3), PNG_START, HEIC_START]
    )

    # The order is the order of the request.
    assert checked_files == [
        CheckedFile(UploadedFileType.JPEG, page_count=1),
        CheckedFile(UploadedFileType.PDF, page_count=3),
        CheckedFile(UploadedFileType.PNG, page_count=1),
        CheckedFile(UploadedFileType.HEIC, page_count=1),
    ]


@pytest.mark.parametrize("image_count", range(11))
def test_check_files_accepts_10_pages_when_images_and_pdfs_are_mixed(
    image_count: int,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    images = [JPEG_START] * image_count
    pdf_page_count = 10 - image_count
    pdfs = [build_pdf(pdf_page_count)] if pdf_page_count else []

    # The place of the PDF makes no difference.
    assert _catch_upload_error(images + pdfs) is None
    assert _catch_upload_error(pdfs + images) is None


@pytest.mark.parametrize("image_count", range(1, 10))
def test_check_files_raises_too_many_pages_when_mix_has_11_pages(
    image_count: int,
) -> None:
    allure.dynamic.story(ERROR_STORY)
    images = [JPEG_START] * image_count
    pdf = build_pdf(page_count=11 - image_count)

    errors = [_catch_upload_error([*images, pdf]), _catch_upload_error([pdf, *images])]

    # The cause is the file with page 11: the last one, in both orders.
    assert [type(error) for error in errors] == [TooManyPagesError] * 2
    assert [error.file_position for error in errors if error] == [image_count] * 2


@pytest.mark.parametrize(
    ("page_counts", "expected_position"),
    [([11], 0), ([5, 6], 1), ([10, 1], 1), ([4, 4, 4, 1], 2)],
)
def test_check_files_names_file_with_page_11_when_only_pdfs_are_sent(
    page_counts: list[int], expected_position: int
) -> None:
    allure.dynamic.story(ERROR_STORY)

    error = _catch_upload_error([build_pdf(count) for count in page_counts])

    assert error is not None
    assert (error.code, error.status) == ("too_many_pages", 422)
    assert error.file_position == expected_position


def test_check_files_reads_no_pdf_when_there_are_11_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    read_files: list[bytes] = []

    def count_pages(file_content: bytes) -> int:
        read_files.append(file_content)
        return 1

    monkeypatch.setattr(uploaded_file_checks, "count_pages_of_allowed_pdf", count_pages)

    error = _catch_upload_error([build_pdf()] * 11)

    assert type(error) is TooManyPagesError
    assert error.file_position == 10
    assert read_files == []


def test_check_files_reads_no_pdf_when_a_later_file_has_a_wrong_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    read_files: list[bytes] = []

    def count_pages(file_content: bytes) -> int:
        read_files.append(file_content)
        return 1

    monkeypatch.setattr(uploaded_file_checks, "count_pages_of_allowed_pdf", count_pages)

    error = _catch_upload_error([build_pdf(), b"invented text"])

    assert type(error) is UnsupportedFileTypeError
    assert error.file_position == 1
    assert read_files == []


@pytest.mark.parametrize(
    ("page_count", "maximum_page_count", "expected_error"),
    [(40, 40, type(None)), (41, 40, TooManyPagesError), (2, 1, TooManyPagesError)],
)
def test_check_files_uses_other_page_limit_when_caller_gives_one(
    page_count: int, maximum_page_count: int, expected_error: type[object]
) -> None:
    allure.dynamic.story(UPLOAD_STORY)

    # A knowledge source is one PDF and can be longer than a letter.
    error = _catch_upload_error([build_pdf(page_count)], maximum_page_count)

    assert type(error) is expected_error


@pytest.mark.parametrize(
    "file_type", [UploadedFileType.JPEG, UploadedFileType.PNG, UploadedFileType.HEIC]
)
def test_check_files_refuses_images_when_caller_allows_only_pdfs(
    file_type: UploadedFileType, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(UPLOAD_STORY)
    read_files: list[bytes] = []

    def count_pages(file_content: bytes) -> int:
        read_files.append(file_content)
        return 1

    monkeypatch.setattr(uploaded_file_checks, "count_pages_of_allowed_pdf", count_pages)

    with pytest.raises(UnsupportedFileTypeError) as error_information:
        check_uploaded_files(
            [build_pdf(), FILE_STARTS[file_type]],
            allowed_file_types={UploadedFileType.PDF},
        )

    # Like every wrong type, it is found before a PDF is read.
    assert error_information.value.file_position == 1
    assert read_files == []


def test_check_files_accepts_a_pdf_when_caller_allows_only_pdfs() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    checked_files = check_uploaded_files(
        [build_pdf(page_count=3)], allowed_file_types={UploadedFileType.PDF}
    )

    assert checked_files == [CheckedFile(UploadedFileType.PDF, page_count=3)]


def test_check_files_raises_invalid_pdf_when_one_pdf_is_dangerous() -> None:
    allure.dynamic.story(ERROR_STORY)
    dangerous_pdf = write_pdf(
        build_pdf_objects(catalog_entries=b"/OpenAction<</S/JavaScript>>")
    )

    error = _catch_upload_error([JPEG_START, build_pdf(), dangerous_pdf])

    assert error is not None
    assert (error.code, error.status) == ("invalid_pdf", 422)
    assert error.file_position == 2


def test_check_files_returns_nothing_when_list_is_empty() -> None:
    allure.dynamic.story(UPLOAD_STORY)

    assert check_uploaded_files([]) == []


@pytest.mark.parametrize(
    "error_class",
    [FileTooLargeError, UnsupportedFileTypeError, TooManyPagesError, InvalidPdfError],
)
def test_upload_error_is_an_app_error_and_text_hides_the_position(
    error_class: type[UploadedFileError],
) -> None:
    allure.dynamic.story(ERROR_STORY)

    error = error_class(file_position=7)

    # The answer of the API stays as it is; T-215 decides how it shows the
    # position.
    assert isinstance(error, AppException)
    assert "7" not in error.detail
