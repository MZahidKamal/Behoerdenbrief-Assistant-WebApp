"""Read a robots.txt file and decide which addresses we may open (RFC 9309).

A robots.txt has groups. Each group names crawlers and has rules for them:

    User-agent: Example-Crawler
    Disallow: /private/
    Allow: /private/open.html

We follow the groups with our product name, or else the groups for `*`. In a
rule, `*` stands for any text, and `$` at the end means that the address must
end there. The rule with the longest path wins.

Python has `urllib.robotparser`, but it compares the length of the matched
text and not of the rule. So it lets `Allow: /*` win over `Disallow: /private/`
(MEMORY D-221).

The file comes from outside, so nothing in it may cause an error or much work.
No regular expression is built from its text. Everything stays bytes, because
the file does not have to be correct UTF-8.
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial
from typing import Final

import httpx

_ANY_CRAWLER: Final = b"*"
_ROBOTS_FILE_PATH: Final = b"/robots.txt"
_UTF_8_BYTE_ORDER_MARK: Final = b"\xef\xbb\xbf"

# These characters mean the same with and without percent code (RFC 3986 §2.3).
_UNRESERVED_CHARACTERS: Final = frozenset(
    b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
)
# In a query, `/` and `?` are normal characters too (RFC 3986 §3.4). In a path,
# `%2F` is not the same as `/`.
_QUERY_CHARACTERS: Final = _UNRESERVED_CHARACTERS | frozenset(b"/?")

# A percent code, or one byte that may need one.
_ENCODED_OR_SPECIAL_BYTE_PATTERN: Final = re.compile(
    rb"%[0-9A-Fa-f]{2}|[^A-Za-z0-9._~/-]"
)


@dataclass(frozen=True, slots=True)
class _RobotsRule:
    # The path of the rule in its fixed form, cut at each `*`.
    path_parts: tuple[bytes, ...]
    must_match_end: bool
    is_allowed: bool
    path_length: int

    def matches(self, path_and_query: bytes) -> bool:
        # The first part must be at the start. Without a `*` it is the only one.
        first_part, *other_parts = self.path_parts
        if not other_parts:
            if self.must_match_end:
                return path_and_query == first_part
            return path_and_query.startswith(first_part)
        if not path_and_query.startswith(first_part):
            return False

        # Take the first place of each middle part. A later place could never
        # help the parts after it, so there is no way back and little work.
        *middle_parts, last_part = other_parts
        position = len(first_part)
        for middle_part in middle_parts:
            found_position = path_and_query.find(middle_part, position)
            if found_position < 0:
                return False
            position = found_position + len(middle_part)

        # The last part must fit behind the others.
        if self.must_match_end:
            return path_and_query.endswith(last_part, position)
        return path_and_query.find(last_part, position) >= 0


@dataclass(frozen=True, slots=True)
class RobotsRules:
    """The rules of one host for our crawler.

    Attributes:
        rules: The rules, the strongest one first.
        crawl_delay_seconds: The pause between two requests that the site asks
            for; 0 without a wish.
    """

    rules: tuple[_RobotsRule, ...] = ()
    crawl_delay_seconds: float = 0.0

    def is_allowed(self, address: str) -> bool:
        """Tell whether we may open an address of the host.

        Args:
            address: The address in the form of `normalize_public_web_address`.

        Returns:
            `True` also when no rule fits.
        """
        path_and_query = httpx.URL(address).raw_path
        if path_and_query.partition(b"?")[0] == _ROBOTS_FILE_PATH:
            return True

        # The rules are sorted, so the first one that fits decides.
        encoded_path = _encode_path_and_query(path_and_query)
        for rule in self.rules:
            if rule.matches(encoded_path):
                return rule.is_allowed
        return True


class _CrawlerGroups:
    # Collects the rules and the pause of all groups for one crawler name.
    def __init__(self) -> None:
        self.is_present = False
        self.rules: list[_RobotsRule] = []
        self.crawl_delay_seconds = 0.0

    def build_rules(self) -> RobotsRules:
        # The longest path first. With the same length, `Allow` comes first.
        sorted_rules = sorted(
            self.rules, key=lambda rule: (-rule.path_length, not rule.is_allowed)
        )
        return RobotsRules(tuple(sorted_rules), self.crawl_delay_seconds)


def parse_robots_rules(robots_file: bytes, product_name: str) -> RobotsRules:
    """Read the rules for one crawler from a robots.txt file.

    Broken and unknown lines are ignored.

    Args:
        robots_file: The content of the file.
        product_name: The name of our crawler without a version.

    Returns:
        The rules of all groups with our name, or else of all groups for `*`.
    """
    own_name = product_name.encode().lower()
    groups_by_name = {own_name: _CrawlerGroups(), _ANY_CRAWLER: _CrawlerGroups()}
    current_groups: list[_CrawlerGroups] = []
    group_has_rules = False

    for field_name, value in _read_fields(robots_file):
        if field_name == b"user-agent":
            # Several names in a row share one group. A name after a rule
            # starts the next group.
            if group_has_rules:
                current_groups = []
                group_has_rules = False
            named_groups = groups_by_name.get(value.partition(b"/")[0].strip().lower())
            # Each one only once: a file that repeats a name thousands of times
            # would otherwise store every rule thousands of times.
            if named_groups is not None and named_groups not in current_groups:
                named_groups.is_present = True
                current_groups.append(named_groups)
        elif field_name in {b"allow", b"disallow"}:
            group_has_rules = True
            # An empty `Disallow` forbids nothing.
            if value and current_groups:
                rule = _build_rule(value, is_allowed=field_name == b"allow")
                for group in current_groups:
                    group.rules.append(rule)
        elif field_name == b"crawl-delay":
            group_has_rules = True
            for group in current_groups:
                group.crawl_delay_seconds = max(
                    group.crawl_delay_seconds, _read_crawl_delay(value)
                )

    # The groups for `*` count only when no group has our name.
    own_groups = groups_by_name[own_name]
    if own_groups.is_present:
        return own_groups.build_rules()
    return groups_by_name[_ANY_CRAWLER].build_rules()


def drop_cut_last_line(robots_file_start: bytes) -> bytes:
    """Remove the last line of a file that was cut at the size limit.

    A cut line can mean something else: `Allow: /open` could become `Allow: /`.

    Args:
        robots_file_start: The first part of a file that is too long.

    Returns:
        Only the complete lines.
    """
    last_line_end = max(robots_file_start.rfind(b"\n"), robots_file_start.rfind(b"\r"))
    return robots_file_start[: last_line_end + 1]


def _read_fields(robots_file: bytes) -> Iterable[tuple[bytes, bytes]]:
    # `splitlines` of bytes knows only CR, LF and both together.
    for line in robots_file.removeprefix(_UTF_8_BYTE_ORDER_MARK).splitlines():
        field_name, separator, value = line.partition(b"#")[0].partition(b":")
        if separator:
            yield field_name.strip().lower(), value.strip()


def _build_rule(path_pattern: bytes, *, is_allowed: bool) -> _RobotsRule:
    must_match_end = path_pattern.endswith(b"$")
    encoded_pattern = _encode_path_and_query(
        path_pattern.removesuffix(b"$"), keep_stars=True
    )

    # Several `*` in a row mean the same as one, so empty middle parts go.
    first_part, *other_parts = encoded_pattern.split(b"*")
    if other_parts:
        *middle_parts, last_part = other_parts
        other_parts = [*filter(None, middle_parts), last_part]
    return _RobotsRule(
        path_parts=(first_part, *other_parts),
        must_match_end=must_match_end,
        is_allowed=is_allowed,
        path_length=len(encoded_pattern) + must_match_end,
    )


def _encode_path_and_query(path_and_query: bytes, *, keep_stars: bool = False) -> bytes:
    # A rule and an address can write the same path in two ways, for example
    # `/ä` and `/%C3%A4`. Both get the same form before they are compared.
    path, separator, query = path_and_query.partition(b"?")
    encoded_path = _encode_part(path, _UNRESERVED_CHARACTERS, keep_stars=keep_stars)
    encoded_query = _encode_part(query, _QUERY_CHARACTERS, keep_stars=keep_stars)
    return encoded_path + separator + encoded_query


def _encode_part(
    part: bytes, plain_characters: frozenset[int], *, keep_stars: bool
) -> bytes:
    encode_match = partial(_encode_match, plain_characters)
    if not keep_stars:
        return _ENCODED_OR_SPECIAL_BYTE_PATTERN.sub(encode_match, part)
    # In a rule, a `*` is no character of the path but stands for any text.
    return b"*".join(
        _ENCODED_OR_SPECIAL_BYTE_PATTERN.sub(encode_match, text)
        for text in part.split(b"*")
    )


def _encode_match(plain_characters: frozenset[int], match: re.Match[bytes]) -> bytes:
    text = match.group()
    byte_value = int(text[1:], 16) if len(text) > 1 else text[0]
    if byte_value in plain_characters:
        return bytes([byte_value])
    return b"%%%02X" % byte_value


def _read_crawl_delay(value: bytes) -> float:
    # The field is not part of RFC 9309, but many sites use it.
    try:
        crawl_delay_seconds = float(value)
    except ValueError:
        return 0.0
    if not math.isfinite(crawl_delay_seconds) or crawl_delay_seconds < 0:
        return 0.0
    return crawl_delay_seconds
