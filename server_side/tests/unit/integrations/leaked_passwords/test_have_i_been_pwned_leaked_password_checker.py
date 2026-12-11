"""Unit tests for the Have I Been Pwned adapter in `have_i_been_pwned.py`.

No test uses the network. Each test passes an `httpx.MockTransport` whose
handler answers like the range API and records every request, so a test can
check exactly what left the server. The test password is `password`: its SHA-1
hash is public, and its prefix and suffix are written out below, not computed
here, so a wrong hash in the adapter fails a test.
"""

import asyncio
import logging

import allure
import httpx
import pytest
from pydantic import SecretStr

from app.integrations.leaked_passwords import have_i_been_pwned
from app.integrations.leaked_passwords.base import LeakedPasswordChecker
from app.integrations.leaked_passwords.have_i_been_pwned import (
    HaveIBeenPwnedLeakedPasswordChecker,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
INTERFACE_STORY = "ARCHITECTURE §8"
K_ANONYMITY_STORY = "SECURITY §4.1"
FAIL_OPEN_STORY = "MEMORY D-170"
LOGGING_STORY = "SECURITY §15"

ADAPTER_LOGGER_NAME = "app.integrations.leaked_passwords.have_i_been_pwned"

# A well-known leaked password with a public SHA-1 hash (RULES §10.2).
PASSWORD = SecretStr("password")
HASH_SUFFIX = "1E4C9B93F3F0682250B6CF8331B7EE68FD8"
OTHER_SUFFIX = "0018A45C4D1DEF81644B54AB7F969B88D65"  # invented, 35 characters

# The full address the adapter must call, written out (not built from the
# constants in the adapter), so a wrong constant fails a test here.
RANGE_URL = "https://api.pwnedpasswords.com/range/5BAA6"

MATCHING_LINE = f"{HASH_SUFFIX}:3"
OTHER_LINE = f"{OTHER_SUFFIX}:7"
PADDING_LINE = f"{HASH_SUFFIX}:0"


def _answer(*answer_lines: str) -> str:
    # Lines are joined with CRLF, like the real range API.
    return "\r\n".join(answer_lines)


class RangeApiStandIn:
    """A fake range API: answers every request the same way and records it."""

    def __init__(self, status_code: int = 200, answer_text: str = "") -> None:
        self.status_code = status_code
        self.answer_text = answer_text
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Record the request and give the fixed answer."""
        self.requests.append(request)
        return httpx.Response(self.status_code, text=self.answer_text)


def _create_checker(range_api: RangeApiStandIn) -> LeakedPasswordChecker:
    # Typed as the interface, so mypy checks that the adapter fits it.
    return HaveIBeenPwnedLeakedPasswordChecker(
        http_transport=httpx.MockTransport(range_api.handle)
    )


def _adapter_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == ADAPTER_LOGGER_NAME]


async def test_check_password_returns_true_when_suffix_has_count_above_zero() -> None:
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE, MATCHING_LINE))

    # Act
    is_leaked = await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is True


async def test_check_password_returns_true_when_count_is_exactly_one() -> None:
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE, f"{HASH_SUFFIX}:1"))

    # Act
    is_leaked = await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is True


async def test_check_password_returns_false_when_suffix_is_not_listed() -> None:
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE))

    # Act
    is_leaked = await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is False


async def test_check_password_returns_false_when_suffix_is_only_padding_line() -> None:
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE, PADDING_LINE))

    # Act
    is_leaked = await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is False


async def test_check_password_returns_true_when_answer_ends_with_an_empty_line() -> (
    None
):
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange: "\r\n\r\n" at the end gives one real empty line.
    answer_text = _answer(OTHER_LINE, MATCHING_LINE) + "\r\n\r\n"
    range_api = RangeApiStandIn(answer_text=answer_text)

    # Act
    is_leaked = await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is True


async def test_check_password_sends_only_five_character_prefix_when_checking() -> None:
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE))

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert [str(request.url) for request in range_api.requests] == [RANGE_URL]


async def test_check_password_sends_add_padding_header_when_checking() -> None:
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE))

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert range_api.requests[0].headers.get("Add-Padding") == "true"


async def test_check_password_sends_app_user_agent_when_checking() -> None:
    allure.dynamic.story(K_ANONYMITY_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE))

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert range_api.requests[0].headers.get("User-Agent") == "Behoerdenbrief-Assistant"


async def test_check_password_uses_three_second_timeout_when_sending_request() -> None:
    allure.dynamic.story(FAIL_OPEN_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE))

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert range_api.requests[0].extensions["timeout"] == {
        "connect": 3.0,
        "read": 3.0,
        "write": 3.0,
        "pool": 3.0,
    }


async def test_check_password_logs_nothing_when_service_answers_normally(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    caplog.set_level(logging.DEBUG, logger=ADAPTER_LOGGER_NAME)
    range_api = RangeApiStandIn(answer_text=_answer(OTHER_LINE, MATCHING_LINE))

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert _adapter_records(caplog) == []


UNEXPECTED_STATUS_CODES = [301, 429, 500, 503]

# Error answers still list the suffix: a missing status check gives `True`.
MATCHING_ANSWER = _answer(OTHER_LINE, MATCHING_LINE)

HTTP_ERRORS_WITH_TYPE_NAMES = [
    pytest.param(
        httpx.ConnectError("connection refused"), "ConnectError", id="connect_error"
    ),
    pytest.param(httpx.ReadTimeout("read timed out"), "ReadTimeout", id="read_timeout"),
]

# Each broken answer also has the matching line, so skipping the broken line
# instead of failing gives `True`.
BROKEN_ANSWERS = [
    pytest.param(_answer(MATCHING_LINE, OTHER_SUFFIX), id="no_colon"),
    pytest.param(
        _answer(MATCHING_LINE, f"{OTHER_SUFFIX}:many"), id="count_not_a_number"
    ),
]

# A second public SHA-1 example for A20: the word "password" is part of the
# log message and of the adapter's file path, so it cannot be searched for.
LOG_TEST_PASSWORD = SecretStr("The quick brown fox jumps over the lazy dog")
LOG_TEST_FULL_HASH = "2FD4E1C67A2D28FCED849EE1BB76E7391B93EB12"
LOG_TEST_HASH_PREFIX = "2FD4E"
LOG_TEST_HASH_SUFFIX = "1C67A2D28FCED849EE1BB76E7391B93EB12"
LOG_TEST_ANSWER = _answer(f"{LOG_TEST_HASH_SUFFIX}:3")


def _create_failing_checker(error: httpx.HTTPError) -> LeakedPasswordChecker:
    def raise_error(request: httpx.Request) -> httpx.Response:
        raise error

    return HaveIBeenPwnedLeakedPasswordChecker(
        http_transport=httpx.MockTransport(raise_error)
    )


def _create_slow_checker(answer_text: str) -> LeakedPasswordChecker:
    async def answer_after_one_second(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200, text=answer_text)

    return HaveIBeenPwnedLeakedPasswordChecker(
        http_transport=httpx.MockTransport(answer_after_one_second)
    )


def _lower_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    # The adapter reads the constant at call time, so this takes effect.
    monkeypatch.setattr(have_i_been_pwned, "HAVE_I_BEEN_PWNED_TIMEOUT_SECONDS", 0.05)


FAILING_CHECKER_FACTORIES = {
    "status_500": lambda: _create_checker(RangeApiStandIn(500, LOG_TEST_ANSWER)),
    "connect_error": lambda: _create_failing_checker(
        httpx.ConnectError("connection refused")
    ),
    "whole_call_timeout": lambda: _create_slow_checker(LOG_TEST_ANSWER),
    "broken_line": lambda: _create_checker(
        RangeApiStandIn(answer_text=_answer(LOG_TEST_ANSWER, "broken-line"))
    ),
}


@pytest.mark.parametrize("status_code", UNEXPECTED_STATUS_CODES)
async def test_check_password_returns_false_when_status_is_unexpected(
    status_code: int,
) -> None:
    allure.dynamic.story(FAIL_OPEN_STORY)

    # Arrange
    range_api = RangeApiStandIn(status_code, MATCHING_ANSWER)

    # Act
    is_leaked = await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is False


@pytest.mark.parametrize("status_code", UNEXPECTED_STATUS_CODES)
async def test_check_password_logs_warning_with_status_when_status_is_unexpected(
    status_code: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    caplog.set_level(logging.DEBUG, logger=ADAPTER_LOGGER_NAME)
    range_api = RangeApiStandIn(status_code, MATCHING_ANSWER)

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert [
        (
            record.levelno,
            record.__dict__.get("operation"),
            record.__dict__.get("status_code"),
        )
        for record in _adapter_records(caplog)
    ] == [(logging.WARNING, "check_leaked_password", status_code)]


async def test_check_password_sends_one_request_when_status_is_unexpected() -> None:
    allure.dynamic.story(FAIL_OPEN_STORY)

    # Arrange
    range_api = RangeApiStandIn(503, MATCHING_ANSWER)

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert len(range_api.requests) == 1


@pytest.mark.parametrize(("error", "error_type"), HTTP_ERRORS_WITH_TYPE_NAMES)
async def test_check_password_returns_false_when_transport_raises_http_error(
    error: httpx.HTTPError,
    error_type: str,
) -> None:
    allure.dynamic.story(FAIL_OPEN_STORY)

    # Act
    is_leaked = await _create_failing_checker(error).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is False


@pytest.mark.parametrize(("error", "error_type"), HTTP_ERRORS_WITH_TYPE_NAMES)
async def test_check_password_logs_warning_with_error_type_when_http_error_is_raised(
    error: httpx.HTTPError,
    error_type: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    caplog.set_level(logging.DEBUG, logger=ADAPTER_LOGGER_NAME)

    # Act
    await _create_failing_checker(error).is_password_leaked(PASSWORD)

    # Assert
    assert [
        (
            record.levelno,
            record.__dict__.get("operation"),
            record.__dict__.get("error_type"),
        )
        for record in _adapter_records(caplog)
    ] == [(logging.WARNING, "check_leaked_password", error_type)]


async def test_check_password_returns_false_when_whole_call_exceeds_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(FAIL_OPEN_STORY)

    # Arrange
    _lower_timeout(monkeypatch)

    # Act
    is_leaked = await _create_slow_checker(MATCHING_ANSWER).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is False


async def test_check_password_logs_warning_with_timeout_error_when_call_times_out(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    caplog.set_level(logging.DEBUG, logger=ADAPTER_LOGGER_NAME)
    _lower_timeout(monkeypatch)

    # Act
    await _create_slow_checker(MATCHING_ANSWER).is_password_leaked(PASSWORD)

    # Assert
    assert [
        (
            record.levelno,
            record.__dict__.get("operation"),
            record.__dict__.get("error_type"),
        )
        for record in _adapter_records(caplog)
    ] == [(logging.WARNING, "check_leaked_password", "TimeoutError")]


@pytest.mark.parametrize("answer_text", BROKEN_ANSWERS)
async def test_check_password_returns_false_when_answer_line_is_broken(
    answer_text: str,
) -> None:
    allure.dynamic.story(FAIL_OPEN_STORY)

    # Arrange
    range_api = RangeApiStandIn(answer_text=answer_text)

    # Act
    is_leaked = await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert is_leaked is False


async def test_check_password_logs_warning_when_answer_line_is_broken(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    caplog.set_level(logging.DEBUG, logger=ADAPTER_LOGGER_NAME)
    range_api = RangeApiStandIn(answer_text=_answer(MATCHING_LINE, OTHER_SUFFIX))

    # Act
    await _create_checker(range_api).is_password_leaked(PASSWORD)

    # Assert
    assert [
        (
            record.levelno,
            record.__dict__.get("operation"),
            record.__dict__.get("error_type"),
        )
        for record in _adapter_records(caplog)
    ] == [(logging.WARNING, "check_leaked_password", "BrokenRangeAnswerError")]


@pytest.mark.parametrize("failure_path", list(FAILING_CHECKER_FACTORIES))
async def test_check_password_logs_no_password_hash_or_prefix_when_check_fails(
    failure_path: str,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    caplog.set_level(logging.DEBUG, logger=ADAPTER_LOGGER_NAME)
    # Only the timeout case gets the short timeout, so a slow CI machine
    # cannot turn another failure path into a timeout.
    if failure_path == "whole_call_timeout":
        _lower_timeout(monkeypatch)
    checker = FAILING_CHECKER_FACTORIES[failure_path]()

    # Act
    await checker.is_password_leaked(LOG_TEST_PASSWORD)

    # Assert
    adapter_records = _adapter_records(caplog)
    assert [record.levelno for record in adapter_records] == [logging.WARNING]
    logged_texts = [
        logged_text
        for record in adapter_records
        for logged_text in [record.getMessage(), *map(str, record.__dict__.values())]
    ]
    forbidden_texts = [
        LOG_TEST_PASSWORD.get_secret_value(),
        LOG_TEST_FULL_HASH,
        LOG_TEST_HASH_PREFIX,
        LOG_TEST_HASH_SUFFIX,
        LOG_TEST_ANSWER,
    ]
    assert [
        forbidden_text
        for forbidden_text in forbidden_texts
        for logged_text in logged_texts
        if forbidden_text in logged_text
    ] == []


def test_adapter_matches_interface_when_checked_with_isinstance() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter = HaveIBeenPwnedLeakedPasswordChecker()

    # Act
    matches_interface = isinstance(adapter, LeakedPasswordChecker)

    # Assert
    assert matches_interface is True
