"""Unit tests: the Mailjet adapter with a fake network.

The answers have the form of dev.mailjet.com ("Send API v3.1"), with invented
values. No test reaches Mailjet.
"""

import asyncio
import base64
import dataclasses
import json
import logging
from collections.abc import AsyncIterator, Callable
from datetime import timedelta

import allure
import httpx
import pytest
from pydantic import SecretStr

from app.integrations.email import mailjet
from app.integrations.email.base import (
    EmailMessage,
    EmailNotAllowedError,
    EmailOutcome,
    EmailResult,
    EmailSender,
    PdfAttachment,
)
from app.integrations.email.mailjet import (
    MAILJET_SEND_URL,
    MAXIMUM_ANSWER_LENGTH,
    MailjetEmailSender,
)
from tests.support.authenticated_requests import NOW
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server")]

API_KEY = "invented-mailjet-key"
API_LOGIN = "invented-mailjet-login"
SENDER_ADDRESS = "invented-sender@example.com"
RECIPIENT = "invented-reader@example.com"
SUBJECT = "বিনামূল্যের সময় · Invented subject"
TEXT = "একটি লেখা.\nInvented text."
PDF_CONTENT = b"%PDF-1.7 invented content"
MESSAGE = EmailMessage(recipient_address=RECIPIENT, subject=SUBJECT, text=TEXT)

# What must never be in a log line, a result or an error.
PRIVATE_VALUES = (
    API_KEY,
    API_LOGIN,
    SENDER_ADDRESS,
    RECIPIENT,
    SUBJECT,
    TEXT,
    "Invented text",
    "invented-answer",
    base64.b64encode(f"{API_KEY}:{API_LOGIN}".encode()).decode(),
)

type Handler = Callable[[httpx.Request], httpx.Response]


def _build_sender(handler: Handler, *, is_sandbox: bool = False) -> MailjetEmailSender:
    return MailjetEmailSender(
        api_key=SecretStr(API_KEY),
        api_secret=SecretStr(API_LOGIN),
        sender_address=SecretStr(SENDER_ADDRESS),
        clock=ManualClock(NOW),
        is_sandbox=is_sandbox,
        http_transport=httpx.MockTransport(handler),
    )


def _build_success() -> dict[str, object]:
    return {
        "Status": "success",
        "CustomID": "",
        "To": [
            {
                "Email": RECIPIENT,
                "MessageUUID": "invented-answer-uuid",
                "MessageID": 1234567890,
                "MessageHref": "https://api.mailjet.com/v3/REST/message/1234567890",
            }
        ],
        "Cc": [],
        "Bcc": [],
    }


def _build_error(
    error_code: object, status_code: object = 400, related_to: object = ("To",)
) -> dict[str, object]:
    return {
        "ErrorIdentifier": "invented-answer-id",
        "ErrorCode": error_code,
        "StatusCode": status_code,
        "ErrorMessage": f"invented-answer about {RECIPIENT}",
        "ErrorRelatedTo": list(related_to)
        if isinstance(related_to, tuple)
        else related_to,
    }


def _build_refused_message(*errors: dict[str, object]) -> dict[str, object]:
    return {"Messages": [{"Status": "error", "Errors": list(errors)}]}


async def _send(
    status_code: int,
    answer: object = None,
    *,
    content: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> EmailResult:
    body = json.dumps(answer).encode() if content is None else content
    sender = _build_sender(
        lambda _request: httpx.Response(status_code, content=body, headers=headers)
    )
    return await sender.send_email(MESSAGE)


async def _catch_request(message: EmailMessage, *, is_sandbox: bool) -> httpx.Request:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"Messages": [_build_success()]})

    await _build_sender(handle, is_sandbox=is_sandbox).send_email(message)
    (request,) = requests
    return request


