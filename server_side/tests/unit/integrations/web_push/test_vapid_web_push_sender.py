"""Tests: send a push message to a real local server (MEMORY D-377).

No test reaches a real push service. The local server is reached only through an
injected check of the address.
"""

import asyncio
import json
import logging
import socket
import time
from dataclasses import replace
from datetime import timedelta
from email.utils import format_datetime
from pathlib import Path

import allure
import httpx
import jwt
import pytest

from app.integrations.web_push import vapid_web_push
from app.integrations.web_push.base import (
    PushMessage,
    PushMessageTooLongError,
    PushOutcome,
    PushResult,
    PushSubscriptionTarget,
    PushUrgency,
    WebPushSender,
)
from app.integrations.web_push.fake import FakeWebPushSender
from app.integrations.web_push.push_service_address import get_push_service_origin
from app.integrations.web_push.vapid import (
    VapidKeys,
    create_vapid_key_texts,
    load_vapid_private_key,
)
from app.integrations.web_push.vapid_web_push import VapidWebPushSender
from tests.support.authenticated_requests import NOW
from tests.support.local_push_server import (
    LocalPushServer,
    PushAnswer,
    answer_with,
    run_local_push_server,
)
from tests.support.local_tls_server import (
    create_test_certificates,
    run_local_tls_server,
)
from tests.support.manual_clock import ManualClock
from tests.support.web_push_browser import BrowserSubscription

pytestmark = [allure.feature("notifications"), allure.story("MEMORY D-377")]

MESSAGE = PushMessage(title="Secret title", body="Secret body", url="/letters")
ACCEPTED = PushResult(PushOutcome.ACCEPTED)
TEMPORARY = PushResult(PushOutcome.TEMPORARY_PROBLEM)
REFUSED = PushResult(PushOutcome.REFUSED)


def _build_vapid_keys() -> VapidKeys:
    public_key, private_key = create_vapid_key_texts()
    return VapidKeys(
        public_key,
        load_vapid_private_key(private_key.get_secret_value()),
        "mailto:push@example.com",
    )


def _build_sender(origin: str, vapid_keys: VapidKeys | None = None) -> WebPushSender:
    # Only this one origin is allowed, so no test can reach anything else.
    def get_local_origin(address: str) -> str:
        assert address.startswith(f"{origin}/")
        return origin

    return VapidWebPushSender(
        vapid_keys or _build_vapid_keys(),
        ManualClock(NOW),
        get_origin=get_local_origin,
    )


async def _send(sender: WebPushSender, target: PushSubscriptionTarget) -> PushResult:
    return await sender.send_message(
        target, MESSAGE, time_to_live=timedelta(hours=12), urgency=PushUrgency.NORMAL
    )


async def _send_to_server(answer: PushAnswer) -> tuple[PushResult, LocalPushServer]:
    async with run_local_push_server(answer) as server:
        target = BrowserSubscription().build_target(server.endpoint_url)
        result = await _send(_build_sender(server.origin), target)
        return result, server


