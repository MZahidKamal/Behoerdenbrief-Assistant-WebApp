"""API tests: the route that Stripe calls (T-307, API_DESIGN §4.8, SECURITY §14)."""

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import replace

import allure
import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from app.core import general_rate_limit_middleware
from app.core.rate_limit import RateLimit
from app.features.billing import webhook_service
from app.features.billing.webhook_service import MAXIMUM_WEBHOOK_BODY_BYTES
from app.integrations.payment.stripe_webhook import StripeEventReader
from tests.support.recorded_task_sender import RecordedTaskSender
from tests.support.stripe_events import (
    CUSTOMER_ID,
    PRIVATE_TEXTS,
    WEBHOOK_SECRET,
    build_event_body,
    sign_event,
)

pytestmark = [allure.feature("billing"), allure.story("API_DESIGN §4.8")]

WEBHOOK_PATH = "/api/v1/billing/webhook"
TASK_NAME = "app.features.billing.tasks.process_stripe_event"


@pytest.fixture
def webhook_client(
    access_level_application: FastAPI, access_level_client: httpx.AsyncClient
) -> httpx.AsyncClient:
    """Give a client for the app that knows the webhook secret."""
    access_level_application.state.payment_event_reader = StripeEventReader(
        SecretStr(WEBHOOK_SECRET)
    )
    return access_level_client


async def _send(
    client: httpx.AsyncClient, body: bytes, signature: str | None = None
) -> httpx.Response:
    return await client.post(
        WEBHOOK_PATH,
        content=body,
        headers={"Stripe-Signature": signature or sign_event(body)},
    )


def _assert_refused(response: httpx.Response) -> None:
    assert (response.status_code, response.json().get("code")) == (
        400,
        "invalid_stripe_signature",
    )


async def test_event_goes_to_the_worker_with_ids_only(
    webhook_client: httpx.AsyncClient, task_sender: RecordedTaskSender
) -> None:
    body = build_event_body("evt_1", "invoice.paid")

    response = await _send(webhook_client, body)

    assert (response.status_code, response.content) == (200, b"")
    assert task_sender.sent_provider_tasks == [
        (TASK_NAME, ("evt_1", "invoice.paid", CUSTOMER_ID))
    ]
    assert task_sender.sent_tasks == []


async def test_event_that_we_do_not_need_gets_200_and_no_work(
    webhook_client: httpx.AsyncClient, task_sender: RecordedTaskSender
) -> None:
    # Without this answer Stripe would hold back a new invoice for three days.
    response = await _send(
        webhook_client, build_event_body(event_type="invoice.created")
    )

    assert response.status_code == 200
    assert task_sender.sent_provider_tasks == []


async def test_event_without_a_signature_is_refused(
    webhook_client: httpx.AsyncClient, task_sender: RecordedTaskSender
) -> None:
    response = await webhook_client.post(WEBHOOK_PATH, content=build_event_body())

    _assert_refused(response)
    assert task_sender.sent_provider_tasks == []


async def test_wrong_old_and_live_events_are_refused(
    webhook_client: httpx.AsyncClient, task_sender: RecordedTaskSender
) -> None:
    body = build_event_body()
    live_body = build_event_body(livemode=True)

    _assert_refused(
        await _send(webhook_client, body, sign_event(body, "whsec_" + "other"))
    )
    _assert_refused(
        await _send(webhook_client, body, sign_event(body, age_seconds=400))
    )
    _assert_refused(await _send(webhook_client, body + b" ", sign_event(body)))
    _assert_refused(await _send(webhook_client, live_body))
    assert task_sender.sent_provider_tasks == []


async def test_lost_queue_gives_503_so_stripe_sends_again(
    webhook_client: httpx.AsyncClient, task_sender: RecordedTaskSender
) -> None:
    task_sender.is_unavailable = True
    body = build_event_body()

    response = await _send(webhook_client, body)

    # The status first: a wrong `200` has no body that could be read.
    assert response.status_code == 503
    assert response.json().get("code") == "service_unavailable"

    task_sender.is_unavailable = False
    assert (await _send(webhook_client, body)).status_code == 200
    assert len(task_sender.sent_provider_tasks) == 1


async def test_without_a_secret_the_route_is_off(
    access_level_client: httpx.AsyncClient, task_sender: RecordedTaskSender
) -> None:
    response = await _send(access_level_client, build_event_body())

    assert (response.status_code, response.json().get("code")) == (
        503,
        "service_unavailable",
    )
    assert task_sender.sent_provider_tasks == []


