"""Unit tests: blocks become chunks for the search (RAG §5, MEMORY D-078).

All texts are invented. Most tests use small sizes, so that the texts stay
short: one token is four characters.
"""

import random

import allure
import pytest

from app.features.knowledge.plain_text_blocks import build_blocks_from_pages
from app.features.knowledge.text_blocks import (
    HeadingBlock,
    ListBlock,
    ListItem,
    ParagraphBlock,
    TableBlock,
    TableCell,
    TextBlock,
    build_whole_text,
)
from app.features.knowledge.text_chunking import (
    ChunkSizes,
    TextChunk,
    build_chunk_header,
    build_chunks,
    estimate_token_count,
)

pytestmark = [allure.feature("knowledge")]

CHUNK_STORY = "RAG §5.1"
SIZE_STORY = "RAG §5.2"
HEADER_STORY = "RAG §5.3"


def _create_sizes(target: int, maximum: int, overlap: int = 0) -> ChunkSizes:
    return ChunkSizes(target_tokens=target, max_tokens=maximum, overlap_tokens=overlap)


def _create_list(*texts: str) -> ListBlock:
    return ListBlock(items=tuple(ListItem(text=text) for text in texts))


def _read_contents(blocks: list[TextBlock], sizes: ChunkSizes) -> list[str]:
    return [chunk.content for chunk in build_chunks(blocks, sizes)]


# Sections and their titles.


def test_chunk_never_crosses_a_heading() -> None:
    allure.dynamic.story(CHUNK_STORY)

    chunks = build_chunks(
        [
            ParagraphBlock(text="Ohne Titel."),
            HeadingBlock(text="Hilfe", level=1),
            ParagraphBlock(text="Eins."),
            HeadingBlock(text="Leer", level=2),
            HeadingBlock(text="Voraussetzungen", level=2),
            ParagraphBlock(text="Zwei."),
            HeadingBlock(text="Kinder", level=3),
            ParagraphBlock(text="Drei."),
            HeadingBlock(text="Alter", level=4),
            ParagraphBlock(text="Vier."),
            HeadingBlock(text="Anlage", level=1),
            HeadingBlock(text="Muster", level=3),
            ParagraphBlock(text="Fünf."),
            HeadingBlock(text="Ende", level=2),
        ],
        _create_sizes(500, 800, 75),
    )

    assert [(chunk.section_title, chunk.content) for chunk in chunks] == [
        (None, "Ohne Titel."),
        ("Hilfe", "Eins."),
        ("Voraussetzungen", "Zwei."),
        ("Voraussetzungen › Kinder", "Drei."),
        ("Voraussetzungen › Alter", "Vier."),
        ("Muster", "Fünf."),
    ]
    # An overlap never crosses a heading either.
    assert all(chunk.repeated_character_count == 0 for chunk in chunks)


def test_section_title_of_a_long_heading_is_shortened() -> None:
    allure.dynamic.story(CHUNK_STORY)

    chunks = build_chunks(
        [
            HeadingBlock(text="Wort " * 29 + "Worte", level=2),
            ParagraphBlock(text="Eins."),
            HeadingBlock(text="Wort " * 30 + "Worte", level=2),
            ParagraphBlock(text="Zwei."),
            HeadingBlock(text="W" * 151, level=1),
            ParagraphBlock(text="Drei."),
        ],
        _create_sizes(500, 800),
    )

    assert [chunk.section_title for chunk in chunks] == [
        "Wort " * 29 + "Worte",
        ("Wort " * 30).strip() + "…",
        "W" * 150 + "…",
    ]


# Packing units.


def test_units_are_packed_until_the_target() -> None:
    allure.dynamic.story(CHUNK_STORY)

    # Each paragraph has 40 characters; two of them reach the target of 80.
    paragraphs: list[TextBlock] = [
        ParagraphBlock(text=letter * 39 + ".") for letter in "abcde"
    ]

    contents = _read_contents(paragraphs, _create_sizes(20, 40))

    assert contents == [
        f"{'a' * 39}.\n\n{'b' * 39}.",
        f"{'c' * 39}.\n\n{'d' * 39}.",
        f"{'e' * 39}.",
    ]


def test_unit_that_does_not_fit_starts_a_new_chunk() -> None:
    allure.dynamic.story(CHUNK_STORY)

    # 60 + 2 + 98 characters are the maximum of 160, one more is too many.
    first = ParagraphBlock(text="a" * 60)
    sizes = _create_sizes(20, 40)

    assert len(_read_contents([first, ParagraphBlock(text="b" * 98)], sizes)) == 1
    assert len(_read_contents([first, ParagraphBlock(text="b" * 99)], sizes)) == 2