async def test_the_push_service_gets_a_complete_request() -> None:
    browser, vapid_keys = BrowserSubscription(), _build_vapid_keys()

    async with run_local_push_server(answer_with(201)) as server:
        result = await _build_sender(server.origin, vapid_keys).send_message(
            browser.build_target(server.endpoint_url),
            MESSAGE,
            time_to_live=timedelta(hours=12),
            urgency=PushUrgency.HIGH,
        )

    assert result == ACCEPTED
    (request,) = server.requests
    assert request.first_line == "POST /send/invented-device HTTP/1.1"
    assert request.headers["ttl"] == "43200"
    assert request.headers["urgency"] == "high"
    assert request.headers["content-encoding"] == "aes128gcm"
    assert request.headers["content-type"] == "application/octet-stream"
    assert request.headers["content-length"] == "2151"
    assert json.loads(browser.decrypt(request.body)) == {
        "title": "Secret title",
        "body": "Secret body",
        "url": "/letters",
    }
    token = request.headers["authorization"].removeprefix("vapid t=").split(",")[0]
    claims = jwt.decode(
        token,
        vapid_keys.private_key.public_key(),
        algorithms=["ES256"],
        audience=server.origin,
        options={"verify_exp": False},
    )
    assert claims["aud"] == server.origin


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        *((status, PushOutcome.ACCEPTED) for status in (200, 201, 202, 204)),
        *((status, PushOutcome.SUBSCRIPTION_GONE) for status in (404, 410)),
        *(
            (status, PushOutcome.TEMPORARY_PROBLEM)
            for status in (429, 500, 502, 503, 504, 599)
        ),
        *(
            (status, PushOutcome.REFUSED)
            for status in (301, 302, 307, 308, 400, 401, 403, 405, 411, 413, 451)
        ),
    ],
)
async def test_the_status_decides_the_outcome(
    status: int, outcome: PushOutcome
) -> None:
    result, server = await _send_to_server(answer_with(status))

    assert result == PushResult(outcome)
    assert len(server.requests) == 1


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize(
    ("header_value", "expected_wait"),
    [
        ("1", timedelta(seconds=1)),
        ("120", timedelta(minutes=2)),
        ("86400", timedelta(days=1)),
        (
            format_datetime(NOW + timedelta(minutes=5), usegmt=True),
            timedelta(minutes=5),
        ),
        ("0", None),
        ("-5", None),
        ("86401", None),
        ("1.5", None),
        ("٣", None),
        ("soon", None),
        ("", None),
        ("9" * 5_000, None),
        (format_datetime(NOW - timedelta(minutes=5), usegmt=True), None),
        (format_datetime(NOW + timedelta(days=2), usegmt=True), None),
        ("Wed, 99 Foo 2026 25:61:61 GMT", None),
    ],
)
async def test_a_sensible_waiting_time_of_the_service_is_kept(
    status: int, header_value: str, expected_wait: timedelta | None
) -> None:
    # A letter outside Latin-1 cannot be sent; its bytes can.
    header_text = header_value.encode().decode("latin-1")

    result, _ = await _send_to_server(
        answer_with(status, f"Retry-After: {header_text}")
    )

    assert result == PushResult(PushOutcome.TEMPORARY_PROBLEM, expected_wait)


async def test_a_date_without_a_time_zone_is_read_as_utc() -> None:
    date_text = format_datetime(NOW + timedelta(minutes=5)).replace("+0000", "-0000")

    result, _ = await _send_to_server(answer_with(503, f"Retry-After: {date_text}"))

    assert result.retry_after == timedelta(minutes=5)


@pytest.mark.parametrize("status", [201, 400, 410])
async def test_a_waiting_time_counts_only_for_a_temporary_problem(
    status: int,
) -> None:
    result, _ = await _send_to_server(answer_with(status, "Retry-After: 60"))

    assert result.retry_after is None


async def _stay_silent(writer: asyncio.StreamWriter) -> None:
    await asyncio.sleep(60)


async def _answer_slowly(writer: asyncio.StreamWriter) -> None:
    # Each byte comes in time, so only a limit for the whole request helps.
    for byte in b"HTTP/1.1 201 Created\r\nX-Slow: " + b"a" * 2_000:
        writer.write(bytes([byte]))
        await writer.drain()
        await asyncio.sleep(0.05)


async def _send_endless_headers(writer: asyncio.StreamWriter) -> None:
    writer.write(b"HTTP/1.1 201 Created\r\n")
    while True:
        writer.write(b"X-More: " + b"a" * 8_000 + b"\r\n")
        await writer.drain()


async def _cut_the_connection(writer: asyncio.StreamWriter) -> None:
    writer.write(b"HTTP/1.1 20")
    await writer.drain()


async def _answer_nonsense(writer: asyncio.StreamWriter) -> None:
    writer.write(b"\x00\xff not http\r\n\r\n")
    await writer.drain()


@pytest.mark.parametrize(
    "answer",
    [
        _stay_silent,
        _answer_slowly,
        _send_endless_headers,
        _cut_the_connection,
        _answer_nonsense,
    ],
)
async def test_a_service_that_does_not_answer_well_is_a_temporary_problem(
    answer: PushAnswer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vapid_web_push, "PUSH_REQUEST_TIMEOUT_SECONDS", 0.5)
    started_at = time.monotonic()

    result, server = await _send_to_server(answer)

    assert result == TEMPORARY
    assert len(server.requests) == 1
    assert time.monotonic() - started_at < 5


