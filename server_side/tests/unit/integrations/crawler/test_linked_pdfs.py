"""Unit tests for finding the PDFs that a page links to."""

import time

import allure
import pytest

from app.integrations.crawler.linked_pdfs import find_linked_pdfs

pytestmark = [allure.feature("knowledge")]

LINKS_STORY = "RAG §4"

SITE = "https://www.example.test"
PAGE = f"{SITE}/folder/page"

# A normal computer needs up to 3 seconds. Without a safe way to read, a hostile
# page would need hours.
MAX_READING_SECONDS = 20.0
FIVE_MEGABYTES = 5 * 1024 * 1024


def _find(html: str, final_address: str = PAGE) -> list[str]:
    return find_linked_pdfs(
        html.encode(), None, page_address=PAGE, final_address=final_address
    )


@pytest.mark.parametrize(
    ("html", "address"),
    [
        ('<a href="/file.pdf">x</a>', f"{SITE}/file.pdf"),
        ('<a href="file.pdf">x</a>', f"{SITE}/folder/file.pdf"),
        ('<a href="../file.pdf">x</a>', f"{SITE}/file.pdf"),
        ("<A HREF=/FILE.PDF>x</A>", f"{SITE}/FILE.PDF"),
        ('<a href="https://www.example.test/file.pdf">x', f"{SITE}/file.pdf"),
        ('<a href="//www.example.test/file.pdf">x', f"{SITE}/file.pdf"),
        # A `www.` more or less is the same site.
        ('<a href="https://example.test/a.pdf">x', "https://example.test/a.pdf"),
        # The query belongs to the address, the part after `#` does not.
        (
            '<a href="/a.pdf?__blob=publicationFile&amp;v=2#page=3">x</a>',
            f"{SITE}/a.pdf?__blob=publicationFile&v=2",
        ),
        # The type can say it too.
        ('<a href="/download/7" type="application/pdf">x', f"{SITE}/download/7"),
        ('<a type="Application/PDF; a=b" href="/7">x</a>', f"{SITE}/7"),
        # A browser ignores spaces and line breaks here.
        ('<a href=" /long\n/file.pdf\t">x</a>', f"{SITE}/long/file.pdf"),
        # A browser uses the first of two equal attributes.
        ('<a href="/first.pdf" href="/second.pdf">x</a>', f"{SITE}/first.pdf"),
        # `<base>` counts for every link, also for one before it.
        ('<base href="/other/"><a href="a.pdf">x</a>', f"{SITE}/other/a.pdf"),
        ('<a href="a.pdf">x</a><base href="/other/">', f"{SITE}/other/a.pdf"),
        ('<base href="/1/"><base href="/2/"><a href="a.pdf">', f"{SITE}/1/a.pdf"),
        ('<base target="x"><base href="/2/"><a href="a.pdf">', f"{SITE}/2/a.pdf"),
        # A broken `<base>` is ignored.
        ('<base href="https://[::1"><a href="/a.pdf">', f"{SITE}/a.pdf"),
        # Broken HTML around the link does no harm.
        ('<p><b><a href="/a.pdf"</p><!-- never closed', f"{SITE}/a.pdf"),
    ],
)
def test_find_linked_pdfs_returns_address_when_link_is_a_pdf(
    html: str, address: str
) -> None:
    allure.dynamic.story(LINKS_STORY)

    # Act and assert
    assert _find(html) == [address]