def test_introduction_stays_with_its_list() -> None:
    allure.dynamic.story(CHUNK_STORY)

    blocks: list[TextBlock] = [
        ParagraphBlock(text="Zuerst ein Satz von hier."),
        ParagraphBlock(text="Sie brauchen:"),
        _create_list("Ausweis", "Foto"),
        ParagraphBlock(text="Bitte beachten Sie:"),
        ParagraphBlock(text="Die Frist ist kurz."),
        ParagraphBlock(text="Und:"),
    ]

    assert _read_contents(blocks, _create_sizes(8, 10)) == [
        "Zuerst ein Satz von hier.",
        "Sie brauchen:\n\n- Ausweis\n- Foto",
        "Bitte beachten Sie:\n\nDie Frist ist kurz.",
        "Und:",
    ]


def test_introduction_leaves_a_list_that_fits_only_alone() -> None:
    allure.dynamic.story(CHUNK_STORY)

    # The list has 38 characters, the maximum is 40.
    blocks: list[TextBlock] = [
        ParagraphBlock(text="Dazu:"),
        _create_list("a" * 17, "b" * 16),
    ]

    assert _read_contents(blocks, _create_sizes(8, 10)) == [
        "Dazu:",
        f"- {'a' * 17}\n- {'b' * 16}",
    ]


def test_legal_paragraph_stays_with_its_list_and_its_end() -> None:
    allure.dynamic.story(CHUNK_STORY)

    blocks: list[TextBlock] = [
        ParagraphBlock(text="Vorwort."),
        ParagraphBlock(text="(1) Wer hier"),
        _create_list("1. wohnt", "2. lebt"),
        ParagraphBlock(text="bekommt Hilfe."),
        ParagraphBlock(text="(2) Sonst nicht."),
    ]

    assert _read_contents(blocks, _create_sizes(12, 14)) == [
        "Vorwort.\n\n(1) Wer hier\n\n1. wohnt\n2. lebt\n\nbekommt Hilfe.",
        "(2) Sonst nicht.",
    ]


# Splitting a unit that is too large.


def test_large_legal_paragraph_is_split_at_its_blocks() -> None:
    allure.dynamic.story(CHUNK_STORY)

    blocks: list[TextBlock] = [
        ParagraphBlock(text="(1) Wer hier als Person"),
        _create_list("1. lange wohnt", "2. immer lebt"),
        ParagraphBlock(text="bekommt die Hilfe."),
    ]

    # The list stays whole, although it would fit partly into the first chunk.
    assert _read_contents(blocks, _create_sizes(10, 10)) == [
        "(1) Wer hier als Person",
        "1. lange wohnt\n2. immer lebt",
        "bekommt die Hilfe.",
    ]


def test_large_list_is_split_at_its_items() -> None:
    allure.dynamic.story(CHUNK_STORY)

    item = "Ein Ding. Noch eins"

    contents = _read_contents(
        [_create_list(item, item, item, item)], _create_sizes(11, 11)
    )

    assert contents == [f"- {item}\n- {item}", f"- {item}\n- {item}"]


def test_large_table_is_split_at_its_rows() -> None:
    allure.dynamic.story(CHUNK_STORY)

    rows = [("Alter", "Grenze"), ("bis 18", "immer"), ("bis 25", "selten")]
    table = TableBlock(
        rows=tuple(
            tuple(TableCell(text=text, is_header=position == 0) for text in row)
            for position, row in enumerate(rows)
        )
    )

    # Each row still has the names of its columns.
    assert _read_contents([table], _create_sizes(7, 8)) == [
        "Alter: bis 18; Grenze: immer",
        "Alter: bis 25; Grenze: selten",
    ]


def test_large_paragraph_is_split_at_its_sentences() -> None:
    allure.dynamic.story(CHUNK_STORY)

    text = "Nach § 10 Abs. 1 gilt das. Bis zum 18. Geburtstag geht es. Danach nicht."

    assert _read_contents([ParagraphBlock(text=text)], _create_sizes(8, 8)) == [
        "Nach § 10 Abs. 1 gilt das.",
        "Bis zum 18. Geburtstag geht es.",
        "Danach nicht.",
    ]