async def test_plain_email_has_exactly_the_documented_fields() -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    request = await _catch_request(MESSAGE, is_sandbox=False)

    assert (request.method, str(request.url)) == ("POST", MAILJET_SEND_URL)
    assert request.headers["Content-Type"] == "application/json"
    expected_login = base64.b64encode(f"{API_KEY}:{API_LOGIN}".encode()).decode()
    has_expected_login = request.headers["Authorization"] == f"Basic {expected_login}"
    assert has_expected_login
    assert json.loads(request.content) == {
        "Messages": [
            {
                "From": {"Email": SENDER_ADDRESS, "Name": "Behördenbrief Assistant"},
                "To": [{"Email": RECIPIENT}],
                "Subject": SUBJECT,
                "TextPart": TEXT,
                "TrackOpens": "disabled",
                "TrackClicks": "disabled",
            }
        ],
        "SandboxMode": False,
    }


async def test_attachment_and_repeat_key_are_added_when_they_are_set() -> None:
    allure.dynamic.story("RULES §4.4")
    message = dataclasses.replace(
        MESSAGE,
        attachment=PdfAttachment("invented-file.pdf", PDF_CONTENT),
        repeat_key="invented-work-1",
    )

    request = await _catch_request(message, is_sandbox=True)

    body = json.loads(request.content)
    assert body["SandboxMode"] is True
    (sent_message,) = body["Messages"]
    assert sent_message["CustomCampaign"] == "invented-work-1"
    assert sent_message["DeduplicateCampaign"] is True
    (attachment,) = sent_message["Attachments"]
    assert attachment["ContentType"] == "application/pdf"
    assert attachment["Filename"] == "invented-file.pdf"
    assert base64.b64decode(attachment["Base64Content"]) == PDF_CONTENT
    # The tracking is off in every request, not only in the simple one.
    assert sent_message["TrackOpens"] == sent_message["TrackClicks"] == "disabled"


async def test_sent_email_is_accepted_without_a_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    with caplog.at_level(logging.DEBUG, logger="app"):
        result = await _send(200, {"Messages": [_build_success()]})

    assert result == EmailResult(outcome=EmailOutcome.ACCEPTED)
    assert caplog.records == []
    assert isinstance(_build_sender(lambda _: httpx.Response(200)), EmailSender)


