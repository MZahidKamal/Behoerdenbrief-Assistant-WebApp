"""Work with the addresses that a web site names in redirects and links.

Such an address comes from outside. So it gets the same check as the address
that an admin saves, `normalize_public_web_address` (SECURITY §12).
"""

import httpx

from app.core.public_web_address import (
    PublicWebAddressFormatError,
    normalize_public_web_address,
)


def get_host(address: str) -> str:
    """Return the host of an address in its ASCII form.

    Args:
        address: The address in the form of `normalize_public_web_address`.

    Returns:
        The host in lowercase.
    """
    return httpx.URL(address).raw_host.decode("ascii")


def is_same_site(address: str, other_address: str) -> bool:
    """Tell whether two addresses belong to the same web site.

    Args:
        address: An address in the form of `normalize_public_web_address`.
        other_address: Another address in this form.

    Returns:
        `True` for the same host. A `www.` at its start does not count.
    """
    return get_host(address).removeprefix("www.") == get_host(
        other_address
    ).removeprefix("www.")


def complete_address(base_address: str, link: str) -> str:
    """Turn a link, which can be only a part of an address, into an address.

    Args:
        base_address: The address of the page with the link.
        link: The link as the web site wrote it, for example `../file.pdf`.

    Returns:
        The address in the form of `normalize_public_web_address`.

    Raises:
        PublicWebAddressFormatError: The link leads to no public `https` page.
        PublicWebAddressTooLongError: The address is too long.
    """
    # `urljoin` inside `httpx` raises a plain `ValueError` for some links, for
    # example with a half IPv6 address.
    try:
        joined_address = str(httpx.URL(base_address).join(link))
    except (httpx.InvalidURL, ValueError) as error:
        raise PublicWebAddressFormatError("This is no web address.") from error
    return normalize_public_web_address(joined_address)
