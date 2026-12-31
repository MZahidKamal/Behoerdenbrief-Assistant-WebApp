"""Unit tests: the committed law pages and text blocks of the seed (T-192).

A wrong statement in a text cannot be found by a test. But the tests find a
text without a source, a section that no crawled page holds, a forgotten link
or date, and a number that changes every year.
"""

import re
from collections import Counter
from pathlib import Path

import allure
import pytest

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.features.knowledge.plain_text_blocks import build_blocks_from_text
from app.features.knowledge.text_blocks import HeadingBlock
from app.initial_data_seed import load_initial_data
from app.initial_knowledge_sources import InitialTextBlock, InitialWebPage

pytestmark = [allure.feature("knowledge"), allure.story("RAG §3.2")]

INITIAL_DATA = load_initial_data(DEFAULT_SEED_FILE_PATH)
TEXT_FOLDER = DEFAULT_SEED_FILE_PATH.parent / "texts"

MAXIMUM_WEB_PAGES = 63

# The folder of each law on www.gesetze-im-internet.de.
LAW_FOLDERS = {
    "SGB I": "sgb_1",
    "SGB II": "sgb_2",
    "SGB III": "sgb_3",
    "SGB V": "sgb_5",
    "SGB X": "sgb_10",
    "SGG": "sgg",
    "VwGO": "vwgo",
    "WoGG": "wogg",
    "WoFG": "wofg",
    "EStG": "estg",
    "BKGG": "bkgg_1996",
    "AO": "ao_1977",
}
_LAW_NAMES = "|".join(sorted(LAW_FOLDERS, key=len, reverse=True))
SECTION_PATTERN = re.compile(rf"§ (\d+[a-z]?) ({_LAW_NAMES})(?![A-Za-z])")

SOURCES_HEADING = "Rechtsgrundlagen und amtliche Seite"
DATE_SENTENCE = "Das Gesetz wurde am 31. Dezember 2026 gelesen."

# These sites are only a link for the reader, never a page for the crawler.
OFFICIAL_LINK_PATTERN = re.compile(
    r"https://(?:www\.tk\.de|www\.arbeitsagentur\.de|www\.bmwsb\.bund\.de"
    r"|verwaltung\.bund\.de)/\S+"
)

# Amounts and shares that the named section itself fixes.
FIXED_NUMBERS = {
    "10 Prozent",  # § 27 WoGG
    "15 Prozent",  # § 27 WoGG
    "30 Prozent",  # § 31a SGB II, § 32 SGB II
    "1 Prozent",  # § 62 SGB V
    "2 Prozent",  # § 62 SGB V
    "50 Euro",  # § 41a SGB II
    "600 Euro",  # § 6a BKGG
    "900 Euro",  # § 6a BKGG
}

# Words of a duty, a right, a deadline or a consequence.
DUTY_PATTERN = re.compile(
    r"\b(?:muss|müssen|darf|dürfen|innerhalb|spätestens|gekürzt|Sperrzeit"
    r"|zurückgezahlt|Anspruch)\b"
)

each_text = pytest.mark.parametrize(
    "text_block",
    INITIAL_DATA.text_blocks,
    ids=[text.seed_key for text in INITIAL_DATA.text_blocks],
)
each_page = pytest.mark.parametrize(
    "web_page",
    INITIAL_DATA.web_pages,
    ids=[page.seed_key for page in INITIAL_DATA.web_pages],
)


def _join_lines(text: str) -> str:
    return " ".join(text.split())


def _split_paragraphs(text: str) -> list[str]:
    return [_join_lines(paragraph) for paragraph in re.split(r"\n\s*\n", text)]


def _build_page_url(section_number: str, law_name: str) -> str:
    return (
        "https://www.gesetze-im-internet.de/"
        f"{LAW_FOLDERS[law_name]}/__{section_number}.html"
    )


def test_seed_file_names_every_file_of_the_text_folder() -> None:
    # Act
    file_names = {path.name for path in TEXT_FOLDER.iterdir()}

    # Assert: a forgotten file would never reach the database.
    seed_file_content = DEFAULT_SEED_FILE_PATH.read_text(encoding="utf-8")
    named_files = re.findall(r'^text_file = "texts/(.+)"$', seed_file_content, re.M)
    assert Counter(named_files) == Counter(file_names)


def test_each_authority_has_its_texts_and_pages() -> None:
    # Act
    text_counts = Counter(text.authority for text in INITIAL_DATA.text_blocks)
    page_counts = Counter(page.authority for page in INITIAL_DATA.web_pages)

    # Assert
    assert len(INITIAL_DATA.authorities) == 6
    for authority in INITIAL_DATA.authorities:
        assert 2 <= text_counts[authority.seed_key] <= 4
        assert 6 <= page_counts[authority.seed_key] <= 14
    assert len(INITIAL_DATA.web_pages) <= MAXIMUM_WEB_PAGES


@each_page
def test_page_is_the_single_section_of_its_title(web_page: InitialWebPage) -> None:
    # Act: the title starts with the section, such as `§ 60 SGB I: …`.
    section = SECTION_PATTERN.match(web_page.title)

    # Assert: never an index and never a whole law.
    assert section is not None
    section_number, law_name = section.groups()
    assert web_page.source_url == _build_page_url(section_number, law_name)
    short_law_name = LAW_FOLDERS[law_name].split("_19")[0].replace("_", "-")
    assert web_page.seed_key.endswith(f":{short_law_name}-{section_number}")