@pytest.mark.parametrize(
    "html",
    [
        "",
        '<a href="/page.html">x</a>',
        '<a href="/pdf">x</a>',
        '<a href="/page?file=a.pdf">x</a>',
        '<a href="/page#a.pdf">x</a>',
        '<a type="application/pdf">x</a>',
        "<a href>x</a>",
        # Only `<a href>` counts.
        '<link href="/a.pdf"><img src="/a.pdf"><iframe src="/a.pdf">',
        '<!-- <a href="/a.pdf">x</a> -->',
        "<script>'<a href=\"/a.pdf\">'</script>",
        # Another site, another scheme or an address inside a network.
        '<a href="https://other.test/a.pdf">x</a>',
        '<a href="//other.test/a.pdf">x</a>',
        '<a href="https://files.example.test/a.pdf">x</a>',
        '<a href="http://www.example.test/a.pdf">x</a>',
        '<a href="https://redis/a.pdf">x</a>',
        '<a href="https://127.0.0.1/a.pdf">x</a>',
        '<a href="https://www.example.test:6379/a.pdf">x</a>',
        '<a href="javascript:a.pdf">x</a>',
        '<a href="file:///a.pdf">x</a>',
        '<base href="https://other.test/"><a href="a.pdf">x</a>',
        # Broken or too long.
        '<a href="https://[::1/a.pdf">x</a>',
        f'<a href="/{"a" * 2100}.pdf">x</a>',
    ],
)
def test_find_linked_pdfs_returns_nothing_when_no_link_fits(html: str) -> None:
    allure.dynamic.story(LINKS_STORY)

    # Act and assert
    assert _find(html) == []


def test_find_linked_pdfs_leaves_out_repeated_links_and_the_page() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange: the page was `/folder/page` and ended at `/final.pdf`.
    html = (
        '<a href="/b.pdf"><a href="/a.pdf"><a href="/b.pdf#page=2"><a href="/b.pdf">'
        '<a href="/final.pdf#top"><a href="/folder/page" type="application/pdf">'
    )

    # Act
    addresses = _find(html, final_address=f"{SITE}/final.pdf")

    # Assert: the order of the page stays.
    assert addresses == [f"{SITE}/b.pdf", f"{SITE}/a.pdf"]


def test_find_linked_pdfs_returns_first_ten_when_page_has_more() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange: links that do not count use up no place.
    html = '<a href="https://other.test/x.pdf"><a href="/1.pdf">' + "".join(
        f'<a href="/{number}.pdf">' for number in range(1, 13)
    )

    # Act and assert
    assert _find(html) == [f"{SITE}/{number}.pdf" for number in range(1, 11)]


def test_find_linked_pdfs_reads_links_when_page_is_not_utf_8() -> None:
    allure.dynamic.story(LINKS_STORY)

    # Arrange: the same letter in the charset of the header, and as broken UTF-8.
    content = '<p>Gebühr</p><a href="/gebühr.pdf">x</a>'.encode("windows-1252")

    # Act
    right_charset, no_charset = (
        find_linked_pdfs(content, charset, page_address=PAGE, final_address=PAGE)
        for charset in ("windows-1252", None)
    )

    # Assert: a wrong charset raises nothing.
    assert right_charset == [f"{SITE}/geb%C3%BChr.pdf"]
    assert len(no_charset) == 1


@pytest.mark.parametrize(
    "part",
    [
        "<",
        "<a ",
        "<a href=",
        "<a href='",
        "<!--",
        "<![",
        "</",
        "&",
        "&#",
        "<script>",
        "<a a=b ",
        "<a href=//a/{}.pdf>",
        "<a href=/{}/../{}.pdf>",
        "<a href=https://[{}.pdf>",
    ],
)
def test_find_linked_pdfs_ends_soon_when_page_is_hostile(part: str) -> None:
    allure.dynamic.story("SECURITY §12")

    # Arrange: the biggest page that the crawler reads.
    repeat_count = FIVE_MEGABYTES // len(part)
    if "{}" in part:
        html = "".join(
            part.replace("{}", str(number)) for number in range(repeat_count)
        )[:FIVE_MEGABYTES]
    else:
        html = part * repeat_count

    # Act
    start_seconds = time.monotonic()
    addresses = _find(html)

    # Assert
    assert time.monotonic() - start_seconds < MAX_READING_SECONDS
    assert len(addresses) <= 10
