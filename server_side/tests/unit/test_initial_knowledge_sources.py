"""Unit tests: the rules of the knowledge sources in the seed file (T-192).

The texts themselves are checked in `test_seed_texts.py`, the inserted rows in
`tests/integration/test_seed_knowledge_sources.py`.
"""

import os
import sys
from pathlib import Path
from typing import Any

import allure
import pytest
from pydantic import ValidationError

from tests.support.seed_content import (
    INVENTED_PAGE_URL,
    INVENTED_TEXT,
    INVENTED_TEXT_FILE,
    build_authority_entry,
    build_seed_content,
    build_text_block_entry,
    build_web_page_entry,
    check_seed_content,
    write_seed_text,
)

pytestmark = [allure.feature("knowledge")]

SEED_SOURCES_STORY = "RAG §3.2"
SEED_DATA_STORY = "DATA_MODEL §12"

ErrorPlace = tuple[int | str, ...]


def _read_errors(
    content: dict[str, Any], seed_folder: Path
) -> list[tuple[ErrorPlace, str]]:
    # The place and the message of every broken rule.
    with pytest.raises(ValidationError) as error_information:
        check_seed_content(content, seed_folder)
    return [
        (error["loc"], error["msg"])
        for error in error_information.value.errors(include_url=False)
    ]


def test_seed_file_accepts_a_page_and_a_text(tmp_path: Path) -> None:
    allure.dynamic.story(SEED_SOURCES_STORY)

    # Arrange
    write_seed_text(tmp_path, f"\n{INVENTED_TEXT}\n\n")

    # Act
    initial_data = check_seed_content(
        build_seed_content(
            web_pages=[build_web_page_entry()], text_blocks=[build_text_block_entry()]
        ),
        tmp_path,
    )

    # Assert: the text is the content of the file, without its outer lines.
    assert [page.source_url for page in initial_data.web_pages] == [INVENTED_PAGE_URL]
    assert [text.text_content for text in initial_data.text_blocks] == [INVENTED_TEXT]


@pytest.mark.parametrize(
    "refused_url",
    [
        pytest.param("https://www.arbeitsagentur.de/a", id="site_that_forbids_robots"),
        pytest.param("https://www.tk.de/a", id="site_that_is_not_cleared"),
        pytest.param("https://gesetze-im-internet.de/a", id="without_www"),
        pytest.param("https://a.www.gesetze-im-internet.de/a", id="subdomain"),
        pytest.param("https://www.gesetze-im-internet.de.example.com/a", id="longer"),
        pytest.param("https://www-gesetze-im-internet.de/a", id="similar_name"),
        pytest.param("https://www.gesetze-im-lnternet.de/a", id="similar_letter"),
        pytest.param("https://www.gesetze-im-intern\u0435t.de/a", id="cyrillic_letter"),
        pytest.param("https://example.com/www.gesetze-im-internet.de", id="in_path"),
        pytest.param("https://www.gesetze-im-internet.de@example.com/a", id="as_user"),
        pytest.param("https://a@www.gesetze-im-internet.de/a", id="user_part"),
        pytest.param("https://a:b@www.gesetze-im-internet.de/a", id="user_password"),
        pytest.param("https://example.com\\@www.gesetze-im-internet.de/", id="slash"),
        pytest.param("https://www.gesetze-im-internet.de:8443/a", id="other_port"),
        pytest.param("https://www.gesetze-im-internet.de:443/a", id="usual_port"),
        pytest.param("http://www.gesetze-im-internet.de/a", id="http"),
        pytest.param("ftp://www.gesetze-im-internet.de/a", id="ftp"),
        pytest.param("//www.gesetze-im-internet.de/a", id="no_scheme"),
        pytest.param("www.gesetze-im-internet.de/a", id="only_host"),
        pytest.param("https://WWW.gesetze-im-internet.de/a", id="capital_letters"),
        pytest.param("https://www.gesetze-im-internet.de./a", id="dot_after_host"),
        pytest.param("https://www.gesetze-im-internet.de/a#b", id="fragment"),
        pytest.param(" https://www.gesetze-im-internet.de/a", id="space_first"),
        pytest.param("https://www.gesetze-im-internet.de/a\n", id="line_break_last"),
        pytest.param("https://www.gesetze-im-internet.de%2Eexample.com/", id="encoded"),
        pytest.param("", id="empty"),
    ],
)
def test_seed_file_refuses_every_page_of_another_host(
    refused_url: str, tmp_path: Path
) -> None:
    allure.dynamic.story("SECURITY §12")

    # Arrange
    content = build_seed_content(
        web_pages=[build_web_page_entry(source_url=refused_url)]
    )

    # Act
    errors = _read_errors(content, tmp_path)

    # Assert: the address itself is refused, and nothing else is wrong.
    assert [place for place, _ in errors] == [("web_pages", 0, "source_url")]