# The body.


@pytest.mark.parametrize(
    ("extra_bytes", "status"), [(0, 200), (1, 400), (40 * 1024 * 1024, 400)]
)
async def test_body_has_a_limit(
    webhook_client: httpx.AsyncClient, extra_bytes: int, status: int
) -> None:
    body = build_event_body()
    body += b" " * (MAXIMUM_WEBHOOK_BODY_BYTES + extra_bytes - len(body))

    response = await _send(webhook_client, body)

    assert response.status_code == status


async def test_body_without_a_length_is_counted(
    webhook_client: httpx.AsyncClient,
) -> None:
    body = build_event_body()
    sent_parts = 0

    async def send_parts() -> AsyncIterator[bytes]:
        nonlocal sent_parts
        yield body
        for _ in range(100):
            sent_parts += 1
            yield b" " * 64 * 1024

    response = await webhook_client.post(
        WEBHOOK_PATH,
        content=send_parts(),
        headers={"Stripe-Signature": sign_event(body)},
    )

    _assert_refused(response)
    # The route stops reading at the limit.
    assert sent_parts < 10


async def test_slow_body_is_refused(
    webhook_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(webhook_service, "WEBHOOK_BODY_WAIT_SECONDS", 0.05)
    body = build_event_body()

    async def send_slowly() -> AsyncIterator[bytes]:
        yield body
        await asyncio.sleep(5)
        yield b""

    async with asyncio.timeout(3):
        response = await webhook_client.post(
            WEBHOOK_PATH,
            content=send_slowly(),
            headers={"Stripe-Signature": sign_event(body)},
        )

    _assert_refused(response)


@pytest.mark.parametrize("content_length", ["abc", "\u0663", "9" * 5000])
async def test_strange_length_gives_no_error_500(
    webhook_client: httpx.AsyncClient, content_length: str
) -> None:
    body = build_event_body()

    response = await webhook_client.post(
        WEBHOOK_PATH,
        content=body,
        headers={
            b"Stripe-Signature": sign_event(body).encode(),
            b"Content-Length": content_length.encode(),
        },
    )

    assert response.status_code in {200, 400}


# The rate limit.


async def test_events_have_their_own_limit_per_address(
    webhook_client: httpx.AsyncClient, access_level_application: FastAPI
) -> None:
    groups = access_level_application.state.rate_limit_groups
    one = RateLimit(
        name="general_ip",
        limit=1,
        window_seconds=60,
        allow_requests_when_store_unavailable=True,
    )
    access_level_application.state.rate_limit_groups = replace(
        groups,
        general_ip=one,
        payment_webhook_ip=replace(one, name="payment_webhook_ip", limit=3),
    )
    body = build_event_body()

    statuses = [(await _send(webhook_client, body)).status_code for _ in range(4)]
    plans = [
        (await webhook_client.get("/api/v1/billing/plans")).status_code
        for _ in range(2)
    ]

    assert statuses == [200, 200, 200, 429]
    # The events did not use up the general limit.
    assert plans == [401, 429]


def test_limit_lets_a_real_burst_pass(access_level_application: FastAPI) -> None:
    limit = access_level_application.state.rate_limit_groups.payment_webhook_ip

    assert (limit.limit, limit.window_seconds) == (600, 60)
    assert limit.allow_requests_when_store_unavailable


def test_limited_path_is_the_path_of_the_route(
    access_level_application: FastAPI,
) -> None:
    path = access_level_application.url_path_for("receive_stripe_event")

    assert path == general_rate_limit_middleware.PAYMENT_WEBHOOK_PATH


async def test_no_line_holds_a_private_value(
    webhook_client: httpx.AsyncClient,
    task_sender: RecordedTaskSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    body = build_event_body()

    with caplog.at_level(logging.DEBUG, logger="app"):
        await _send(webhook_client, body)
        await _send(webhook_client, body, sign_event(body, age_seconds=400))
        task_sender.is_unavailable = True
        await _send(webhook_client, body)

    assert caplog.records
    shown_text = "".join(str(vars(record)) for record in caplog.records)
    for text in (*PRIVATE_TEXTS, WEBHOOK_SECRET[-4:], CUSTOMER_ID):
        assert text not in shown_text