async def test_an_endless_body_is_not_read() -> None:
    sent_chunks: list[int] = []
    has_ended = asyncio.Event()

    async def send_endless_body(writer: asyncio.StreamWriter) -> None:
        writer.write(b"HTTP/1.1 201 Created\r\n\r\n")
        try:
            while True:
                writer.write(b"a" * 65_536)
                await writer.drain()
                sent_chunks.append(1)
        finally:
            has_ended.set()

    async with run_local_push_server(send_endless_body) as server:
        target = BrowserSubscription().build_target(server.endpoint_url)
        result = await asyncio.wait_for(
            _send(_build_sender(server.origin), target), timeout=5
        )
        # Our side has closed the connection, so the server cannot go on.
        await asyncio.wait_for(has_ended.wait(), timeout=5)

    assert result == ACCEPTED
    # Only what fits into the buffers of the connection.
    assert len(sent_chunks) < 200


async def test_nobody_listens_is_a_temporary_problem() -> None:
    with socket.socket() as free_socket:
        free_socket.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{free_socket.getsockname()[1]}"
        target = BrowserSubscription().build_target(f"{origin}/x")

        result = await _send(_build_sender(origin), target)

    assert result == TEMPORARY


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
async def test_a_redirect_is_never_followed(status: int) -> None:
    async with run_local_push_server(answer_with(201)) as other_server:
        result, _ = await _send_to_server(
            answer_with(status, f"Location: {other_server.endpoint_url}")
        )

    assert result == REFUSED
    assert other_server.requests == []


# httpx itself would call the last two a network problem, and then the message
# would be sent again and again.
@pytest.mark.parametrize(
    "location", ["https://[broken", "http://[", "http://[::1", "http://a:b/"]
)
async def test_a_broken_redirect_is_only_refused(location: str) -> None:
    result, _ = await _send_to_server(answer_with(302, f"Location: {location}"))

    assert result == REFUSED


async def test_a_proxy_of_the_environment_is_not_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with run_local_push_server(answer_with(201)) as proxy:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(name, proxy.origin)
        monkeypatch.setenv("NO_PROXY", "")

        result, server = await _send_to_server(answer_with(202))

    assert result == ACCEPTED
    assert len(server.requests) == 1
    assert proxy.requests == []


async def test_the_real_check_runs_before_each_message() -> None:
    async with run_local_push_server(answer_with(201)) as server:
        sender = VapidWebPushSender(_build_vapid_keys(), ManualClock(NOW))

        result = await _send(
            sender, BrowserSubscription().build_target(server.endpoint_url)
        )

    # A row that got into the database in another way opens no connection.
    assert result == REFUSED
    assert server.requests == []


# Addresses that httpx cannot read. The last one is only too long.
UNREADABLE_ADDRESSES = [
    "https://xn--a.push.apple.com/x",
    "https://xn--99999999.notify.windows.com/x",
    "https://web.push.apple.com/" + "a" * 70_000,
]


@pytest.mark.parametrize("is_check_broken", [False, True])
@pytest.mark.parametrize("address", UNREADABLE_ADDRESSES, ids=["a", "b", "long"])
async def test_an_unreadable_address_is_refused_without_a_request(
    address: str, *, is_check_broken: bool, caplog: pytest.LogCaptureFixture
) -> None:
    requests: list[httpx.Request] = []

    def keep_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201)

    # With a broken check, only the sender itself protects the other users.
    sender = VapidWebPushSender(
        _build_vapid_keys(),
        ManualClock(NOW),
        httpx.MockTransport(keep_request),
        get_origin=(
            (lambda _: "https://web.push.apple.com")
            if is_check_broken
            else get_push_service_origin
        ),
    )
    with caplog.at_level(logging.DEBUG, logger="app"):
        result: PushResult | str
        try:
            result = await _send(sender, BrowserSubscription().build_target(address))
        except (ValueError, httpx.InvalidURL) as error:
            # Such an error would stop the messages to all other users.
            result = f"raised {type(error).__name__}"

    assert result == REFUSED
    assert requests == []
    (record,) = [record for record in caplog.records if record.name.startswith("app.")]
    logged_text = " ".join(str(value) for value in vars(record).values())
    is_hidden = [text not in logged_text for text in ("xn--", ".com", "aaaa")]
    assert is_hidden == [True] * 3
    assert vars(record).get("error_type") is not None