@pytest.mark.parametrize(
    "wrong_text_file",
    [
        "",
        "invented.txt",
        "texts/invented.md",
        "texts/Invented.txt",
        "texts/sub/invented.txt",
        "texts/../invented.txt",
        "../texts/invented.txt",
        "texts\\invented.txt",
        "/texts/invented.txt",
        "C:/texts/invented.txt",
        "texts/invented.txt\n",
        5,
    ],
)
def test_seed_file_refuses_a_text_file_with_a_wrong_name(
    wrong_text_file: object, tmp_path: Path
) -> None:
    allure.dynamic.story("SECURITY §12")

    # Arrange: files wait at some of these places, so only the name is wrong.
    write_seed_text(tmp_path)
    write_seed_text(tmp_path, text_file="invented.txt")
    write_seed_text(tmp_path, text_file="texts/sub/invented.txt")
    content = build_seed_content(
        text_blocks=[build_text_block_entry(text_file=wrong_text_file)]
    )

    # Act and assert
    assert _read_errors(content, tmp_path) == [
        (
            ("text_blocks", 0, "text_file"),
            "Value error, A text file has the form `texts/<name>.txt`.",
        )
    ]


def _link_folder(link_path: Path, target_folder: Path) -> None:
    # Windows allows a junction to every user, but not a symbolic link.
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target_folder), str(link_path))
    else:
        os.symlink(target_folder, link_path, target_is_directory=True)


def test_seed_file_refuses_a_text_file_behind_a_link(tmp_path: Path) -> None:
    allure.dynamic.story("SECURITY §12")

    # Arrange: the folder `texts` is only a link to a place outside.
    seed_folder = tmp_path / "seed"
    seed_folder.mkdir()
    write_seed_text(tmp_path / "outside")
    _link_folder(seed_folder / "texts", tmp_path / "outside" / "texts")
    assert (seed_folder / INVENTED_TEXT_FILE).is_file()

    # Act
    errors = _read_errors(
        build_seed_content(text_blocks=[build_text_block_entry()]), seed_folder
    )

    # Assert
    assert errors == [
        (
            ("text_blocks", 0, "text_file"),
            "Value error, The text file is outside the seed folder.",
        )
    ]


def test_seed_file_refuses_a_missing_text_file(tmp_path: Path) -> None:
    allure.dynamic.story(SEED_SOURCES_STORY)

    # Act and assert
    assert _read_errors(
        build_seed_content(text_blocks=[build_text_block_entry()]), tmp_path
    ) == [
        (
            ("text_blocks", 0, "text_file"),
            "Value error, The text file cannot be read.",
        )
    ]


def test_seed_file_refuses_a_text_file_that_is_no_utf_8(tmp_path: Path) -> None:
    allure.dynamic.story(SEED_SOURCES_STORY)

    # Arrange
    write_seed_text(tmp_path)
    (tmp_path / INVENTED_TEXT_FILE).write_bytes("Behörde".encode("latin-1"))

    # Act and assert
    assert _read_errors(
        build_seed_content(text_blocks=[build_text_block_entry()]), tmp_path
    ) == [
        (
            ("text_blocks", 0, "text_file"),
            "Value error, The text file cannot be read.",
        )
    ]


@pytest.mark.parametrize("empty_text", ["", " \n\n\t"], ids=["empty", "only_spaces"])
def test_seed_file_refuses_an_empty_text_file(empty_text: str, tmp_path: Path) -> None:
    allure.dynamic.story(SEED_SOURCES_STORY)

    # Arrange
    write_seed_text(tmp_path, empty_text)

    # Act and assert
    assert _read_errors(
        build_seed_content(text_blocks=[build_text_block_entry()]), tmp_path
    ) == [
        (
            ("text_blocks", 0, "text_file"),
            "String should have at least 1 character",
        )
    ]


