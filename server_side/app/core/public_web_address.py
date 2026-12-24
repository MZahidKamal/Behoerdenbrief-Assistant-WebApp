"""One fixed form for a public web address that our server opens later.

An admin saves the address of a web page, and our worker opens it. So the
address must never point into our own network, for example to Redis (SECURITY
§12). This module looks only at the text of the address. A normal name can still
lead to an address of our network, so the crawler checks the resolved IP
address too (TASKS T-175).

The fixed form also gives one page one spelling, so it cannot be saved twice
(API_DESIGN §5.3). The parser is `httpx.URL`, because the crawler uses it too:
two parsers could read two different hosts in the same address.
"""

import re
import unicodedata

import httpx

# The limit of API_DESIGN §1.12. An address of this length fits into the unique
# index of the database (MEMORY D-218).
PUBLIC_WEB_ADDRESS_MAX_CHARACTERS = 2000

# `httpx.URL` refuses a longer text. The check here gives it the right error.
_LONGEST_PARSED_ADDRESS_CHARACTERS = 65_536

# Letters, digits and hyphens, in parts of 1 to 63 characters with a dot in
# between. So no `\\`, `%` or `:` can hide in a host, and an IPv6 address and a
# name without a dot do not match either.
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_PATTERN = re.compile(rf"(?:{_HOST_LABEL}\.)+{_HOST_LABEL}")
_HOST_MAX_CHARACTERS = 253

# A host whose last part is a number is always an IPv4 address, also in a short
# or hexadecimal form such as `127.1`. No public name ends like this.
_NUMBER_LABEL_PATTERN = re.compile(r"[0-9]+|0x[0-9a-f]*")

# These endings never belong to a public page.
_LOCAL_HOST_ENDINGS = frozenset({"localhost", "local", "internal"})

_PERCENT_CODE_PATTERN = re.compile(r"%[0-9a-fA-F]{2}")
_LONE_PERCENT_SIGN_PATTERN = re.compile(r"%(?![0-9a-fA-F]{2})")


class PublicWebAddressFormatError(ValueError):
    """The text is no address of a public web page that we may open."""


class PublicWebAddressTooLongError(ValueError):
    """The address has too many characters in its fixed form."""


def normalize_public_web_address(address: str) -> str:
    """Check a web address and bring it into its fixed form.

    The host gets its IDNA form (only ASCII letters) in lowercase. Path and
    query are percent-encoded with capital letters. The fragment and the port
    443 are removed, and an empty path becomes `/`. A second call with the
    result changes nothing.

    Args:
        address: The address as a person wrote it.

    Returns:
        The address in its fixed form. It has only printable ASCII characters
        and no space.

    Raises:
        PublicWebAddressFormatError: The address is not `https`, names a user
            or another port, has a control character, or its host is no public
            name. The text of the error never repeats the address.
        PublicWebAddressTooLongError: The fixed form is longer than
            `PUBLIC_WEB_ADDRESS_MAX_CHARACTERS`.
    """
    # The same letter can be written with one or with two characters. NFC
    # chooses one way before anything is encoded.
    composed_address = unicodedata.normalize("NFC", address)
    if len(composed_address) > _LONGEST_PARSED_ADDRESS_CHARACTERS:
        raise PublicWebAddressTooLongError("The address is too long.")

    # `httpx` refuses only the control characters of ASCII. Half of a surrogate
    # pair (`Cs`) is no character at all and cannot be encoded.
    if any(unicodedata.category(sign) in {"Cc", "Cs"} for sign in composed_address):
        raise PublicWebAddressFormatError("The address has a control character.")

    try:
        parsed_address = httpx.URL(composed_address)
    except httpx.InvalidURL as error:
        raise PublicWebAddressFormatError("This is no web address.") from error

    if parsed_address.scheme != "https":
        raise PublicWebAddressFormatError("The address must start with https://.")
    if parsed_address.userinfo:
        raise PublicWebAddressFormatError("The address must not name a user.")
    # `httpx` removes port 443 itself, but not after `HTTPS` in capital letters.
    if parsed_address.port not in {None, 443}:
        raise PublicWebAddressFormatError("The address must not name a port.")
    host = _check_public_host(parsed_address)

    # The parts are put together again, so nothing else can stay in the
    # address, for example the fragment. `raw_path` is path and query, encoded.
    path_and_query = _fix_percent_codes(parsed_address.raw_path.decode("ascii"))
    normalized_address = f"https://{host}{path_and_query}"
    if len(normalized_address) > PUBLIC_WEB_ADDRESS_MAX_CHARACTERS:
        raise PublicWebAddressTooLongError("The address is too long.")
    return normalized_address


def _check_public_host(parsed_address: httpx.URL) -> str:
    # `raw_host` is the IDNA form in lowercase. The check comes after the change
    # into this form, because IDNA also turns other full stops into a dot.
    host = parsed_address.raw_host.decode("ascii")
    if len(host) > _HOST_MAX_CHARACTERS or not _HOST_PATTERN.fullmatch(host):
        raise PublicWebAddressFormatError("The host is no public name.")
    last_label = host.rpartition(".")[2]
    if _NUMBER_LABEL_PATTERN.fullmatch(last_label):
        raise PublicWebAddressFormatError("The host must not be an IP address.")
    if last_label in _LOCAL_HOST_ENDINGS:
        raise PublicWebAddressFormatError("The host is a local name.")

    # `host` turns an IDNA name back into its letters. It fails for a broken
    # name, and then the crawler would fail in the same way.
    try:
        _ = parsed_address.host
    except UnicodeError as error:
        raise PublicWebAddressFormatError("The host is no public name.") from error
    return host


def _fix_percent_codes(path_and_query: str) -> str:
    # `httpx` keeps a percent sign without a code, and small letters in a code.
    # Both would give the same page a second spelling.
    encoded_text = _LONE_PERCENT_SIGN_PATTERN.sub("%25", path_and_query)
    return _PERCENT_CODE_PATTERN.sub(
        lambda percent_code: percent_code.group().upper(), encoded_text
    )