@each_text
def test_text_has_150_to_400_words(text_block: InitialTextBlock) -> None:
    # Act
    words = [
        word
        for word in text_block.text_content.split()
        if not word.startswith("https://")
    ]

    # Assert
    assert 150 <= len(words) <= 400


@each_text
def test_text_names_exactly_the_sections_that_it_uses(
    text_block: InitialTextBlock,
) -> None:
    # Arrange
    body, sources = _join_lines(text_block.text_content).split(SOURCES_HEADING)

    # Act
    used_sections = set(SECTION_PATTERN.findall(body))
    named_sections = SECTION_PATTERN.findall(sources)

    # Assert: no section sign stays without a law that the test knows.
    assert used_sections
    assert Counter(named_sections) == Counter(used_sections)
    assert body.count("§") == len(SECTION_PATTERN.findall(body))
    assert sources.count("§") == len(named_sections)


@each_text
def test_text_uses_only_sections_that_the_crawler_reads(
    text_block: InitialTextBlock,
) -> None:
    # Arrange: a page that is read again shows when its section changes.
    crawled_urls = {page.source_url for page in INITIAL_DATA.web_pages}

    # Act
    used_urls = {
        _build_page_url(section_number, law_name)
        for section_number, law_name in SECTION_PATTERN.findall(
            _join_lines(text_block.text_content)
        )
    }

    # Assert
    assert used_urls <= crawled_urls


@each_text
def test_text_with_a_duty_names_its_section(text_block: InitialTextBlock) -> None:
    # Arrange
    body = text_block.text_content.split(SOURCES_HEADING)[0]

    # Act
    paragraphs_without_section = [
        paragraph
        for paragraph in _split_paragraphs(body)
        if len(paragraph.split()) > 10
        and DUTY_PATTERN.search(paragraph)
        and "§" not in paragraph
    ]

    # Assert
    assert paragraphs_without_section == []


@each_text
def test_text_ends_with_the_official_page_and_the_date(
    text_block: InitialTextBlock,
) -> None:
    # Act
    sources = _join_lines(text_block.text_content).split(SOURCES_HEADING)[1]

    # Assert: one link, and the text says what the reader finds there.
    [link] = re.findall(r"https?://\S+", text_block.text_content)
    assert OFFICIAL_LINK_PATTERN.fullmatch(link)
    assert link in sources
    assert "Alle Einzelheiten" in sources
    assert "auf der amtlichen Seite" in sources
    assert sources.endswith(DATE_SENTENCE)


@each_text
def test_text_has_no_number_that_changes_every_year(
    text_block: InitialTextBlock,
) -> None:
    # Act
    numbers = re.findall(
        r"[\d.,]+ (?:Euro|Prozent)|[\d.,]+ ?[€%]", _join_lines(text_block.text_content)
    )

    # Assert
    assert set(numbers) <= FIXED_NUMBERS


@each_text
def test_text_explains_the_new_name_of_the_benefit(
    text_block: InitialTextBlock,
) -> None:
    # Act
    text = _join_lines(text_block.text_content)

    # Assert: the first time with the old name, because letters can still use it.
    if "Grundsicherungsgeld" in text:
        first_place = text.index("Grundsicherungsgeld")
        assert text[first_place:].startswith("Grundsicherungsgeld (früher Bürgergeld)")
    assert text.count("Bürgergeld") == text.count("(früher Bürgergeld)")


@each_text
def test_text_has_no_placeholder(text_block: InitialTextBlock) -> None:
    # Act and assert
    assert not re.search(
        r"[\[\]<>{}…]|\.\.\.|\b(?:TODO|TBD|XXX|Lorem|Mustermann|Platzhalter)\b",
        text_block.text_content,
    )


@each_text
def test_headings_of_the_text_are_found_by_our_reader(
    text_block: InitialTextBlock,
) -> None:
    # Arrange: a heading is a short line of its own without a point.
    expected_headings = [
        paragraph
        for paragraph in re.split(r"\n\s*\n", text_block.text_content)
        if "\n" not in paragraph and not paragraph.endswith((".", ":"))
    ]

    # Act
    found_headings = [
        block.text
        for block in build_blocks_from_text(text_block.text_content)
        if isinstance(block, HeadingBlock)
    ]

    # Assert
    assert len(expected_headings) >= 4
    assert found_headings == expected_headings


def test_image_gets_the_text_files() -> None:
    # Arrange: the image copies the whole folder `seed`.
    server_folder: Path = DEFAULT_SEED_FILE_PATH.parent.parent
    ignore_rules = (server_folder / ".dockerignore").read_text(encoding="utf-8")
    dockerfile = (server_folder / "Dockerfile").read_text(encoding="utf-8")

    # Assert: no rule leaves out the folder or a `.txt` file.
    assert re.search(r"^COPY .*\bseed \./seed$", dockerfile, re.M)
    assert not re.search(r"^(?!#).*(?:seed|txt|\*\*$)", ignore_rules, re.M)