@pytest.mark.parametrize(
    ("status_code", "answer", "expected_outcome", "expected_code"),
    [
        # Only this email.
        pytest.param(
            400,
            _build_refused_message(
                _build_error("mj-0013", related_to=("To[0].Email",))
            ),
            EmailOutcome.EMAIL_REFUSED,
            "mj-0013",
            id="wrong-address",
        ),
        pytest.param(
            400,
            _build_error("mj-0011"),
            EmailOutcome.EMAIL_REFUSED,
            "mj-0011",
            id="too-large-as-global-error",
        ),
        # The state of the message counts, not the HTTP status.
        pytest.param(
            200,
            _build_refused_message(_build_error("mj-0013")),
            EmailOutcome.EMAIL_REFUSED,
            "mj-0013",
            id="refused-with-http-200",
        ),
        pytest.param(
            200,
            _build_refused_message(_build_error("send-0008", 403, ("From",))),
            EmailOutcome.ACCOUNT_REFUSED,
            "send-0008",
            id="sender-not-confirmed-with-http-200",
        ),
        # Our account, our key or our request.
        pytest.param(
            401,
            _build_error("mj-0015", 401),
            EmailOutcome.ACCOUNT_REFUSED,
            "mj-0015",
            id="wrong-key",
        ),
        pytest.param(
            401,
            _build_error("mj-0001", 401),
            EmailOutcome.ACCOUNT_REFUSED,
            "mj-0001",
            id="blocked-account",
        ),
        pytest.param(
            403,
            _build_refused_message(_build_error("send-0008", 403, ("From",))),
            EmailOutcome.ACCOUNT_REFUSED,
            "send-0008",
            id="sender-not-confirmed",
        ),
        pytest.param(
            400,
            _build_refused_message(_build_error("mj-0013", related_to=("From.Email",))),
            EmailOutcome.ACCOUNT_REFUSED,
            "mj-0013",
            id="our-own-address-is-wrong",
        ),
        pytest.param(
            400,
            _build_error("mj-0002"),
            EmailOutcome.ACCOUNT_REFUSED,
            "mj-0002",
            id="our-json-is-broken",
        ),
        pytest.param(
            400,
            _build_refused_message(_build_error("new-1234")),
            EmailOutcome.ACCOUNT_REFUSED,
            "new-1234",
            id="code-that-we-do-not-know",
        ),
        pytest.param(
            404, {}, EmailOutcome.ACCOUNT_REFUSED, None, id="address-of-the-api-is-gone"
        ),
        # The widest problem wins.
        pytest.param(
            400,
            _build_refused_message(
                _build_error("mj-0013"), _build_error("send-0008", 403, ("From",))
            ),
            EmailOutcome.ACCOUNT_REFUSED,
            "mj-0013",
            id="two-errors",
        ),
        # It can work later.
        pytest.param(
            200,
            _build_refused_message(_build_error("mj-9999", 500)),
            EmailOutcome.TEMPORARY_PROBLEM,
            "mj-9999",
            id="error-of-mailjet-in-the-message",
        ),
    ],
)
async def test_refused_email_gives_the_right_kind_of_result(
    status_code: int,
    answer: object,
    expected_outcome: EmailOutcome,
    expected_code: str | None,
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    result = await _send(status_code, answer)

    assert result == EmailResult(outcome=expected_outcome, error_code=expected_code)


@pytest.mark.parametrize("status_code", [408, 429, 500, 502, 503, 599])
async def test_busy_service_is_a_temporary_problem(status_code: int) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    # Also when the body says something else.
    result = await _send(status_code, {"Messages": [_build_success()]})

    assert result == EmailResult(
        outcome=EmailOutcome.TEMPORARY_PROBLEM,
        is_account_limit_reached=status_code == 429,
    )


@pytest.mark.parametrize(
    ("message_status_code", "is_limit_reached"), [(429, True), (500, False)]
)
async def test_limit_of_the_account_is_also_read_from_the_message(
    message_status_code: int, *, is_limit_reached: bool
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    result = await _send(
        200, _build_refused_message(_build_error("mj-0013", message_status_code))
    )

    assert result == EmailResult(
        outcome=EmailOutcome.TEMPORARY_PROBLEM,
        error_code="mj-0013",
        is_account_limit_reached=is_limit_reached,
    )


@pytest.mark.parametrize("status_code", [401, 403])
async def test_wrong_login_is_seen_also_with_a_broken_body(status_code: int) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    result = await _send(status_code, content=b"<html>invented-answer")

    assert result == EmailResult(outcome=EmailOutcome.ACCOUNT_REFUSED)


@pytest.mark.parametrize(
    ("status_code", "content"),
    [
        pytest.param(200, b"", id="empty"),
        pytest.param(200, b"<html>invented-answer</html>", id="no-json"),
        pytest.param(200, b'{"Messages": [{"Status": "success"', id="cut-json"),
        pytest.param(200, b"\xff\xfe\xfd", id="no-text"),
        pytest.param(200, b"[" * 50_000, id="very-deep"),
        pytest.param(200, b"[]", id="list"),
        pytest.param(200, b"{}", id="no-messages"),
        pytest.param(200, b'{"Messages": []}', id="no-message"),
        pytest.param(200, b'{"Messages": {"Status": "success"}}', id="no-list"),
        pytest.param(200, b'{"Messages": ["success"]}', id="text-as-message"),
        pytest.param(200, b'{"Messages": [{}]}', id="no-status"),
        pytest.param(200, b'{"Messages": [{"Status": 1}]}', id="number-as-status"),
        pytest.param(200, b'{"Messages": [{"Status": "queued"}]}', id="new-status"),
        pytest.param(200, b'{"Messages": [{"Status": "SUCCESS"}]}', id="other-case"),
        pytest.param(200, b'{"Messages": [{"Status": "error"}]}', id="no-errors"),
        pytest.param(
            200,
            b'{"Messages": [{"Status": "error", "Errors": ["x"]}]}',
            id="text-as-error",
        ),
        pytest.param(
            200,
            b'{"Messages": [{"Status": "error", "Errors": "x"}]}',
            id="text-as-errors",
        ),
        pytest.param(
            400,
            b'{"Messages": [{"Status": "error", "Errors": [{"ErrorCode": 13}]}]}',
            id="number-as-code",
        ),
        pytest.param(
            200,
            b'{"Messages": [{"Status": "success"}, {"Status": "error"}]}',
            id="mixed-answer",
        ),
        pytest.param(
            200,
            b'{"Messages": [{"Status": "success"}, {"Status": "success"}]}',
            id="two-messages",
        ),
        pytest.param(201, b'{"Messages": [{"Status": "success"}]}', id="other-2xx"),
        pytest.param(302, b'{"Messages": [{"Status": "success"}]}', id="redirect"),
        pytest.param(400, b'{"Messages": [{"Status": "success"}]}', id="http-400"),
    ],
)
async def test_unclear_answer_is_never_accepted(
    status_code: int, content: bytes
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    result = await _send(status_code, content=content)

    assert result == EmailResult(outcome=EmailOutcome.TEMPORARY_PROBLEM)


async def test_success_with_an_error_inside_is_not_accepted() -> None:
    allure.dynamic.story("ARCHITECTURE §8")
    message = _build_success() | {"Errors": [_build_error("mj-0013")]}

    result = await _send(200, {"Messages": [message]})

    assert result.outcome == EmailOutcome.TEMPORARY_PROBLEM


@pytest.mark.parametrize(
    ("extra_length", "expected_outcome"),
    [(0, EmailOutcome.ACCEPTED), (1, EmailOutcome.TEMPORARY_PROBLEM)],
)
async def test_answer_over_the_limit_is_not_read(
    extra_length: int, expected_outcome: EmailOutcome
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")
    answer = json.dumps({"Messages": [_build_success()]}).encode()

    result = await _send(
        200, content=answer.ljust(MAXIMUM_ANSWER_LENGTH + extra_length)
    )

    assert result.outcome == expected_outcome


@pytest.mark.parametrize(
    ("header", "expected_wait"),
    [
        ("120", timedelta(seconds=120)),
        ("86400", timedelta(days=1)),
        ("86401", None),
        ("0", None),
        ("soon", None),
        ("", None),
    ],
)
async def test_waiting_time_of_a_busy_service_is_read(
    header: str, expected_wait: timedelta | None
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    result = await _send(429, {}, headers={"Retry-After": header})

    assert result.retry_after == expected_wait


async def test_refusal_has_no_waiting_time() -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    result = await _send(401, {}, headers={"Retry-After": "120"})

    assert result.retry_after is None


@pytest.mark.parametrize(
    "error_class", [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError]
)
async def test_network_error_is_a_temporary_problem_after_one_try(
    error_class: type[httpx.TransportError],
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")
    request_count = 0

    def fail(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        raise error_class(f"invented-answer {RECIPIENT}", request=request)

    result = await _build_sender(fail).send_email(MESSAGE)

    assert result == EmailResult(outcome=EmailOutcome.TEMPORARY_PROBLEM)
    assert request_count == 1


class _EndlessAnswer(httpx.AsyncByteStream):
    """An answer that sends a little and then never ends."""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        """Send one part and wait."""
        yield b'{"Messages": ['
        await asyncio.sleep(60)


async def test_time_limit_is_a_temporary_problem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("ARCHITECTURE §8")
    monkeypatch.setattr(mailjet, "EMAIL_REQUEST_TIMEOUT_SECONDS", 0.05)
    sender = _build_sender(lambda _: httpx.Response(200, stream=_EndlessAnswer()))

    async with asyncio.timeout(5):
        result = await sender.send_email(MESSAGE)

    assert result == EmailResult(outcome=EmailOutcome.TEMPORARY_PROBLEM)


async def test_redirect_is_not_followed() -> None:
    allure.dynamic.story("SECURITY §12")
    hosts: list[str] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(307, headers={"Location": "https://other.example.com/"})

    result = await _build_sender(redirect).send_email(MESSAGE)

    assert hosts == ["api.mailjet.com"]
    assert result.outcome == EmailOutcome.TEMPORARY_PROBLEM


async def test_no_value_of_the_environment_is_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §12")
    options: list[dict[str, object]] = []
    real_client = httpx.AsyncClient

    def build_client(**arguments: object) -> httpx.AsyncClient:
        options.append(arguments)
        return real_client(**arguments)  # type: ignore[arg-type]  # passed on as it is

    monkeypatch.setattr(httpx, "AsyncClient", build_client)

    await _send(200, {"Messages": [_build_success()]})

    (client_options,) = options
    assert client_options["trust_env"] is False
    assert client_options["follow_redirects"] is False


@pytest.mark.parametrize(
    "recipient_address",
    ["", "no-address", "first@example.com,second@example.com", "A <a@example.com>"],
)
async def test_broken_recipient_is_refused_without_a_request(
    recipient_address: str,
) -> None:
    allure.dynamic.story("SECURITY §14a")
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"Messages": [_build_success()]})

    result = await _build_sender(handle).send_email(
        dataclasses.replace(MESSAGE, recipient_address=recipient_address)
    )

    assert result == EmailResult(outcome=EmailOutcome.EMAIL_REFUSED)
    assert requests == []


async def test_our_own_mistake_raises_an_error_without_a_request() -> None:
    allure.dynamic.story("ARCHITECTURE §8")

    def handle(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("There must be no request.")

    with pytest.raises(EmailNotAllowedError):
        await _build_sender(handle).send_email(dataclasses.replace(MESSAGE, subject=""))


def _raise_error_with_values(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"invented-answer {RECIPIENT}", request=request)


@pytest.mark.parametrize(
    ("handler", "expected_cause"),
    [
        pytest.param(
            lambda _: httpx.Response(
                400, json=_build_refused_message(_build_error("mj-0013"))
            ),
            {"outcome": "email_refused", "status_code": 400, "error_code": "mj-0013"},
            id="one-email",
        ),
        pytest.param(
            lambda _: httpx.Response(401, json=_build_error("mj-0015", 401)),
            {"outcome": "account_refused", "status_code": 401, "error_code": "mj-0015"},
            id="account",
        ),
        pytest.param(
            # A code field with another value must not reach the log.
            lambda _: httpx.Response(
                400, json=_build_refused_message(_build_error(RECIPIENT))
            ),
            {"outcome": "temporary_problem", "status_code": 400},
            id="address-as-code",
        ),
        pytest.param(
            lambda _: httpx.Response(200, content=f"invented-answer {RECIPIENT}"),
            {"outcome": "temporary_problem", "status_code": 200},
            id="broken-answer",
        ),
        pytest.param(
            _raise_error_with_values,
            {"outcome": "temporary_problem", "error_type": "ConnectError"},
            id="network",
        ),
    ],
)
async def test_log_line_has_only_the_outcome_and_codes(
    caplog: pytest.LogCaptureFixture,
    handler: Handler,
    expected_cause: dict[str, object],
) -> None:
    allure.dynamic.story("SECURITY §15")

    with caplog.at_level(logging.DEBUG, logger="app"):
        result = await _build_sender(handler).send_email(MESSAGE)

    (record,) = caplog.records
    assert record.levelno == logging.INFO
    assert record.getMessage() == "An email was not accepted."
    assert record.exc_info is None
    names = ("outcome", "status_code", "error_code", "error_type", "failure")
    cause = {name: vars(record)[name] for name in names if name in vars(record)}
    assert cause == expected_cause
    shown_texts = [str(value) for value in vars(record).values()] + [repr(result)]
    for private_value in PRIVATE_VALUES:
        assert not any(private_value in text for text in shown_texts)


def test_sender_shows_no_value_when_printed() -> None:
    allure.dynamic.story("SECURITY §15")
    sender = _build_sender(lambda _: httpx.Response(200))

    shown_text = repr(sender) + repr(vars(sender))

    for private_value in (API_KEY, API_LOGIN, SENDER_ADDRESS):
        assert private_value not in shown_text
