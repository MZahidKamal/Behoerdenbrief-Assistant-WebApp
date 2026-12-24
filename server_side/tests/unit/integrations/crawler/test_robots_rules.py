"""Unit tests for the robots.txt rules after RFC 9309."""

import time

import allure
import pytest

from app.core.public_web_address import normalize_public_web_address
from app.integrations.crawler.robots_rules import (
    RobotsRules,
    drop_cut_last_line,
    parse_robots_rules,
)

pytestmark = [allure.feature("knowledge")]

ROBOTS_STORY = "RAG §4"

PRODUCT_NAME = "Behoerdenbrief-Assistant"

# The largest robots.txt that the crawler reads.
LARGEST_ROBOTS_FILE_BYTES = 500 * 1024

# Reading a hostile file and checking one address together. A normal file takes
# less than a millisecond.
LONGEST_WORK_SECONDS = 3.0


def _build_address(path: str) -> str:
    return normalize_public_web_address(f"https://www.example.test{path}")


def _read_rules(*lines: str) -> RobotsRules:
    return parse_robots_rules("\n".join(lines).encode(), PRODUCT_NAME)


@pytest.mark.parametrize(
    ("rules", "path", "is_allowed"),
    [
        # A rule without special characters fits the start of the path.
        (["Disallow: /private"], "/private/page", False),
        (["Disallow: /private"], "/privately", False),
        (["Disallow: /private"], "/public", True),
        (["Disallow: /"], "/", False),
        ([], "/page", True),
        # `*` stands for any text, also for none, and `$` for the end.
        (["Disallow: /*.pdf$"], "/a/b.pdf", False),
        (["Disallow: /*.pdf$"], "/a/b.pdf?x=1", True),
        (["Disallow: /*.pdf$"], "/a.pdf/b.pdf", False),
        (["Disallow: /*.pdf"], "/a/b.pdf?x=1", False),
        (["Disallow: /*/private"], "/de/private/x", False),
        (["Disallow: /de/*/private"], "/en/a/private", True),
        (["Disallow: /a*b*c"], "/a-c-b", True),
        (["Disallow: /a*b*c"], "/a-c-b-c", False),
        (["Disallow: /ab*b$"], "/ab", True),
        (["Disallow: /a***b"], "/ab", False),
        (["Disallow: *private"], "/de/private", False),
        (["Disallow: /a$"], "/ab", True),
        (["Disallow: /a$"], "/a", False),
        (["Disallow: /a*$"], "/abc", False),
        # `$` has its meaning only at the end.
        (["Disallow: /a$b"], "/a", True),
        (["Disallow: /a$b"], "/a$b", False),
        # The rule with the longest path wins, in every order.
        (["Disallow: /", "Allow: /public"], "/public/x", True),
        (["Allow: /", "Disallow: /private"], "/private/x", False),
        (["Allow: /private/open", "Disallow: /private"], "/private/open/x", True),
        # The length of the rule counts, not of the text that `*` matched.
        (["Allow: /*", "Disallow: /private/"], "/private/x", False),
        (["Disallow: /private/", "Allow: /*"], "/private/x", False),
        (["Disallow: /*", "Allow: /public/"], "/public/x", True),
        (["Allow: /*.pdf", "Disallow: /private/files/"], "/private/files/a.pdf", False),
        (
            ["Allow: /*.pdf$", "Disallow: /private/files/"],
            "/private/files/a.pdf",
            False,
        ),
        (["Disallow: /*.pdf$", "Allow: /public/files/"], "/public/files/a.pdf", True),
        # With the same length, `Allow` wins, in every order.
        (["Disallow: /x", "Allow: /x"], "/x", True),
        (["Allow: /x", "Disallow: /x"], "/x", True),
        # An empty rule forbids nothing, and robots.txt is always allowed.
        (["Disallow:"], "/page", True),
        (["Disallow: /", "Disallow:"], "/page", False),
        (["Disallow: /"], "/robots.txt", True),
        (["Disallow: /"], "/robots.txt.html", False),
        # Path and query are compared.
        (["Disallow: /page?print="], "/page?print=1", False),
        (["Disallow: /page?print="], "/page?id=1", True),
        (["Disallow: /*?"], "/page?id=1", False),
        # Two spellings of the same address are equal.
        (["Disallow: /ä"], "/%C3%A4/x", False),
        (["Disallow: /%C3%A4"], "/ä/x", False),
        (["Disallow: /%c3%a4"], "/ä/x", False),
        (["Disallow: /%7Euser"], "/~user", False),
        (["Disallow: /~user"], "/%7Euser", False),
        (["Disallow: /a%28b"], "/a(b", False),
        (["Disallow: /a(b"], "/a%28b", False),
        (["Disallow: /a%2Ab"], "/a*b", False),
        (["Disallow: /a%2Ab"], "/a-b", True),
        (["Disallow: /a%24"], "/a$", False),
        (["Disallow: /s?u=https://a.test"], "/s?u=https%3A%2F%2Fa.test", False),
        # `%2F` in a path is another address than `/`.
        (["Disallow: /a%2Fb"], "/a/b", True),
        # Capital letters count in a path, but not in a field name.
        (["Disallow: /Private"], "/private", True),
        (["DISALLOW: /private"], "/private", False),
    ],
)
def test_is_allowed_follows_rfc_9309_when_rules_apply(
    rules: list[str], path: str, is_allowed: bool
) -> None:
    allure.dynamic.story(ROBOTS_STORY)

    # Arrange
    robots_rules = _read_rules("User-agent: *", *rules)

    # Act and assert
    assert robots_rules.is_allowed(_build_address(path)) is is_allowed