def test_large_sentence_is_split_at_its_words() -> None:
    allure.dynamic.story(CHUNK_STORY)

    text = "Eins zwei drei vier fünf sechs sieben acht"

    assert _read_contents([ParagraphBlock(text=text)], _create_sizes(4, 4)) == [
        "Eins zwei drei",
        "vier fünf sechs",
        "sieben acht",
    ]


def test_only_an_endless_word_is_cut() -> None:
    allure.dynamic.story(CHUNK_STORY)

    text = f"Davor {'x' * 40} danach"

    assert _read_contents([ParagraphBlock(text=text)], _create_sizes(4, 4)) == [
        "Davor",
        "x" * 16,
        "x" * 16,
        f"{'x' * 8} danach",
    ]


# The overlap.


def test_overlap_starts_at_a_sentence() -> None:
    allure.dynamic.story(SIZE_STORY)

    blocks: list[TextBlock] = [
        ParagraphBlock(text="Der erste Satz ist lang. Kurz ist er."),
        ParagraphBlock(text="Der zweite Teil kommt."),
    ]

    chunks = build_chunks(blocks, _create_sizes(9, 10, 4))

    assert chunks[1].content == "Kurz ist er.\n\nDer zweite Teil kommt."
    assert chunks[1].repeated_character_count == len("Kurz ist er.\n\n")


def test_overlap_starts_at_a_word_when_the_sentence_is_too_long() -> None:
    allure.dynamic.story(SIZE_STORY)

    blocks: list[TextBlock] = [
        ParagraphBlock(text="Der erste Satz ist sehr lang geworden."),
        ParagraphBlock(text="Der zweite Teil."),
    ]

    chunks = build_chunks(blocks, _create_sizes(9, 10, 5))

    # "lang geworden." has 14 of 20 characters, "sehr" fits too.
    assert chunks[1].content == "sehr lang geworden.\n\nDer zweite Teil."


def test_overlap_gets_shorter_for_a_large_unit() -> None:
    allure.dynamic.story(SIZE_STORY)

    blocks: list[TextBlock] = [
        ParagraphBlock(text="Der erste Satz ist lang. Kurz ist er."),
        ParagraphBlock(text="b" * 30),
        ParagraphBlock(text="c" * 40),
    ]

    chunks = build_chunks(blocks, _create_sizes(9, 10, 4))

    # 8 characters are free beside the second unit, and none beside the third.
    assert [chunk.content for chunk in chunks[1:]] == [
        f"ist er.\n\n{'b' * 30}",
        "c" * 40,
    ]


def test_overlap_never_repeats_a_whole_chunk_or_a_part_of_a_word() -> None:
    allure.dynamic.story(SIZE_STORY)

    blocks: list[TextBlock] = [
        ParagraphBlock(text="Sehr kurz."),
        ParagraphBlock(text="b" * 29),
        ParagraphBlock(text="Ende."),
    ]

    chunks = build_chunks(blocks, _create_sizes(5, 10, 4))

    # 9 characters are free beside the second unit, one less than "Sehr kurz."
    assert [chunk.content for chunk in chunks] == [
        "Sehr kurz.",
        f"kurz.\n\n{'b' * 29}",
        "Ende.",
    ]


# Pages, sizes and the header.


def test_page_number_is_the_page_of_the_new_text() -> None:
    allure.dynamic.story("RAG §4")

    blocks = build_blocks_from_pages(
        [
            "Der erste Satz steht hier. Der zweite geht",
            "weiter. Der dritte Satz.\n- Ding",
        ]
    )

    chunks = build_chunks(blocks, _create_sizes(7, 9, 3))

    # The third chunk starts with words of page 1 and 2, but they are repeated.
    assert [(chunk.page_number, chunk.content) for chunk in chunks] == [
        (1, "Der erste Satz steht hier."),
        (1, "steht hier. Der zweite geht weiter."),
        (2, "geht weiter. Der dritte Satz."),
        (2, "dritte Satz.\n\n- Ding"),
    ]


def test_page_number_changes_inside_a_long_sentence() -> None:
    allure.dynamic.story("RAG §4")

    blocks = build_blocks_from_pages(["eins zwei", "drei vier", "fünf sechs sieben"])

    chunks = build_chunks(blocks, _create_sizes(3, 3))

    assert [(chunk.page_number, chunk.content) for chunk in chunks] == [
        (1, "eins zwei"),
        (2, "drei vier"),
        (3, "fünf sechs"),
        (3, "sieben"),
    ]


