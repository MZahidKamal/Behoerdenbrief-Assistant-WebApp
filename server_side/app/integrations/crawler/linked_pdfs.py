"""Find the PDFs that an HTML page links to (RAG §4).

Only links in `<a href>` count. The page comes from outside, so it can hold
broken or hostile HTML. Nothing here runs or opens anything.
"""

from html.parser import HTMLParser
from typing import Final

import httpx

from app.core.public_web_address import (
    PublicWebAddressFormatError,
    PublicWebAddressTooLongError,
)
from app.integrations.crawler.site_addresses import complete_address, is_same_site

MAX_LINKED_PDFS: Final = 10
# A hostile page can hold hundreds of thousands of links to other sites. The
# exact check of a link is slow, so it stops here.
MAX_CHECKED_LINKS: Final = 1000

PDF_CONTENT_TYPE: Final = "application/pdf"


class _LinkParser(HTMLParser):
    # Collects the links that look like a PDF, and the address in `<base>`.
    def __init__(self) -> None:
        super().__init__()
        self.base_link: str | None = None
        # A dictionary keeps the order of the page and drops repeated links.
        self.pdf_links: dict[str, None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in {"a", "base"}:
            return
        # When an attribute is there twice, a browser uses the first one.
        attributes = dict(reversed(attrs))
        link = _clean_link(attributes.get("href"))
        if link is None:
            return

        if tag == "base":
            if self.base_link is None:
                self.base_link = link
        elif len(self.pdf_links) < MAX_CHECKED_LINKS and _looks_like_pdf(
            link, attributes.get("type")
        ):
            self.pdf_links[link] = None


def _clean_link(link: str | None) -> str | None:
    # A browser ignores spaces around a link and line breaks inside it.
    if link is None:
        return None
    return link.strip().translate({ord(character): None for character in "\t\r\n"})


def _looks_like_pdf(link: str, content_type: str | None) -> bool:
    if (content_type or "").partition(";")[0].strip().lower() == PDF_CONTENT_TYPE:
        return True
    path = link.partition("#")[0].partition("?")[0]
    return path.lower().endswith(".pdf")


def _find_base_address(final_address: str, base_link: str | None) -> str:
    # A broken `<base>` is ignored, like in a browser. It can also lead to
    # another site, so each finished link is checked later.
    if base_link is None:
        return final_address
    try:
        return str(httpx.URL(final_address).join(base_link))
    except httpx.InvalidURL, ValueError:
        return final_address


def find_linked_pdfs(
    content: bytes, charset: str | None, *, page_address: str, final_address: str
) -> list[str]:
    """Find the first PDFs of the same site that a page links to.

    A link counts when its path ends with `.pdf` or when its `type` says that
    it is a PDF. Links that are broken or lead to another site are left out.

    Args:
        content: The bytes of the HTML page.
        charset: The charset from the header. Without it, UTF-8 is used.
        page_address: The address that was asked for, in the form of
            `normalize_public_web_address`.
        final_address: The address after all redirects, in the same form.

    Returns:
        At most `MAX_LINKED_PDFS` different addresses in the order of the page,
        never the page itself.
    """
    # Links are ASCII in nearly every page, so a wrong charset does no harm.
    parser = _LinkParser()
    parser.feed(content.decode(charset or "utf-8", errors="replace"))
    parser.close()

    # `<base>` counts for every link, also for one that stands before it.
    base_address = _find_base_address(final_address, parser.base_link)
    addresses: list[str] = []
    for link in parser.pdf_links:
        try:
            address = complete_address(base_address, link)
        except PublicWebAddressFormatError, PublicWebAddressTooLongError:
            continue
        if (
            is_same_site(final_address, address)
            and address not in {page_address, final_address}
            and address not in addresses
        ):
            addresses.append(address)
            if len(addresses) == MAX_LINKED_PDFS:
                break
    return addresses
