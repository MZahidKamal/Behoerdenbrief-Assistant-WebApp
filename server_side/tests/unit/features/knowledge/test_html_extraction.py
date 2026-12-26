"""Unit tests: the main text of an HTML page (RAG §4 step 2, MEMORY D-078).

All pages are invented. They have the structure of real official pages.
"""

import logging
import socket
from pathlib import Path

import allure
import pytest

from app.features.knowledge.html_extraction import (
    MIN_EXPECTED_CHARACTERS,
    MIN_EXPECTED_TEXT_SHARE,
    ExtractedPage,
    extract_html_page,
)
from app.features.knowledge.text_blocks import build_whole_text

pytestmark = [allure.feature("knowledge")]

EXTRACTION_STORY = "RAG §4"
SECURITY_STORY = "SECURITY §10"


def _extract(html: str) -> ExtractedPage:
    return extract_html_page(html.encode(), "utf-8")


def _read(main_part: str) -> str:
    """Read the main part of a page as one text."""
    return build_whole_text(_extract(f"<main>{main_part}</main>").blocks)


# The main part of a page.


@pytest.mark.parametrize(
    "main_part",
    [
        "<main><h1>Hilfe</h1><p>Die Frist ist ein Monat.</p></main>",
        "<div role=main><h1>Hilfe</h1><p>Die Frist ist ein Monat.</p></div>",
        "<article><h1>Hilfe</h1><p>Die Frist ist ein Monat.</p></article>",
        # Two marked parts: the longer one counts.
        "<div role=main>Kurz.</div>"
        "<main><h1>Hilfe</h1><p>Die Frist ist ein Monat.</p></main>",
        # One inside the other.
        "<main><h1>Hilfe</h1><div role=main><p>Die Frist ist ein Monat.</p></div>"
        "</main>",
    ],
    ids=["main", "role", "article", "two", "nested"],
)
def test_extraction_reads_only_the_main_part(main_part: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    page = _extract(
        f"<body><div>Wir nutzen Cookies.</div>{main_part}<p>Impressum.</p></body>"
    )

    assert build_whole_text(page.blocks) == "# Hilfe\n\nDie Frist ist ein Monat."


def test_extraction_reads_a_page_without_a_main_part_as_a_whole() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    page = _extract(
        "<body><header><a href=/>Amt</a> Service</header>"
        "<header><h1>Musterhilfe</h1><p>Stand 2026</p></header>"
        "<nav><p>Menü.</p></nav><article><p>Eins.</p></article>"
        "<article><p>Zwei.</p></article><aside><p>Werbung.</p></aside>"
        "<div role=dialog><p>Cookies.</p></div><footer><p>Impressum.</p></footer>"
        "</body>"
    )

    assert build_whole_text(page.blocks) == (
        "# Musterhilfe\n\nStand 2026\n\nEins.\n\nZwei."
    )


def test_extraction_reads_a_law_page_with_all_its_numbers() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    # No main part, numbers in `<dt>`, and text after the inner list.
    page = _extract(
        "<body><div><a href=x>zurück</a> <a href=y>weiter</a></div>"
        "<h1>Mustergesetz (MuG)<br><span>§ 7</span> <span>Muster</span></h1>"
        "<div><div>(1) Die Hilfe gibt es, wenn die Person"
        "<dl><dt>1.</dt><dd><div>hier wohnt oder</div></dd>"
        "<dt>2.</dt><dd><div>zur Vermeidung<dl><dt>a)</dt><dd>einer Härte oder</dd>"
        "<dt>b)</dt><dd>eines Umzugs</dd></dl></div></dd></dl>"
        "den Antrag stellt.</div><div>(2) Nummer 1 gilt nicht für Kinder.</div></div>"
        "</body>"
    )

    assert build_whole_text(page.blocks) == (
        "# Mustergesetz (MuG) § 7 Muster\n\n"
        "(1) Die Hilfe gibt es, wenn die Person\n\n"
        "1. hier wohnt oder\n2. zur Vermeidung\n  a) einer Härte oder\n"
        "  b) eines Umzugs\n\n"
        "den Antrag stellt.\n\n(2) Nummer 1 gilt nicht für Kinder."
    )


@pytest.mark.parametrize(
    "unwanted",
    [
        "<nav>Menü.</nav>",
        "<footer>Impressum.</footer>",
        "<aside>Werbung.</aside>",
        "<form>Suche.</form>",
        "<dialog open>Bestätigung.</dialog>",
        "<div role=dialog>Bestätigung.</div>",
        "<div role=navigation>Menü.</div>",
        "<x-breadcrumb>Start.</x-breadcrumb>",
        "<script>let a = 'b.';</script>",
        "<style>a { b: c; }</style>",
        "<template>Vorlage.</template>",
        "<svg><text>Bild.</text></svg>",
        "<!-- Kommentar. -->",
    ],
)
def test_extraction_drops_a_part_that_is_no_text(unwanted: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    # The text after the dropped part stays.
    assert _read(f"<p>Vorher.</p>{unwanted}Danach.") == "Vorher.\n\nDanach."


def test_extraction_keeps_a_page_that_stands_in_a_form() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    page = _extract("<body><form><h1>Hilfe</h1><p>Die Frist.</p></form></body>")

    assert build_whole_text(page.blocks) == "# Hilfe\n\nDie Frist."


@pytest.mark.parametrize(
    "html",
    ["", "   ", "<main></main>", "<!-- leer -->", "<main><nav>Menü.</nav></main>"],
)
def test_extraction_gives_no_block_for_an_empty_page(html: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _extract(html) == ExtractedPage(
        blocks=(),
        kept_text_share=0.0,
        character_count=0,
        has_main_part="<main>" in html,
    )


# Headings and questions.


@pytest.mark.parametrize(
    "question",
    [
        # Headings of HTML and ARIA.
        "<h3>Wer bekommt Hilfe?</h3>",
        "<div role=heading aria-level=3>Wer bekommt Hilfe?</div>",
        "<h3><button aria-expanded=false>Wer bekommt Hilfe?</button></h3>",
        "<button aria-expanded=false><h3>Wer bekommt Hilfe?</h3></button>",
        "<header><h3>Wer bekommt Hilfe?</h3></header>",
        # An own element with a level.
        "<x-headline level=3>Wer bekommt Hilfe?</x-headline>",
        "<x-heading aria-level=3>Wer bekommt Hilfe?</x-heading>",
        # Questions without a level.
        "<div><button aria-expanded=false>Wer bekommt Hilfe?</button></div>",
        "<button aria-expanded=false>Wer bekommt Hilfe?</button>",
        "<div role=button aria-controls=answer>Wer bekommt Hilfe?</div>",
        "<summary>Wer bekommt Hilfe?</summary>",
        '<x-accordion-item heading="Wer bekommt Hilfe?"></x-accordion-item>',
        '<x-expandable summary="Wer bekommt Hilfe?"></x-expandable>',
    ],
)
def test_extraction_keeps_the_question_of_an_answer(question: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    text = _read(f"<h2>Fragen</h2>{question}<div id=answer><p>Alle Kinder.</p></div>")

    assert text == "## Fragen\n\n### Wer bekommt Hilfe?\n\nAlle Kinder."


@pytest.mark.parametrize(
    ("heading", "sign"),
    [
        ("<h1>Hilfe</h1>", "#"),
        ("<h4>Hilfe</h4>", "####"),
        ("<h5>Hilfe</h5>", "####"),
        ("<h6>Hilfe</h6>", "####"),
        ("<div role=heading>Hilfe</div>", "##"),
        ("<div role=heading aria-level=x>Hilfe</div>", "##"),
        ("<h4>Teil</h4><summary>Hilfe</summary>", "#### Teil\n\n####"),
        ("<summary>Hilfe</summary>", "##"),
    ],
)
def test_extraction_gives_a_heading_its_level(heading: str, sign: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(f"{heading}<p>Text.</p>") == f"{sign} Hilfe\n\nText."


def test_extraction_writes_a_repeated_question_only_once() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    text = _read(
        '<x-accordion heading="Wer?"><h3>Wer?</h3><p>Alle.</p></x-accordion>'
        "<x-accordion><p>Ohne Frage.</p></x-accordion>"
    )

    assert text == "### Wer?\n\nAlle.\n\nOhne Frage."


def test_extraction_finds_a_question_that_stands_far_before_its_text() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    # The same words late in a long answer are no repeated question.
    answer = "Ein Satz. " * 600
    text = _read(f'<x-accordion title="Wer?"><p>{answer}Wer?</p></x-accordion>')

    assert text.startswith("## Wer?\n\nEin Satz.")


@pytest.mark.parametrize(
    "button",
    [
        # It stands below the part that it opens.
        "<div id=more>Mehr Text.</div><button aria-controls=more>Mehr</button>",
        # It opens something without text, or nothing.
        "<div>Mehr Text.</div><button aria-controls=no>Mehr</button><p id=no></p>",
        "<div>Mehr Text.</div><button aria-expanded=false>Mehr</button>",
        "<div>Mehr Text.</div><button>Mehr</button>",
        "<div>Mehr Text.</div><x-button>Mehr</x-button>",
    ],
)
def test_extraction_drops_a_button_that_is_no_question(button: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(button) == "Mehr Text."


def test_extraction_turns_an_endless_heading_into_a_paragraph() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(f"<h2>{'a' * 300}</h2>") == f"## {'a' * 300}"
    assert _read(f"<h2>{'a' * 301}</h2>") == "a" * 301
    # A heading without an end holds the text of the page.
    text = _read("<div role=heading>Hilfe<p>Eins.</p><p>Zwei.</p></div>")
    assert text == "Hilfe\n\nEins.\n\nZwei."


def test_extraction_drops_an_empty_heading() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read("<h2> <span></span></h2><p>Text.</p>") == "Text."


# Links and buttons.


@pytest.mark.parametrize(
    "link",
    [
        "<p><a href=/x>Vollständige Antwort</a></p>",
        "<div><a href=/x>Mehr</a> <a href=/y>anzeigen</a></div>",
        "<x-link>Mehr anzeigen</x-link>",
        "<ul><li><a href=/x>Kindergeld</a></li><li><a href=/y>Rente</a></li></ul>",
        # A table of contents.
        "<ul><li><a href=#x>Wer bekommt Hilfe?</a></li></ul>",
    ],
)
def test_extraction_drops_a_link_alone_in_its_line(link: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(f"<p>Vorher.</p>{link}<p>Danach.</p>") == "Vorher.\n\nDanach."


@pytest.mark.parametrize(
    ("link", "text"),
    [
        # A rule that is a link as a whole, and one that is mostly a link.
        (
            "<p><a href=/x>Melden Sie jede Änderung.</a></p>",
            "Melden Sie jede Änderung.",
        ),
        (
            "<p>Sie müssen die Kasse <a href=/x>über Änderungen</a> informieren</p>",
            "Sie müssen die Kasse über Änderungen informieren",
        ),
        (
            "<ul><li><a href=/x>Die Frist ist kurz.</a></li></ul>",
            "- Die Frist ist kurz.",
        ),
        (
            "<ul><li><a href=/x>Ausweis</a> im Original</li></ul>",
            "- Ausweis im Original",
        ),
        # A phone number is information.
        ("<p><a href='tel:0800'>0800 000</a></p>", "0800 000"),
        ("<p><a href='mailto:a@b.example'>a@b.example</a></p>", "a@b.example"),
    ],
)
def test_extraction_keeps_a_link_that_is_text(link: str, text: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(f"<p>Vorher.</p>{link}") == f"Vorher.\n\n{text}"


@pytest.mark.parametrize(
    ("link", "text"),
    [
        ("<p><a href=/x>Formular A</a></p>", "Formular A"),
        ("<ul><li><a href=/x>Formular A</a></li></ul>", "- Formular A"),
    ],
)
def test_extraction_keeps_a_link_after_a_colon(link: str, text: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(f"<p>Sie brauchen:</p>{link}") == f"Sie brauchen:\n\n{text}"


# Text that is easy to lose.


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("<div>Eins.<p>Zwei.</p>Drei.</div>", "Eins.\n\nZwei.\n\nDrei."),
        # An invented element for a space, and own elements inside a line.
        ("<p>Paragraf<nbsp>\xa0</nbsp>6a gilt.</p>", "Paragraf 6a gilt."),
        (
            "<p>Rufen Sie <x-phone><x-text>0800</x-text></x-phone> an.</p>",
            "Rufen Sie 0800 an.",
        ),
        ("<p>Der <x-word>Antrag</x-word></p>", "Der Antrag"),
        ("<x-box>Eins.</x-box><x-box>Zwei.</x-box>", "Eins.\n\nZwei."),
        # Hidden words for a screen reader without a space.
        (
            "<p><span>Tipp:</span><strong>Frist</strong> beachten.</p>",
            "Tipp: Frist beachten.",
        ),
        ("<p>Mo: 8 Uhr<br>Di: 9 Uhr</p>", "Mo: 8 Uhr\nDi: 9 Uhr"),
        ("<p>Eins.<br><br>Zwei.</p>", "Eins.\n\nZwei."),
        # Small digits are no part of the number before.
        ("<p>590<sup>1</sup> Euro und CO<sub>2</sub>.</p>", "590¹ Euro und CO₂."),
        ("<p>m<sup>2</sup> x<sup>a</sup> y<sup><b>1</b></sup>.</p>", "m² xa y1."),
    ],
)
def test_extraction_keeps_the_text_between_elements(html: str, text: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(html) == text


@pytest.mark.parametrize(
    ("html", "text"),
    [
        ("<ul><li>Ausweis</li><li></li><li>Foto</li></ul>", "- Ausweis\n- Foto"),
        # The numbers of the browser, other numbers, and letters.
        ("<ol><li>Eins</li><li>Zwei</li></ol>", "1. Eins\n2. Zwei"),
        ("<ol start=3><li>C</li><li value=7>G</li><li>H</li></ol>", "3. C\n7. G\n8. H"),
        ("<ol start=x><li>Eins</li></ol>", "1. Eins"),
        ("<ol type=a><li>Eins</li><li>Zwei</li></ol>", "a) Eins\nb) Zwei"),
        ("<ol type=a start=27><li>Eins</li></ol>", "27. Eins"),
        # Written numbers are not written twice.
        ("<ol><li>(1) Eins</li><li>(2) Zwei</li></ol>", "(1) Eins\n(2) Zwei"),
        # A list inside an item.
        (
            "<ul><li>Eins<ul><li>Innen</li></ul></li><li>Zwei</li></ul>",
            "- Eins\n  - Innen\n- Zwei",
        ),
        (
            "<ul><li><p>Eins</p><p>mehr</p></li><li>Zwei<br>mehr</li></ul>",
            "- Eins mehr\n- Zwei mehr",
        ),
        # Terms with their texts.
        (
            "<dl><dt>Frist</dt><dd>Ein Monat</dd><dt>Ort:</dt><dd>Amt</dd></dl>",
            "- Frist: Ein Monat\n- Ort: Amt",
        ),
        (
            "<dl><dt>Frist</dt><dt>Dauer</dt><dd>Ein Monat</dd><dt>Ort</dt><dd></dd>"
            "</dl>",
            "- Frist\n- Dauer: Ein Monat\n- Ort",
        ),
        ("<dl><dt></dt><dd>Text</dd></dl>", "- Text"),
        # A list of whole sections.
        ("<ol><li><h3>Teil</h3><p>Text.</p></li></ol>", "### Teil\n\nText."),
    ],
)
def test_extraction_reads_a_list(html: str, text: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(html) == text


@pytest.mark.parametrize(
    ("html", "text"),
    [
        (
            "<table><caption>Grenzen</caption><tr><th>Alter</th><th>Grenze</th></tr>"
            "<tr><td>bis 18</td><td>immer</td></tr></table>",
            "Grenzen\n\nAlter: bis 18; Grenze: immer",
        ),
        ("<table><caption></caption><tr><td>1</td><td>2</td></tr></table>", "1; 2"),
        # A list and a heading in a cell.
        (
            "<table><tr><th><h3>Alter</h3></th></tr><tr><td><ul><li>18</li><li>25</li>"
            "</ul></td></tr></table>",
            "Alter: 18 25",
        ),
        # Cells over more rows and columns.
        (
            "<table><tr><th>Ort</th><th colspan=2>Zeit</th></tr>"
            "<tr><td rowspan=3>Amt</td><td>Mo</td><td>8</td></tr>"
            "<tr><td>Di</td><td>9</td></tr><tr><td colspan=2>zu</td></tr></table>",
            "Ort: Amt; Zeit: Mo; Zeit: 8\nOrt: Amt; Zeit: Di; Zeit: 9\n"
            "Ort: Amt; Zeit: zu",
        ),
        ("<table><tr><td rowspan=x colspan=0>1</td></tr></table>", "1"),
        ("<table><tr><td></td></tr></table>", ""),
        # Tables for the layout: with a table, sections or text beside cells.
        (
            "<table><tr><td>Links.<table><tr><td>1</td></tr></table></td>"
            "<td>Rechts.</td></tr></table>",
            "Links.\n\n1\n\nRechts.",
        ),
        ("<table><tr><td><h2>Teil</h2>Text.</td></tr></table>", "## Teil\n\nText."),
        ("<ul><li>Eins<table><tr><td>1</td></tr></table></li></ul>", "Eins\n\n1"),
    ],
)
def test_extraction_reads_a_table(html: str, text: str) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _read(html) == text


def test_extraction_reads_a_page_with_all_patterns() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    page = _extract(
        """<!DOCTYPE html><html lang=de><head><title>Musterhilfe | Amt</title></head>
        <body><header><nav><a href=/>Start</a></nav></header>
        <main><x-breadcrumb>Start &gt; Hilfe</x-breadcrumb>
        <form role=search><label>Ort</label><input></form>
        <header><h1>Musterhilfe</h1><p>Die Hilfe ist für Familien.</p></header>
        <aside><h3>Online-Profil</h3><p>Alles online.</p></aside>
        <section><x-headline level=2>Voraussetzungen</x-headline>
        <ul><li><span>positiv:</span>Sie wohnen hier.</li></ul>
        <p>Paragraf<nbsp>&nbsp;</nbsp>7 gilt. <a href=/x>Mehr zum Thema</a></p>
        </section>
        <section><h2>Fragen</h2>
        <div><h3><button aria-expanded=false aria-controls=a>Wie lange?</button></h3>
        <div id=a hidden><p>Bis zum 18.&nbsp;Geburtstag:</p>
        <table><tr><th>Alter</th><th>Betrag</th></tr>
        <tr><td>bis 5</td><td>10&nbsp;Euro</td></tr></table></div></div>
        <x-accordion-item headline="Wo beantragen?"><p>Beim Amt.</p>
        <x-link href=/y>Vollständige Antwort</x-link></x-accordion-item></section>
        <div role=dialog><p>Nicht gespeichert.</p></div></main>
        <footer><p>Impressum</p></footer></body></html>"""
    )

    assert build_whole_text(page.blocks) == (
        "# Musterhilfe\n\nDie Hilfe ist für Familien.\n\n"
        "## Voraussetzungen\n\n- positiv: Sie wohnen hier.\n\n"
        "Paragraf 7 gilt. Mehr zum Thema\n\n"
        "## Fragen\n\n### Wie lange?\n\nBis zum 18. Geburtstag:\n\n"
        # One level below the last real heading, which is the `<h3>` here.
        "Alter: bis 5; Betrag: 10 Euro\n\n#### Wo beantragen?\n\nBeim Amt."
    )


# The charset of a page.


@pytest.mark.parametrize(
    ("content", "header_charset"),
    [
        ("<main>Grüße für 5 €</main>".encode(), "utf-8"),
        ("<main>Grüße für 5 €</main>".encode(), None),
        # The header names a wrong or an unknown charset.
        ("<main>Grüße für 5 €</main>".encode(), "iso-8859-1"),
        ("<main>Grüße für 5 €</main>".encode(), "kein-charset"),
        ("<main>Grüße für 5 €</main>".encode(), "punycode"),
        ("<main>Grüße für 5 €</main>".encode(), "a\x00b"),
        ("<main>Grüße für 5 €</main>".encode("cp1252"), "utf-8"),
        ("<main>Grüße für 5 €</main>".encode("cp1252"), None),
        ("<main>Grüße für 5 €</main>".encode("cp1252"), "iso-8859-1"),
        # Only the page knows its charset.
        (
            '<meta charset="iso-8859-15"><main>Grüße für 5 €</main>'.encode(
                "iso-8859-15"
            ),
            None,
        ),
        ("\ufeff<main>Grüße für 5 €</main>".encode("utf-16-le"), None),
        ("\ufeff<main>Grüße für 5 €</main>".encode("utf-16-be"), "utf-8"),
        ("\ufeff<main>Grüße für 5 €</main>".encode(), "iso-8859-1"),
        ("<main>Grüße für 5 €</main>".encode("utf-16-le"), "utf-16-le"),
    ],
)
def test_extraction_finds_the_charset(
    content: bytes, header_charset: str | None
) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    page = extract_html_page(content, header_charset)

    assert build_whole_text(page.blocks) == "Grüße für 5 €"


def test_extraction_keeps_the_umlauts_beside_a_broken_byte() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    content = f"<main>{'ü' * 20}".encode() + b"\xff</main>"

    page = extract_html_page(content, "utf-8")

    assert build_whole_text(page.blocks) == "ü" * 20 + "\ufffd"


# The numbers that show a page that was changed.


def test_extraction_counts_the_kept_text() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    # 6 of 10 visible characters: the link and the menu count as visible, the
    # script and the closed dialog do not.
    page = _extract(
        "<main><p>ab cd.</p><p>x</p><p><a href=/x>gh</a></p><nav>ij</nav>"
        "<script>klm</script><dialog>nop</dialog></main>"
    )

    assert page.character_count == 6
    assert page.kept_text_share == pytest.approx(0.6)


@pytest.mark.parametrize(
    ("html", "has_main_part"),
    [
        ("<main><p>Text.</p></main>", True),
        ("<div role=main><p>Text.</p></div>", True),
        ("<article><p>Text.</p></article>", True),
        ("<div><p>Text.</p></div>", False),
    ],
)
def test_extraction_tells_whether_the_page_has_a_main_part(
    html: str, has_main_part: bool
) -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert _extract(html).has_main_part is has_main_part


def test_extraction_never_gives_a_share_over_one() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    page = _extract('<main><x-accordion title="Eine Frage?">Ja.</x-accordion></main>')

    assert page.character_count == 13
    assert page.kept_text_share == 1.0


def test_limits_of_the_safety_net() -> None:
    allure.dynamic.story(EXTRACTION_STORY)

    assert MIN_EXPECTED_TEXT_SHARE == 0.8
    assert MIN_EXPECTED_CHARACTERS == 500


# Hostile pages.


def test_extraction_reports_a_page_that_is_too_deep() -> None:
    allure.dynamic.story(SECURITY_STORY)

    # The parser stops, so nobody knows how much text is missing.
    page = _extract("<main>" + "<div>Text." * 5_000)

    assert page.character_count > 0
    assert page.kept_text_share == 0.0


@pytest.mark.parametrize(
    "html",
    [
        "<main>" + "<ul><li>a" * 100,
        "<main>" + "<table><tr><td>a" * 60,
        "<main>" + "<<div <p a=' >x</</table></b><td>" * 100,
        "<main>" + "<main>a" * 200,
        "<main>a\x00b\x0b<p>\x1f</main>",
    ],
    ids=["lists", "tables", "broken", "mains", "control"],
)
def test_extraction_reads_a_broken_page_without_an_error(html: str) -> None:
    allure.dynamic.story(SECURITY_STORY)

    assert _extract(html).character_count > 0


def test_extraction_does_not_repeat_the_cells_of_a_huge_table() -> None:
    allure.dynamic.story(SECURITY_STORY)

    # Each cell says that it covers thousands of rows and columns.
    row = f"<tr><td rowspan=99999 colspan=99999>{'a' * 50}</td><td>b</td></tr>"
    page = _extract(f"<main><table>{row * 5_000}</table></main>")

    text = build_whole_text(page.blocks)
    assert text.count("b") == 5_000
    assert len(text) < 1_000_000


def test_extraction_opens_no_address_and_no_file(tmp_path: Path) -> None:
    allure.dynamic.story(SECURITY_STORY)

    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("GEHEIM", encoding="utf-8")
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(0.3)
        address = f"http://127.0.0.1:{server.getsockname()[1]}"
        page = _extract(
            f'<!DOCTYPE html PUBLIC "-//X//DTD X//EN" "{address}/a.dtd" ['
            f'<!ENTITY file SYSTEM "{secret_file.as_uri()}">'
            f'<!ENTITY web SYSTEM "{address}/b.txt">]>'
            f'<html><head><link rel=stylesheet href="{address}/c.css">'
            f'<base href="{address}/"></head><main><p>Text &file; &web;.</p>'
            f'<img src="{address}/d.png"><iframe src="{address}/e"></iframe>'
            f'<object data="{address}/f"></object></main></html>'
        )

        # Nobody connected to the server.
        with pytest.raises(TimeoutError):
            server.accept()

    text = build_whole_text(page.blocks)
    assert text.startswith("Text")
    assert "GEHEIM" not in text


def test_extraction_does_not_expand_nested_entities() -> None:
    allure.dynamic.story(SECURITY_STORY)

    names = "abcdefghij"
    entities = "".join(
        f'<!ENTITY {name} "{f"&{inner};" * 10}">'
        for inner, name in zip(names, names[1:], strict=False)
    )
    page = _extract(
        f'<!DOCTYPE html [<!ENTITY a "aaaaaaaaaa">{entities}]><main><p>&j;</p></main>'
    )

    assert page.character_count < 100


def test_extraction_writes_no_text_into_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("RULES §8")

    with caplog.at_level(logging.DEBUG):
        _extract("<main><p>Text.</p></b><x-y>&kein;" + "<div>a" * 5_000)

    assert caplog.records == []


def test_extracted_page_hides_its_text_in_repr() -> None:
    allure.dynamic.story("RULES §8")

    page = _extract(
        "<main><h1>Geheim</h1><p>Geheim</p><ul><li>Geheim</li></ul>"
        "<table><tr><td>Geheim</td></tr></table></main>"
    )

    assert len(page.blocks) == 4
    assert "Geheim" not in repr(page)
    assert "Geheim" not in repr(page.blocks)