@pytest.mark.parametrize(
    ("lines", "is_allowed"),
    [
        # Only the whole name counts, without looking at capital letters.
        (["User-agent: assistant", "Disallow: /"], True),
        (["User-agent: *", "Disallow: /", "User-agent: assistant", "Allow: /"], False),
        (["User-agent: Behoerdenbrief-Assistant-Extra", "Disallow: /"], True),
        (["User-agent: BEHOERDENBRIEF-ASSISTANT", "Disallow: /"], False),
        (["user-agent:behoerdenbrief-assistant/2.0", "Disallow: /"], False),
        # Our own group is used instead of the group for all, in every order.
        (
            ["User-agent: *", "Disallow: /", f"User-agent: {PRODUCT_NAME}", "Allow: /"],
            True,
        ),
        (
            [f"User-agent: {PRODUCT_NAME}", "Disallow: /", "User-agent: *", "Allow: /"],
            False,
        ),
        (
            [f"User-agent: {PRODUCT_NAME}", "User-agent: *", "Disallow: /"],
            False,
        ),
        (["User-agent: *", "Disallow: /", f"User-agent: {PRODUCT_NAME}"], True),
        # All groups with the same name are put together.
        (
            [
                f"User-agent: {PRODUCT_NAME}",
                "Allow: /",
                f"User-agent: {PRODUCT_NAME}",
                "Disallow: /page",
            ],
            False,
        ),
        (["User-agent: *", "Allow: /", "User-agent: *", "Disallow: /page"], False),
        # Several names in a row share one group; a rule ends the names.
        (["User-agent: other", "User-agent: *", "Disallow: /"], False),
        (["User-agent: *", "", "# text", "User-agent: other", "Disallow: /"], False),
        (["User-agent: *", "Sitemap: x", "User-agent: other", "Disallow: /"], False),
        (["User-agent: *", "Allow: /a", "User-agent: other", "Disallow: /"], True),
        (["User-agent: *", "Disallow:", "User-agent: other", "Disallow: /"], True),
        # Rules before the first group belong to nobody.
        (["Disallow: /", "User-agent: *", "Allow: /a"], True),
        (["Disallow: /"], True),
    ],
)
def test_parse_robots_rules_uses_right_group_when_file_has_groups(
    lines: list[str], is_allowed: bool
) -> None:
    allure.dynamic.story(ROBOTS_STORY)

    # Act
    robots_rules = _read_rules(*lines)

    # Assert
    assert robots_rules.is_allowed(_build_address("/page")) is is_allowed


@pytest.mark.parametrize(
    "robots_file",
    [
        b"\xef\xbb\xbfUser-agent: *\nDisallow: /page",
        b"User-agent: *\r\nDisallow: /page\r\n",
        b"User-agent: *\rDisallow: /page\r",
        b"  User-agent :  * # all\n\tDisallow : /page # not this one",
        b"no field\n:\n::\nUser-agent\nUser-agent: *\nDisallow\nDisallow: /page",
        b"User-agent: *\nDisallow: /\xff\xfe\nAllow: \xe4\x00\nDisallow: /page",
        b"\xff\xfe\x00\nUser-agent: *\nDisallow: /%\nDisallow: /%zz\nDisallow: /page",
    ],
)
def test_parse_robots_rules_ignores_broken_lines_when_file_is_unclean(
    robots_file: bytes,
) -> None:
    allure.dynamic.story(ROBOTS_STORY)

    # Act
    robots_rules = parse_robots_rules(robots_file, PRODUCT_NAME)

    # Assert: the correct line still counts.
    assert not robots_rules.is_allowed(_build_address("/page"))
    assert robots_rules.is_allowed(_build_address("/other"))


@pytest.mark.parametrize("robots_file", [b"", b"\xff\xfe\x00\x01", b"<!DOCTYPE html>"])
def test_parse_robots_rules_allows_everything_when_file_has_no_rules(
    robots_file: bytes,
) -> None:
    allure.dynamic.story(ROBOTS_STORY)

    # Act
    robots_rules = parse_robots_rules(robots_file, PRODUCT_NAME)

    # Assert
    assert robots_rules.is_allowed(_build_address("/page"))
    assert robots_rules.crawl_delay_seconds == 0


