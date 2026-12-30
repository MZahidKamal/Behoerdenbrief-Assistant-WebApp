"""Which push addresses our server may open (SECURITY §12, MEMORY D-377).

A browser gives the address, so a user can send any text. The server later
sends a request to it. So only addresses of the known push services are
allowed, and only in the one spelling that a browser uses. The same check runs
when a subscription is saved and again before each message.
"""

import re
from typing import Final

import httpx

# The push services of Chrome and most Android browsers, and of Firefox. The
# sources and the date of the check are in MEMORY D-377.
ALLOWED_PUSH_HOSTS: Final = frozenset(
    {"fcm.googleapis.com", "updates.push.services.mozilla.com"}
)
# Safari and Edge use changing names under these two. The dot at the start is
# important: `evilpush.apple.com` must not match.
ALLOWED_PUSH_HOST_ENDINGS: Final = (".push.apple.com", ".notify.windows.com")

MAXIMUM_PUSH_ADDRESS_LENGTH: Final = 2_000

# The whole address, from the first to the last character. The host has only
# lowercase letters, digits, dots and hyphens. So a user name, a port, an IPv6
# address, a dot at the end, an international name and an encoded character
# cannot be in it. A browser always writes the address this way, so another
# spelling is no mistake of an honest user. A longer part of a host name than 63
# characters would be an error in the middle of the sending. So would a broken
# part with `xn--`, the coded form of an international name. No push service uses
# such a name, so every part that starts with it is refused.
_LABEL: Final = "(?!xn--)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_ADDRESS_PATTERN: Final = re.compile(
    rf"https://(?P<host>{_LABEL}(\.{_LABEL})+)"
    r"/([A-Za-z0-9._~!$&()*+,;=:@/?-]|%[0-9A-Fa-f]{2})+"
)


class PushServiceAddressError(ValueError):
    """The address does not belong to a known push service.

    The message never shows the address: it is as good as a password.
    """


def get_push_service_origin(address: str) -> str:
    """Check a push address and return its origin.

    Args:
        address: The address, as the browser gave it.

    Returns:
        The origin, for example `https://fcm.googleapis.com`. The token for
        the push service names it (RFC 8292).

    Raises:
        PushServiceAddressError: The address is not allowed.
    """
    match = (
        _ADDRESS_PATTERN.fullmatch(address)
        if len(address) <= MAXIMUM_PUSH_ADDRESS_LENGTH
        else None
    )
    if match is None:
        raise PushServiceAddressError("The address has a wrong form.")

    host = match["host"]
    if host not in ALLOWED_PUSH_HOSTS and not host.endswith(ALLOWED_PUSH_HOST_ENDINGS):
        raise PushServiceAddressError("The host is not a known push service.")

    # The HTTP client reads the address with its own parser. It must see the
    # same address, or the check would be about another one. This also refuses
    # `/../`, which the client would shorten.
    if str(httpx.URL(address)) != address:
        raise PushServiceAddressError("The address has more than one spelling.")
    return f"https://{host}"