@pytest.mark.parametrize(
    ("text", "token_count"), [("", 0), ("a", 1), ("aaaa", 1), ("aaaaa", 2)]
)
def test_token_count_is_rounded_up(text: str, token_count: int) -> None:
    allure.dynamic.story(SIZE_STORY)

    assert estimate_token_count(text) == token_count


@pytest.mark.parametrize(
    ("parts", "header"),
    [
        (
            ("Amt", "Merkblatt", "Fristen › Kinder"),
            "Amt · Merkblatt · Fristen › Kinder",
        ),
        (("Amt", "Merkblatt", None), "Amt · Merkblatt"),
        (("Amt", "", "Fristen"), "Amt · Fristen"),
        ((None, " Merkblatt ", " "), "Merkblatt"),
        ((None, None, None), ""),
    ],
)
def test_chunk_header_leaves_out_an_empty_part(
    parts: tuple[str | None, str | None, str | None], header: str
) -> None:
    allure.dynamic.story(HEADER_STORY)

    assert build_chunk_header(*parts) == header


def test_chunk_hides_its_text_in_repr() -> None:
    allure.dynamic.story("RULES §8")

    chunks = build_chunks(
        [HeadingBlock(text="Geheim", level=2), ParagraphBlock(text="Geheim")],
        _create_sizes(500, 800),
    )

    assert "Geheim" not in repr(chunks)


# No text is lost.


def _create_random_text(generator: random.Random) -> str:
    words = ["Antrag", "gilt", "§ 10 Abs. 1", "z. B.", "18.", "Kind", "der", "50 €"]
    if generator.random() < 0.1:
        words.append("x" * generator.randint(50, 900))
    return " ".join(
        " ".join(generator.choices(words, k=generator.randint(1, 25)))
        + generator.choice([".", ":", "!", ""])
        for _ in range(generator.randint(1, 12))
    )


def _create_random_blocks(generator: random.Random) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    for _ in range(generator.randint(1, 25)):
        text = _create_random_text(generator)
        match generator.randint(0, 5):
            case 0:
                blocks.append(HeadingBlock(text=text, level=generator.randint(1, 4)))
            case 1:
                items = tuple(
                    ListItem(
                        text=_create_random_text(generator),
                        depth=generator.randint(0, 3),
                    )
                    for _ in range(generator.randint(1, 8))
                )
                blocks.append(ListBlock(items=items))
            case 2:
                cells = [
                    TableCell(text=_create_random_text(generator), is_header=row == 0)
                    for row in range(generator.randint(1, 5))
                ]
                blocks.append(TableBlock(rows=tuple((cell, cell) for cell in cells)))
            case 3:
                number = generator.randint(1, 20)
                blocks.append(ParagraphBlock(text=f"({number}) {text}"))
            case _:
                blocks.append(ParagraphBlock(text=text.replace("! ", "!\n")))
    return blocks


def _remove_spaces(text: str) -> str:
    return "".join(text.split())


def _check_chunks(chunks: list[TextChunk], sizes: ChunkSizes) -> None:
    for position, chunk in enumerate(chunks):
        assert chunk.token_count == estimate_token_count(chunk.content)
        assert chunk.token_count <= sizes.max_tokens
        # No chunk has only repeated text.
        assert chunk.content[chunk.repeated_character_count :].strip()
        repeated_text = chunk.content[: chunk.repeated_character_count].rstrip()
        assert len(repeated_text) <= sizes.overlap_tokens * 4
        if repeated_text:
            assert chunks[position - 1].content.endswith(repeated_text)
            assert chunks[position - 1].section_title == chunk.section_title


@pytest.mark.parametrize(
    "sizes",
    [
        _create_sizes(500, 800, 75),
        _create_sizes(50, 80, 10),
        _create_sizes(20, 20, 19),
        _create_sizes(1, 1),
    ],
    ids=["real", "small", "tight", "smallest"],
)
def test_chunks_lose_no_text(sizes: ChunkSizes) -> None:
    allure.dynamic.story(CHUNK_STORY)

    # A fixed seed: the same documents in every run.
    generator = random.Random(181)  # noqa: S311
    for _ in range(150):
        blocks = _create_random_blocks(generator)
        chunks = build_chunks(blocks, sizes)

        _check_chunks(chunks, sizes)
        new_text = "".join(
            chunk.content[chunk.repeated_character_count :] for chunk in chunks
        )
        texts = [block for block in blocks if not isinstance(block, HeadingBlock)]
        assert _remove_spaces(new_text) == _remove_spaces(build_whole_text(texts))