async def test_a_cancelled_task_stays_cancelled() -> None:
    async with run_local_push_server(_stay_silent) as server:
        target = BrowserSubscription().build_target(server.endpoint_url)
        task = asyncio.create_task(_send(_build_sender(server.origin), target))
        async with asyncio.timeout(5):
            while not server.requests:
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.wait([task], timeout=5)

    assert task.cancelled()


async def test_a_wrong_certificate_gets_no_message(tmp_path: Path) -> None:
    certificates = create_test_certificates(tmp_path, "localhost")

    async with run_local_tls_server(certificates) as server:
        origin = f"https://localhost:{server.port}"
        result = await _send(
            _build_sender(origin), BrowserSubscription().build_target(f"{origin}/x")
        )

    assert result == TEMPORARY
    assert server.requests == []


@pytest.mark.parametrize("broken_field", ["public_key", "authentication_secret"])
async def test_a_broken_key_of_one_browser_is_only_a_result(
    broken_field: str,
) -> None:
    async with run_local_push_server(answer_with(201)) as server:
        target = BrowserSubscription().build_target(server.endpoint_url)
        result = await _send(
            _build_sender(server.origin), replace(target, **{broken_field: "broken"})
        )

    assert result == REFUSED
    assert server.requests == []


@pytest.mark.parametrize(
    ("time_to_live", "is_allowed"),
    [
        (timedelta(0), True),
        (timedelta(days=28), True),
        (timedelta(seconds=-1), False),
        (timedelta(days=28, seconds=1), False),
    ],
)
async def test_the_time_to_live_has_limits(
    time_to_live: timedelta, *, is_allowed: bool
) -> None:
    async with run_local_push_server(answer_with(201)) as server:
        sender = _build_sender(server.origin)
        target = BrowserSubscription().build_target(server.endpoint_url)
        was_refused = False
        try:
            await sender.send_message(
                target, MESSAGE, time_to_live=time_to_live, urgency=PushUrgency.LOW
            )
        except ValueError:
            was_refused = True

    assert was_refused is not is_allowed
    assert len(server.requests) == int(is_allowed)


@pytest.mark.parametrize(
    ("answer", "level"),
    [
        (answer_with(201), None),
        (answer_with(410), logging.INFO),
        (answer_with(429), logging.WARNING),
        (answer_with(400), logging.WARNING),
        (_cut_the_connection, logging.WARNING),
    ],
)
async def test_no_log_line_shows_the_address_a_key_or_the_message(
    answer: PushAnswer, level: int | None, caplog: pytest.LogCaptureFixture
) -> None:
    vapid_keys = _build_vapid_keys()
    with caplog.at_level(logging.DEBUG, logger="app"):
        async with run_local_push_server(answer) as server:
            target = BrowserSubscription().build_target(server.endpoint_url)
            await _send(_build_sender(server.origin, vapid_keys), target)

    records = [record for record in caplog.records if record.name.startswith("app.")]
    assert [record.levelno for record in records] == ([] if level is None else [level])
    logged_text = " ".join(
        str(value) for record in records for value in vars(record).values()
    )
    # Only yes or no, so a failed test shows no value.
    is_hidden = [
        secret not in logged_text
        for secret in (
            "invented-device",
            server.origin,
            target.public_key,
            target.authentication_secret,
            vapid_keys.public_key,
            "push@example.com",
            "vapid t=",
            "Secret",
            "answer-of-the-push-service",
        )
    ]
    assert is_hidden == [True] * 9


async def test_the_fake_keeps_messages_and_gives_the_chosen_result() -> None:
    sender = FakeWebPushSender()
    target = BrowserSubscription().build_target()
    gone_target = BrowserSubscription().build_target("https://web.push.apple.com/gone")
    gone = PushResult(PushOutcome.SUBSCRIPTION_GONE)
    sender.results_by_endpoint_url[gone_target.endpoint_url] = gone

    results = [await _send(sender, target), await _send(sender, gone_target)]

    assert isinstance(sender, WebPushSender)
    assert isinstance(_build_sender("http://127.0.0.1"), WebPushSender)
    assert results == [ACCEPTED, gone]
    assert [sent.target for sent in sender.sent_messages] == [target, gone_target]
    with pytest.raises(PushMessageTooLongError):
        await sender.send_message(
            target,
            PushMessage(title="a" * 3_000, body="", url=""),
            time_to_live=timedelta(0),
            urgency=PushUrgency.LOW,
        )