@pytest.mark.parametrize(
    ("section", "entry"),
    [
        ("authorities", build_authority_entry(alternative_name="Typing mistake")),
        ("web_pages", build_web_page_entry(alternative_name="Typing mistake")),
        ("web_pages", build_web_page_entry(text_file=INVENTED_TEXT_FILE)),
        ("text_blocks", build_text_block_entry(alternative_name="Typing mistake")),
        ("text_blocks", build_text_block_entry(source_url=INVENTED_PAGE_URL)),
        ("text_blocks", build_text_block_entry(text_content="Not from a file")),
    ],
)
def test_seed_file_refuses_an_unknown_key_of_an_entry(
    section: str, entry: dict[str, Any], tmp_path: Path
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    write_seed_text(tmp_path)
    content = build_seed_content() | {section: [entry]}

    # Act
    errors = _read_errors(content, tmp_path)

    # Assert
    assert [message for _, message in errors] == ["Extra inputs are not permitted"]


@pytest.mark.parametrize(
    ("section", "entry", "key"),
    [
        ("authorities", build_authority_entry(), "seed_key"),
        ("web_pages", build_web_page_entry(), "seed_key"),
        ("web_pages", build_web_page_entry(), "authority"),
        ("web_pages", build_web_page_entry(), "title"),
        ("web_pages", build_web_page_entry(), "source_url"),
        ("text_blocks", build_text_block_entry(), "text_file"),
    ],
)
def test_seed_file_refuses_an_entry_without_a_needed_key(
    section: str, entry: dict[str, Any], key: str, tmp_path: Path
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    write_seed_text(tmp_path)
    entry_without_key = {name: entry[name] for name in entry.keys() - {key}}
    content = build_seed_content() | {section: [entry_without_key]}

    # Act and assert
    assert _read_errors(content, tmp_path) == [((section, 0, key), "Field required")]


@pytest.mark.parametrize(
    ("section", "entry"),
    [
        ("authorities", build_authority_entry("jobcenter")),
        ("authorities", build_authority_entry("source:jobcenter:page")),
        ("authorities", build_authority_entry("authority:Jobcenter")),
        ("authorities", build_authority_entry("authority:jobcenter\n")),
        ("authorities", build_authority_entry("authority:" + "a" * 91)),
        ("web_pages", build_web_page_entry("authority:jobcenter")),
        ("web_pages", build_web_page_entry("source:jobcenter")),
        ("web_pages", build_web_page_entry("source:jobcenter:" + "a" * 84)),
        ("text_blocks", build_text_block_entry("source:jobcenter:ä")),
    ],
)
def test_seed_file_refuses_a_seed_key_with_a_wrong_form(
    section: str, entry: dict[str, Any], tmp_path: Path
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    write_seed_text(tmp_path)
    content = build_seed_content() | {section: [entry]}

    # Act
    errors = _read_errors(content, tmp_path)

    # Assert
    assert [place for place, _ in errors] == [(section, 0, "seed_key")]


OTHER_AUTHORITY = build_authority_entry(
    "authority:wohnungsamt", display_name="Wohnungsamt"
)


@pytest.mark.parametrize(
    ("changed_content", "expected_message"),
    [
        pytest.param(
            {
                "authorities": [
                    build_authority_entry(),
                    build_authority_entry(display_name="Other"),
                ]
            },
            "The seed file has a seed key twice: ['authority:jobcenter']",
            id="key_of_two_authorities",
        ),
        pytest.param(
            {
                "web_pages": [build_web_page_entry("source:jobcenter:same")],
                "text_blocks": [build_text_block_entry("source:jobcenter:same")],
            },
            "The seed file has a seed key twice: ['source:jobcenter:same']",
            id="key_of_a_page_and_a_text",
        ),
        pytest.param(
            {
                "authorities": [
                    build_authority_entry(),
                    build_authority_entry("authority:other", display_name="JOBCENTER"),
                ]
            },
            "The seed file has the name of an authority twice: ['jobcenter']",
            id="name_in_other_case",
        ),
        pytest.param(
            {
                "web_pages": [
                    build_web_page_entry("source:jobcenter:one"),
                    build_web_page_entry("source:jobcenter:two", title="Other"),
                ]
            },
            "The seed file has an address of an authority twice: "
            f"[('authority:jobcenter', '{INVENTED_PAGE_URL}')]",
            id="address",
        ),
        pytest.param(
            {
                "text_blocks": [
                    build_text_block_entry("source:jobcenter:one"),
                    build_text_block_entry("source:jobcenter:two"),
                ]
            },
            "The seed file has a text title of an authority twice: "
            "[('authority:jobcenter', 'Invented text')]",
            id="title_of_a_text",
        ),
        pytest.param(
            {
                "web_pages": [
                    build_web_page_entry(
                        "source:wohnungsamt:page", authority="authority:wohnungsamt"
                    )
                ]
            },
            "The authority of source:wohnungsamt:page is unknown.",
            id="unknown_authority",
        ),
        pytest.param(
            {
                "authorities": [build_authority_entry(), OTHER_AUTHORITY],
                "text_blocks": [
                    build_text_block_entry("source:wohnungsamt:text"),
                ],
            },
            "The key source:wohnungsamt:text names another authority.",
            id="key_of_another_authority",
        ),
    ],
)
def test_seed_file_refuses_entries_that_do_not_fit_together(
    changed_content: dict[str, Any], expected_message: str, tmp_path: Path
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    write_seed_text(tmp_path)

    # Act
    errors = _read_errors(build_seed_content() | changed_content, tmp_path)

    # Assert
    assert errors == [((), f"Value error, {expected_message}")]


def test_seed_file_accepts_one_address_for_two_authorities(tmp_path: Path) -> None:
    allure.dynamic.story(SEED_SOURCES_STORY)

    # Act: several authorities can need the same section of a law.
    initial_data = check_seed_content(
        build_seed_content(
            authorities=[build_authority_entry(), OTHER_AUTHORITY],
            web_pages=[
                build_web_page_entry(),
                build_web_page_entry(
                    "source:wohnungsamt:page", authority="authority:wohnungsamt"
                ),
            ],
        ),
        tmp_path,
    )

    # Assert
    assert [page.authority for page in initial_data.web_pages] == [
        "authority:jobcenter",
        "authority:wohnungsamt",
    ]