@pytest.mark.parametrize(
    ("lines", "crawl_delay_seconds"),
    [
        (["User-agent: *", "Crawl-delay: 5"], 5),
        (["User-agent: *", "Crawl-delay: 0.5"], 0.5),
        (["User-agent: *", "Crawl-delay: 10.0"], 10),
        # No number, negative or not finite.
        (["User-agent: *", "Crawl-delay: abc"], 0),
        (["User-agent: *", "Crawl-delay:"], 0),
        (["User-agent: *", "Crawl-delay: -5"], 0),
        (["User-agent: *", "Crawl-delay: inf"], 0),
        (["User-agent: *", "Crawl-delay: nan"], 0),
        (["User-agent: *", f"Crawl-delay: {'9' * 400}"], 0),
        # The longest value of our groups counts.
        (["User-agent: *", "Crawl-delay: 7", "Crawl-delay: 3"], 7),
        (
            ["User-agent: *", "Crawl-delay: 2", "User-agent: *", "Crawl-delay: 9"],
            9,
        ),
        # Another group does not count.
        (["User-agent: other", "Crawl-delay: 5"], 0),
        (
            [
                "User-agent: *",
                "Crawl-delay: 9",
                f"User-agent: {PRODUCT_NAME}",
                "Crawl-delay: 2",
            ],
            2,
        ),
        (["Crawl-delay: 5", "User-agent: *"], 0),
    ],
)
def test_parse_robots_rules_reads_crawl_delay_when_file_names_one(
    lines: list[str], crawl_delay_seconds: float
) -> None:
    allure.dynamic.story(ROBOTS_STORY)

    # Act
    robots_rules = _read_rules(*lines)

    # Assert
    assert robots_rules.crawl_delay_seconds == crawl_delay_seconds


def _fill_file(line: bytes, first_line: bytes = b"User-agent: *\n") -> bytes:
    repeat_count = (LARGEST_ROBOTS_FILE_BYTES - len(first_line)) // len(line)
    return first_line + line * repeat_count


@pytest.mark.parametrize(
    "robots_file",
    [
        # One rule with thousands of `*`, in forms that need much searching.
        b"User-agent: *\nDisallow: /" + b"*a" * 5000 + b"b",
        b"User-agent: *\nDisallow: /" + b"*" * 400_000 + b"b",
        b"User-agent: *\nDisallow: /" + b"*a" * 250_000 + b"$",
        # As many rules as fit into the file.
        _fill_file(b"Allow:*ab\n"),
        _fill_file(b"Allow:/*a*a*a*a*b\n"),
        _fill_file(b"Allow:*" + b"a" * 900 + b"b" + b"a" * 90 + b"\n"),
        _fill_file(b"Allow:/a%\n"),
        # Our name many times in one group, then many rules.
        _fill_file(b"User-agent:*\n")[: LARGEST_ROBOTS_FILE_BYTES // 2]
        + b"\n"
        + _fill_file(b"Allow:/b\n", b"")[: LARGEST_ROBOTS_FILE_BYTES // 2],
        _fill_file(b"Crawl-delay:" + b"9" * 4000 + b"\n"),
    ],
    ids=[
        "one_rule_with_many_stars",
        "one_rule_with_stars_in_a_row",
        "one_rule_with_stars_and_end",
        "many_short_rules",
        "many_rules_with_stars",
        "many_long_parts",
        "many_percent_signs",
        "many_repeated_names",
        "many_long_numbers",
    ],
)
def test_robots_rules_need_little_time_when_file_is_hostile(robots_file: bytes) -> None:
    allure.dynamic.story("SECURITY §12")

    # Arrange: a long address that nearly fits the rules.
    address = _build_address("/" + "a" * 1900)
    start_seconds = time.perf_counter()

    # Act
    robots_rules = parse_robots_rules(robots_file, PRODUCT_NAME)
    is_allowed = robots_rules.is_allowed(address)

    # Assert
    assert is_allowed
    assert time.perf_counter() - start_seconds < LONGEST_WORK_SECONDS


@pytest.mark.parametrize(
    ("file_start", "complete_lines"),
    [
        (b"User-agent: *\nAllow: /", b"User-agent: *\n"),
        (b"User-agent: *\rAllow: /", b"User-agent: *\r"),
        (b"User-agent: *\r\n", b"User-agent: *\r\n"),
        (b"one line without an end", b""),
    ],
)
def test_drop_cut_last_line_keeps_only_complete_lines(
    file_start: bytes, complete_lines: bytes
) -> None:
    allure.dynamic.story(ROBOTS_STORY)

    # Act and assert
    assert drop_cut_last_line(file_start) == complete_lines
