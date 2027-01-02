"""Unit tests: the Stripe adapter with a fake transport (ARCHITECTURE §8)."""

import ast
import asyncio
import logging
import os
import subprocess
import sys
import traceback
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

import allure
import httpx
import pytest
import stripe
from pydantic import SecretStr

import app
from app.integrations.payment import stripe_http_client
from app.integrations.payment.base import (
    CheckoutSessionStatus,
    NewCheckoutSession,
    PaymentAccountRefusedError,
    PaymentAdapter,
    PaymentObjectNotFoundError,
    PaymentProviderError,
    PaymentProviderUnavailableError,
    PaymentRequestConflictError,
    PaymentRequestRefusedError,
    ProviderInvoice,
    ProviderSubscription,
)
from app.integrations.payment.fake import FakePaymentAdapter
from app.integrations.payment.stripe_payment import StripePaymentAdapter
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server"), allure.story("ARCHITECTURE §8")]

# Built from two parts, so no scanner takes it for a real key.
SECRET_KEY = "sk_test_" + "inventedKey0123"
USER_ID = UUID("11111111-1111-4111-8111-111111111111")
PLAN_ID = UUID("22222222-2222-4222-8222-222222222222")
PLAN_PRICE_ID = UUID("33333333-3333-4333-8333-333333333333")
CLICK_ID = UUID("44444444-4444-4444-8444-444444444444")
EMAIL_ADDRESS = "invented-user@example.com"
NOW = datetime(2027, 1, 1, 12, 0, 30, tzinfo=UTC)
# The whole minutes from 1970 to `NOW`.
MINUTE = 29980080
RETURN_URL = "https://app.example/subscription"
PAYMENT_URL = "https://checkout.stripe.com/c/pay/cs_test_1#private-part"
STRIPE_TEXT = f"Invented text about {EMAIL_ADDRESS} and {SECRET_KEY}"

PRICE: dict[str, Any] = {
    "id": "price_1",
    "object": "price",
    "active": True,
    "currency": "eur",
    "product": f"plan_{PLAN_ID}",
    "recurring": {"interval": "month", "interval_count": 1},
    "unit_amount": 999,
}
SESSION: dict[str, Any] = {
    "id": "cs_test_1",
    "object": "checkout.session",
    "created": 1_799_913_600,
    "expires_at": 1_800_000_000,
    "metadata": {"plan_price_id": str(PLAN_PRICE_ID)},
    "payment_method_types": ["card", "paypal"],
    "status": "open",
    "url": PAYMENT_URL,
}
NEW_SESSION = NewCheckoutSession(
    user_id=USER_ID,
    customer_id="cus_1",
    plan_price_id=PLAN_PRICE_ID,
    provider_price_id="price_1",
    previous_session_id="cs_test_0",
    return_url=RETURN_URL,
)

type Answer = httpx.Response | Exception
type AdapterCall = Callable[[StripePaymentAdapter], Awaitable[object]]


class RecordedStripe:
    """Gives the answers in order and keeps every request."""

    def __init__(self, *answers: Answer) -> None:
        self._answers = list(answers)
        self.requests: list[httpx.Request] = []
        self.clock = ManualClock(NOW)
        self.adapter = StripePaymentAdapter(
            SecretStr(SECRET_KEY),
            http_transport=httpx.MockTransport(self._answer),
            clock=self.clock,
        )

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def read_form(self) -> dict[str, list[str]]:
        """Read the body of the only request."""
        (request,) = self.requests
        return parse_qs(request.content.decode(), strict_parsing=True)


def _build_list(*items: dict[str, Any], has_more: bool = False) -> httpx.Response:
    return httpx.Response(
        200,
        json={"object": "list", "data": items, "has_more": has_more, "url": "/v1/x"},
    )


def _build_error(
    status_code: int,
    error_code: str | None = None,
    error_type: str = "invalid_request_error",
) -> httpx.Response:
    return httpx.Response(
        status_code,
        headers={"Request-Id": "req_Invented1"},
        json={
            "error": {"type": error_type, "code": error_code, "message": STRIPE_TEXT}
        },
    )


# Read before the fixture below replaces it.
REAL_WAIT_BEFORE_A_REPEAT = stripe_http_client.StripeHttpClient.sleep_async


@pytest.fixture(autouse=True)
def _do_not_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    async def do_not_wait(_client: object, _seconds: float) -> None:
        return None

    monkeypatch.setattr(stripe_http_client.StripeHttpClient, "sleep_async", do_not_wait)


CREATING_CALLS: dict[str, tuple[AdapterCall, dict[str, Any], str]] = {
    "product": (
        lambda adapter: adapter.create_product(PLAN_ID, "Basic"),
        {"id": f"plan_{PLAN_ID}", "object": "product"},
        f"product-{PLAN_ID}-{MINUTE}",
    ),
    "price": (
        lambda adapter: adapter.create_monthly_price(
            PLAN_PRICE_ID, product_id="plan_1", amount_cents=999, currency="EUR"
        ),
        PRICE,
        f"price-{PLAN_PRICE_ID}-{MINUTE}",
    ),
    "customer": (
        lambda adapter: adapter.create_customer(USER_ID, EMAIL_ADDRESS),
        {"id": "cus_1", "object": "customer"},
        f"customer-{USER_ID}-{MINUTE}",
    ),
    "session": (
        lambda adapter: adapter.create_checkout_session(NEW_SESSION),
        SESSION,
        f"checkout-{USER_ID}-after-cs_test_0-{MINUTE}",
    ),
    "portal": (
        lambda adapter: adapter.create_portal_session(
            "cus_1", return_url=RETURN_URL, click_id=CLICK_ID
        ),
        {
            "id": "bps_1",
            "object": "billing_portal.session",
            "url": "https://billing.stripe.com/p/session/1",
        },
        f"portal-{CLICK_ID}",
    ),
}
OTHER_CALLS: dict[str, AdapterCall] = {
    "find_price": lambda adapter: adapter.find_price(PLAN_PRICE_ID),
    "count_copies": lambda adapter: adapter.count_plan_copies(PLAN_ID, PLAN_PRICE_ID),
    "find_customer": lambda adapter: adapter.find_customer(USER_ID, EMAIL_ADDRESS),
    "list_sessions": lambda adapter: adapter.list_checkout_sessions("cus_1"),
    "get_session": lambda adapter: adapter.get_checkout_session("cs_test_1"),
    "end_session": lambda adapter: adapter.end_checkout_session("cs_test_1"),
    "subscriptions": lambda adapter: adapter.list_running_subscriptions("cus_1"),
    "all_subscriptions": lambda adapter: adapter.list_subscriptions("cus_1"),
    "invoices": lambda adapter: adapter.list_invoices("cus_1"),
    "customers_of_user": lambda adapter: adapter.list_customers_of_user(
        USER_ID, EMAIL_ADDRESS
    ),
    "owner": lambda adapter: adapter.get_user_id_of_customer("cus_1"),
    "cancel": lambda adapter: adapter.cancel_subscription("sub_1"),
    "payment_on_its_way": lambda adapter: adapter.has_payment_on_its_way("cus_1"),
    "payment_methods": lambda adapter: adapter.list_payment_method_ids("cus_1"),
    "remove_method": lambda adapter: adapter.remove_payment_method("pm_1"),
}
ALL_CALLS = {name: call for name, (call, _, _) in CREATING_CALLS.items()} | OTHER_CALLS


def test_both_adapters_match_the_interface() -> None:
    assert isinstance(RecordedStripe().adapter, PaymentAdapter)
    assert isinstance(FakePaymentAdapter(), PaymentAdapter)


def test_only_the_payment_package_imports_stripe() -> None:
    app_folder = Path(app.__file__).parent
    importing_files = set()
    for file in app_folder.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            if any(name.split(".")[0] == "stripe" for name in names):
                importing_files.add(file.relative_to(app_folder).parent.as_posix())

    assert importing_files == {"integrations/payment"}


def test_there_is_no_global_key_and_no_telemetry() -> None:
    RecordedStripe()

    assert stripe.api_key is None
    assert stripe.enable_telemetry is False


async def test_a_request_has_only_the_needed_headers() -> None:
    recorded_stripe = RecordedStripe(_build_list(), _build_list())

    # Numbers about the first call would be in the second one.
    await recorded_stripe.adapter.find_price(PLAN_PRICE_ID)
    await recorded_stripe.adapter.find_price(PLAN_PRICE_ID)

    request = recorded_stripe.requests[1]
    assert request.url.host == "api.stripe.com"
    assert request.headers["Stripe-Version"] == "2026-12-16.endive"
    assert request.headers["Authorization"] == f"Bearer {SECRET_KEY}"
    assert request.headers["User-Agent"] == "Stripe/v1 PythonBindings/17.2.0"
    assert not [name for name in request.headers if name.startswith("x-stripe")]


@pytest.mark.parametrize("name", CREATING_CALLS)
async def test_a_creating_call_has_a_key_from_our_ids(name: str) -> None:
    call, answer, expected_key = CREATING_CALLS[name]
    recorded_stripe = RecordedStripe(httpx.Response(200, json=answer))

    await call(recorded_stripe.adapter)

    (request,) = recorded_stripe.requests
    assert request.method == "POST"
    assert request.headers.get("Idempotency-Key") == expected_key


@pytest.mark.parametrize("name", ["product", "price", "customer", "session"])
async def test_a_broken_answer_blocks_a_key_only_for_its_minute(name: str) -> None:
    call, answer, _ = CREATING_CALLS[name]
    recorded_stripe = RecordedStripe(
        *(httpx.Response(200, json=answer) for _ in range(3))
    )

    await call(recorded_stripe.adapter)
    recorded_stripe.clock.move_forward(timedelta(seconds=29))
    await call(recorded_stripe.adapter)
    recorded_stripe.clock.move_forward(timedelta(seconds=1))
    await call(recorded_stripe.adapter)

    first_key, same_minute_key, next_minute_key = (
        request.headers.get("Idempotency-Key") for request in recorded_stripe.requests
    )
    assert same_minute_key == first_key
    assert next_minute_key != first_key


@pytest.mark.parametrize("name", CREATING_CALLS)
async def test_a_creating_call_is_repeated_with_the_same_key(name: str) -> None:
    call, answer, expected_key = CREATING_CALLS[name]
    recorded_stripe = RecordedStripe(
        httpx.ConnectError("invented"),
        _build_error(409, "idempotency_key_in_use", "idempotency_error"),
        httpx.Response(200, json=answer),
    )

    await call(recorded_stripe.adapter)

    requests = recorded_stripe.requests
    assert [request.headers.get("Idempotency-Key") for request in requests] == (
        [expected_key] * 3
    )
    assert len({request.content for request in requests}) == 1


@pytest.mark.parametrize("name", OTHER_CALLS)
async def test_a_call_without_our_key_is_never_repeated(name: str) -> None:
    recorded_stripe = RecordedStripe(_build_error(500), _build_list())

    with pytest.raises(PaymentProviderUnavailableError):
        await OTHER_CALLS[name](recorded_stripe.adapter)

    assert len(recorded_stripe.requests) == 1


@pytest.mark.parametrize(
    ("answer", "error_class"),
    [
        (httpx.ConnectError("invented"), PaymentProviderUnavailableError),
        (httpx.ReadTimeout("invented"), PaymentProviderUnavailableError),
        (_build_error(409, "lock_timeout"), PaymentProviderUnavailableError),
        (_build_error(429, "rate_limit"), PaymentProviderUnavailableError),
        (_build_error(500, None, "api_error"), PaymentProviderUnavailableError),
        (_build_error(503, None, "api_error"), PaymentProviderUnavailableError),
        (httpx.Response(200, text="no json"), PaymentProviderUnavailableError),
        (httpx.Response(302), PaymentProviderUnavailableError),
        (_build_error(401), PaymentAccountRefusedError),
        (_build_error(403, "account_invalid"), PaymentAccountRefusedError),
        (_build_error(404), PaymentObjectNotFoundError),
        (_build_error(400, "resource_missing"), PaymentObjectNotFoundError),
        (_build_error(400, "parameter_missing"), PaymentRequestRefusedError),
        (_build_error(402, "card_declined", "card_error"), PaymentRequestRefusedError),
        (_build_error(400, None, "idempotency_error"), PaymentRequestConflictError),
    ],
)
async def test_each_problem_becomes_our_own_error(
    answer: Answer, error_class: type[PaymentProviderError]
) -> None:
    recorded_stripe = RecordedStripe(answer)

    with pytest.raises(PaymentProviderError) as error_information:
        await recorded_stripe.adapter.find_price(PLAN_PRICE_ID)

    assert type(error_information.value) is error_class


@pytest.mark.parametrize("name", ALL_CALLS)
async def test_no_log_and_no_error_shows_a_private_value(
    name: str, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    recorded_stripe = RecordedStripe(_build_error(400, "parameter_missing"))

    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(PaymentRequestRefusedError) as error_information,
    ):
        await ALL_CALLS[name](recorded_stripe.adapter)

    error = error_information.value
    assert error.error_code == "parameter_missing"
    assert error.provider_request_id == "req_Invented1"
    # Nothing of the package hangs on our error, so no report can read it.
    assert error.__cause__ is None
    assert error.__context__ is None
    (record,) = caplog.records
    assert vars(record).get("provider_request_id") == "req_Invented1"
    shown_text = "".join(
        [
            *traceback.format_exception(error),
            repr(error),
            *(str(value) for value in vars(record).values()),
            *capsys.readouterr(),
        ]
    )
    for private_value in (SECRET_KEY, EMAIL_ADDRESS, "Invented text", "cus_1"):
        assert private_value not in shown_text


async def test_a_strange_code_reaches_no_log(caplog: pytest.LogCaptureFixture) -> None:
    answer = httpx.Response(
        400,
        headers={"Request-Id": EMAIL_ADDRESS},
        json={"error": {"type": "invalid_request_error", "code": EMAIL_ADDRESS}},
    )
    recorded_stripe = RecordedStripe(answer)

    with (
        caplog.at_level(logging.DEBUG, logger="app"),
        pytest.raises(PaymentRequestRefusedError) as error_information,
    ):
        await recorded_stripe.adapter.find_price(PLAN_PRICE_ID)

    assert error_information.value.error_code is None
    assert error_information.value.provider_request_id is None
    (record,) = caplog.records
    assert EMAIL_ADDRESS not in str(vars(record))


def test_stripe_log_in_the_environment_prints_nothing() -> None:
    # The package reads the variable at its import, so this needs a new process.
    program = f"""
import asyncio, httpx
from uuid import uuid4
from pydantic import SecretStr
from app.integrations.payment.stripe_payment import StripePaymentAdapter
answer = {{"id": "cus_1", "object": "customer", "email": "{EMAIL_ADDRESS}"}}
transport = httpx.MockTransport(lambda request: httpx.Response(200, json=answer))
adapter = StripePaymentAdapter(SecretStr("{SECRET_KEY}"), http_transport=transport)
print(asyncio.run(adapter.create_customer(uuid4(), "{EMAIL_ADDRESS}")))
"""
    finished_process = subprocess.run(  # noqa: S603  (our own fixed program)
        [sys.executable, "-c", program],
        env=os.environ | {"STRIPE_LOG": "debug"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert finished_process.stdout.split() == ["cus_1"]
    # Every log line of the package starts with `message=`. It can also print one
    # fixed line at its import, which depends on who started the process.
    assert "message=" not in finished_process.stderr
    assert EMAIL_ADDRESS not in finished_process.stderr


async def test_a_slow_answer_ends_at_the_time_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def answer_never(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(60)
        raise AssertionError("the time limit did not work")

    monkeypatch.setattr(stripe_http_client, "STRIPE_REQUEST_TIMEOUT_SECONDS", 0.05)
    adapter = StripePaymentAdapter(
        SecretStr(SECRET_KEY), http_transport=httpx.MockTransport(answer_never)
    )

    async with asyncio.timeout(5):
        with pytest.raises(PaymentProviderUnavailableError):
            await adapter.find_price(PLAN_PRICE_ID)


async def test_a_very_long_answer_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stripe_http_client, "MAXIMUM_ANSWER_LENGTH", 10)
    recorded_stripe = RecordedStripe(_build_list())

    with pytest.raises(PaymentProviderUnavailableError):
        await recorded_stripe.adapter.find_price(PLAN_PRICE_ID)


async def test_the_client_waits_before_a_repeat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waited_seconds: list[float] = []

    async def record_wait(seconds: float) -> None:
        waited_seconds.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", record_wait)

    await REAL_WAIT_BEFORE_A_REPEAT(stripe_http_client.StripeHttpClient(), 0.5)

    assert waited_seconds == [0.5]


async def test_the_client_sends_only_to_the_stripe_api() -> None:
    requests: list[httpx.Request] = []

    def record_request(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _build_list()

    client = stripe_http_client.StripeHttpClient(httpx.MockTransport(record_request))

    for address in ("http://api.stripe.com/v1/x", "https://files.stripe.com/v1/x"):
        with pytest.raises(stripe.APIConnectionError):
            await client.request_async("GET", address, {})

    assert requests == []
    await client.close_async()


async def test_product_gets_our_own_id_and_the_plan_name() -> None:
    recorded_stripe = RecordedStripe(
        httpx.Response(200, json={"id": f"plan_{PLAN_ID}", "object": "product"})
    )

    product_id = await recorded_stripe.adapter.create_product(PLAN_ID, "Basic")

    assert product_id == f"plan_{PLAN_ID}"
    assert recorded_stripe.read_form() == {
        "id": [product_id],
        "name": ["Basic"],
        "metadata[plan_id]": [str(PLAN_ID)],
    }


async def test_an_existing_product_is_used_again() -> None:
    recorded_stripe = RecordedStripe(_build_error(400, "resource_already_exists"))

    product_id = await recorded_stripe.adapter.create_product(PLAN_ID, "Basic")

    assert product_id == f"plan_{PLAN_ID}"


async def test_price_has_whole_cents_and_our_lookup_key() -> None:
    recorded_stripe = RecordedStripe(httpx.Response(200, json=PRICE))

    price = await recorded_stripe.adapter.create_monthly_price(
        PLAN_PRICE_ID, product_id="plan_1", amount_cents=999, currency="EUR"
    )

    assert recorded_stripe.read_form() == {
        "product": ["plan_1"],
        "unit_amount": ["999"],
        "currency": ["eur"],
        "recurring[interval]": ["month"],
        "recurring[interval_count]": ["1"],
        "lookup_key": [f"plan_price_{PLAN_PRICE_ID}"],
        "metadata[plan_price_id]": [str(PLAN_PRICE_ID)],
    }
    assert price.price_id == "price_1"
    assert (price.amount_cents, price.currency) == (999, "EUR")
    assert price.is_monthly
    assert price.is_active


@pytest.mark.parametrize(
    "recurring",
    [
        None,
        {"interval": "year", "interval_count": 1},
        {"interval": "month", "interval_count": 3},
    ],
)
async def test_a_price_with_another_interval_is_not_monthly(
    recurring: dict[str, Any] | None,
) -> None:
    recorded_stripe = RecordedStripe(_build_list(PRICE | {"recurring": recurring}))

    price = await recorded_stripe.adapter.find_price(PLAN_PRICE_ID)

    assert price is not None
    assert not price.is_monthly


async def test_a_missing_price_is_none() -> None:
    recorded_stripe = RecordedStripe(_build_list())

    assert await recorded_stripe.adapter.find_price(PLAN_PRICE_ID) is None
    (request,) = recorded_stripe.requests
    assert list(request.url.params.values()) == [f"plan_price_{PLAN_PRICE_ID}", "1"]


async def test_customer_gets_only_the_address_and_our_user_id() -> None:
    recorded_stripe = RecordedStripe(
        httpx.Response(200, json={"id": "cus_1", "object": "customer"})
    )

    customer_id = await recorded_stripe.adapter.create_customer(USER_ID, EMAIL_ADDRESS)

    assert customer_id == "cus_1"
    assert recorded_stripe.read_form() == {
        "email": [EMAIL_ADDRESS],
        "metadata[user_id]": [str(USER_ID)],
    }


def _build_customer(customer_id: str, user_id: UUID | None) -> dict[str, Any]:
    metadata = None if user_id is None else {"user_id": str(user_id)}
    return {"id": customer_id, "object": "customer", "metadata": metadata}


@pytest.mark.parametrize(
    ("items", "expected_id"),
    [
        ([], None),
        ([_build_customer("cus_other", PLAN_ID), _build_customer("cus_0", None)], None),
        # Stripe gives the newest first. Every request must take the same one.
        (
            [_build_customer("cus_2", USER_ID), _build_customer("cus_1", USER_ID)],
            "cus_1",
        ),
    ],
    ids=["none", "other-users", "two"],
)
async def test_customer_is_found_in_the_list_by_our_user_id(
    items: list[dict[str, Any]], expected_id: str | None
) -> None:
    recorded_stripe = RecordedStripe(_build_list(*items))

    customer_id = await recorded_stripe.adapter.find_customer(USER_ID, EMAIL_ADDRESS)

    assert customer_id == expected_id
    (request,) = recorded_stripe.requests
    # Not the search: it shows a new customer only after about a minute.
    assert request.url.path == "/v1/customers"
    assert dict(request.url.params) == {"email": EMAIL_ADDRESS, "limit": "100"}


async def test_copies_of_a_plan_are_counted_by_our_ids() -> None:
    product = {"object": "product", "metadata": {"plan_id": str(PLAN_ID)}}
    price = PRICE | {"metadata": {"plan_price_id": str(PLAN_PRICE_ID)}}
    recorded_stripe = RecordedStripe(
        _build_list(product, product | {"metadata": None}), _build_list(price, price)
    )

    copies = await recorded_stripe.adapter.count_plan_copies(PLAN_ID, PLAN_PRICE_ID)

    assert copies == (1, 2)


async def test_copies_are_never_counted_in_a_part_of_a_list() -> None:
    recorded_stripe = RecordedStripe(_build_list(has_more=True))

    with pytest.raises(PaymentProviderUnavailableError):
        await recorded_stripe.adapter.count_plan_copies(PLAN_ID, PLAN_PRICE_ID)


async def test_checkout_has_no_trial_and_no_list_of_methods() -> None:
    recorded_stripe = RecordedStripe(httpx.Response(200, json=SESSION))

    session = await recorded_stripe.adapter.create_checkout_session(NEW_SESSION)

    # The full body: a new field, for example a trial, makes this test fail.
    assert recorded_stripe.read_form() == {
        "mode": ["subscription"],
        "customer": ["cus_1"],
        "line_items[0][price]": ["price_1"],
        "line_items[0][quantity]": ["1"],
        "success_url": [RETURN_URL],
        "cancel_url": [RETURN_URL],
        "metadata[user_id]": [str(USER_ID)],
        "metadata[plan_price_id]": [str(PLAN_PRICE_ID)],
        "subscription_data[metadata][user_id]": [str(USER_ID)],
        "subscription_data[metadata][plan_price_id]": [str(PLAN_PRICE_ID)],
        "adaptive_pricing[enabled]": ["false"],
    }
    assert session.status == CheckoutSessionStatus.OPEN
    assert session.plan_price_id == PLAN_PRICE_ID
    assert session.created_at == datetime.fromtimestamp(1_799_913_600, UTC)
    assert session.expires_at == datetime.fromtimestamp(1_800_000_000, UTC)
    assert session.payment_url == PAYMENT_URL
    assert session.payment_method_types == ("card", "paypal")
    assert PAYMENT_URL not in repr(session)


async def test_sessions_keep_their_order_and_state() -> None:
    complete = SESSION | {"id": "cs_test_2", "status": "complete", "url": None}
    foreign = SESSION | {"id": "cs_test_0", "status": "expired", "metadata": None}
    recorded_stripe = RecordedStripe(_build_list(complete, SESSION, foreign))

    sessions = await recorded_stripe.adapter.list_checkout_sessions("cus_1")

    assert [
        (session.session_id, session.status, session.plan_price_id)
        for session in sessions
    ] == [
        ("cs_test_2", CheckoutSessionStatus.COMPLETE, PLAN_PRICE_ID),
        ("cs_test_1", CheckoutSessionStatus.OPEN, PLAN_PRICE_ID),
        ("cs_test_0", CheckoutSessionStatus.EXPIRED, None),
    ]
    assert sessions[2].payment_url is None
    (request,) = recorded_stripe.requests
    assert request.url.params["customer"] == "cus_1"


async def test_a_session_is_read_and_ended_by_its_id() -> None:
    recorded_stripe = RecordedStripe(
        httpx.Response(200, json=SESSION), httpx.Response(200, json=SESSION)
    )

    session = await recorded_stripe.adapter.get_checkout_session("cs_test_1")
    await recorded_stripe.adapter.end_checkout_session("cs_test_1")

    assert session.session_id == "cs_test_1"
    assert [
        (request.method, request.url.path) for request in recorded_stripe.requests
    ] == [
        ("GET", "/v1/checkout/sessions/cs_test_1"),
        ("POST", "/v1/checkout/sessions/cs_test_1/expire"),
    ]


async def test_every_state_that_has_not_ended_counts_as_running() -> None:
    statuses = [
        "active",
        "past_due",
        "trialing",
        "unpaid",
        "paused",
        "incomplete",
        "a_new_state",
        "canceled",
        "incomplete_expired",
    ]
    recorded_stripe = RecordedStripe(
        _build_list(
            *(
                {
                    "id": f"sub_{status}",
                    "object": "subscription",
                    "status": status,
                    "metadata": {"user_id": str(USER_ID)},
                }
                for status in statuses
            )
        )
    )

    subscriptions = await recorded_stripe.adapter.list_running_subscriptions("cus_1")

    assert [subscription.status for subscription in subscriptions] == statuses[:7]
    assert {subscription.user_id for subscription in subscriptions} == {USER_ID}
    (request,) = recorded_stripe.requests
    assert dict(request.url.params) == {"customer": "cus_1", "limit": "100"}


INVALID_OWNERS: list[dict[str, str]] = [{}, {"user_id": "no-id"}, {"other": "1"}]


@pytest.mark.parametrize("metadata", INVALID_OWNERS)
async def test_an_object_without_our_user_id_has_no_owner(
    metadata: dict[str, str],
) -> None:
    subscription = {
        "id": "sub_1",
        "object": "subscription",
        "status": "active",
        "metadata": metadata,
    }
    recorded_stripe = RecordedStripe(
        _build_list(subscription),
        httpx.Response(200, json=SESSION | {"metadata": metadata}),
        httpx.Response(
            200, json={"id": "cus_1", "object": "customer", "metadata": metadata}
        ),
    )
    adapter = recorded_stripe.adapter

    (running_subscription,) = await adapter.list_running_subscriptions("cus_1")
    session = await adapter.get_checkout_session("cs_test_1")

    assert running_subscription.user_id is None
    assert session.user_id is None
    assert await adapter.get_user_id_of_customer("cus_1") is None


async def test_the_owner_of_a_customer_and_of_a_page_is_read() -> None:
    metadata = {"user_id": str(USER_ID)}
    recorded_stripe = RecordedStripe(
        httpx.Response(
            200, json={"id": "cus_1", "object": "customer", "metadata": metadata}
        ),
        httpx.Response(200, json=SESSION | {"metadata": metadata}),
    )

    owner_id = await recorded_stripe.adapter.get_user_id_of_customer("cus_1")
    session = await recorded_stripe.adapter.get_checkout_session("cs_test_1")

    assert (owner_id, session.user_id) == (USER_ID, USER_ID)
    assert recorded_stripe.requests[0].url.path == "/v1/customers/cus_1"


async def test_a_deleted_customer_is_not_found() -> None:
    recorded_stripe = RecordedStripe(
        httpx.Response(200, json={"id": "cus_1", "object": "customer", "deleted": True})
    )

    with pytest.raises(PaymentObjectNotFoundError):
        await recorded_stripe.adapter.get_user_id_of_customer("cus_1")


async def test_customers_of_a_user_come_from_the_search_and_the_list() -> None:
    recorded_stripe = RecordedStripe(
        httpx.Response(
            200,
            json={
                "object": "search_result",
                "data": [
                    _build_customer("cus_old_address", USER_ID),
                    _build_customer("cus_b", USER_ID),
                    _build_customer("cus_other", PLAN_ID),
                ],
                "has_more": False,
                "url": "/v1/customers/search",
            },
        ),
        # The newest customer is not in the search yet.
        _build_list(
            _build_customer("cus_a_new", USER_ID),
            _build_customer("cus_b", USER_ID),
            _build_customer("cus_same_address", PLAN_ID),
        ),
    )

    customer_ids = await recorded_stripe.adapter.list_customers_of_user(
        USER_ID, EMAIL_ADDRESS
    )

    assert customer_ids == ["cus_a_new", "cus_b", "cus_old_address"]
    search_request, list_request = recorded_stripe.requests
    assert search_request.url.path == "/v1/customers/search"
    assert dict(search_request.url.params) == {
        "query": f"metadata['user_id']:'{USER_ID}'",
        "limit": "100",
    }
    assert dict(list_request.url.params) == {"email": EMAIL_ADDRESS, "limit": "100"}


async def test_customers_without_an_address_come_only_from_the_search() -> None:
    recorded_stripe = RecordedStripe(_build_list(_build_customer("cus_1", USER_ID)))

    customer_ids = await recorded_stripe.adapter.list_customers_of_user(USER_ID, None)

    assert customer_ids == ["cus_1"]
    assert len(recorded_stripe.requests) == 1


async def test_a_cancel_has_no_last_invoice_and_no_credit() -> None:
    recorded_stripe = RecordedStripe(
        httpx.Response(200, json={"id": "sub_1", "object": "subscription"})
    )

    await recorded_stripe.adapter.cancel_subscription("sub_1")

    (request,) = recorded_stripe.requests
    assert (request.method, request.url.path) == ("DELETE", "/v1/subscriptions/sub_1")
    sent_values = dict(request.url.params) | {
        name: values[0] for name, values in parse_qs(request.content.decode()).items()
    }
    assert sent_values == {"invoice_now": "false", "prorate": "false"}


@pytest.mark.parametrize(
    ("statuses", "is_on_its_way"),
    [
        ([], False),
        (["succeeded", "canceled", "requires_payment_method"], False),
        (["succeeded", "processing"], True),
    ],
)
async def test_only_a_processing_payment_is_on_its_way(
    statuses: list[str], is_on_its_way: bool
) -> None:
    recorded_stripe = RecordedStripe(
        _build_list(
            *(
                {"id": f"pi_{number}", "object": "payment_intent", "status": status}
                for number, status in enumerate(statuses)
            )
        )
    )

    assert (
        await recorded_stripe.adapter.has_payment_on_its_way("cus_1") is is_on_its_way
    )
    (request,) = recorded_stripe.requests
    assert dict(request.url.params) == {"customer": "cus_1", "limit": "100"}


async def test_all_kinds_of_payment_methods_are_listed_and_removed() -> None:
    recorded_stripe = RecordedStripe(
        _build_list(
            {"id": "pm_card", "object": "payment_method", "type": "card"},
            {"id": "pm_bank", "object": "payment_method", "type": "sepa_debit"},
        ),
        httpx.Response(200, json={"id": "pm_card", "object": "payment_method"}),
    )

    payment_method_ids = await recorded_stripe.adapter.list_payment_method_ids("cus_1")
    await recorded_stripe.adapter.remove_payment_method("pm_card")

    assert payment_method_ids == ["pm_card", "pm_bank"]
    list_request, remove_request = recorded_stripe.requests
    assert list_request.url.path == "/v1/customers/cus_1/payment_methods"
    # No type, or the other kinds would stay.
    assert dict(list_request.url.params) == {"limit": "100"}
    assert (remove_request.method, remove_request.url.path) == (
        "POST",
        "/v1/payment_methods/pm_card/detach",
    )


@pytest.mark.parametrize(
    "link",
    [
        None,
        "http://checkout.stripe.com/c/pay/1",
        "https://checkout.stripe.com.example/c/pay/1",
        "https://billing.stripe.com/p/session/1",
        "https://checkout.stripe.com@example.com/c/pay/1",
        "https://user@checkout.stripe.com/c/pay/1",
        "https://checkout.stripe.com:8443/c/pay/1",
        "https://checkout.stripe.com/c/\npay",
        "javascript:alert(1)",
    ],
)
async def test_a_wrong_checkout_link_is_refused(link: str | None) -> None:
    recorded_stripe = RecordedStripe(httpx.Response(200, json=SESSION | {"url": link}))

    with pytest.raises(PaymentProviderUnavailableError):
        await recorded_stripe.adapter.create_checkout_session(NEW_SESSION)


@pytest.mark.parametrize(
    "link", ["https://checkout.stripe.com/1", "http://billing.stripe.com/1", None]
)
async def test_a_wrong_portal_link_is_refused(link: str | None) -> None:
    recorded_stripe = RecordedStripe(
        httpx.Response(200, json={"object": "billing_portal.session", "url": link})
    )

    with pytest.raises(PaymentProviderUnavailableError):
        await recorded_stripe.adapter.create_portal_session(
            "cus_1", return_url=RETURN_URL, click_id=CLICK_ID
        )


async def test_portal_gives_the_link_and_gets_our_way_back() -> None:
    call, answer, _ = CREATING_CALLS["portal"]
    recorded_stripe = RecordedStripe(httpx.Response(200, json=answer))

    assert await call(recorded_stripe.adapter) == answer["url"]
    assert recorded_stripe.read_form() == {
        "customer": ["cus_1"],
        "return_url": [RETURN_URL],
    }


# The whole state of a customer (T-308, T-309).

PERIOD_START = 1_800_000_000
PERIOD_END = 1_802_678_400
VISA: dict[str, Any] = {
    "id": "pm_1",
    "object": "payment_method",
    "type": "card",
    "billing_details": {"email": EMAIL_ADDRESS, "name": "Erika Privat"},
    "card": {"brand": "visa", "last4": "4242", "wallet": {"type": "apple_pay"}},
}
SUBSCRIPTION_ITEM: dict[str, Any] = {
    "id": "si_1",
    "object": "subscription_item",
    "current_period_start": PERIOD_START,
    "current_period_end": PERIOD_END,
    "price": PRICE,
}
SUBSCRIPTION: dict[str, Any] = {
    "id": "sub_1",
    "object": "subscription",
    "customer": "cus_1",
    "status": "active",
    "cancel_at": None,
    "cancel_at_period_end": False,
    "canceled_at": None,
    "default_payment_method": VISA,
    "items": {"object": "list", "data": [SUBSCRIPTION_ITEM], "has_more": False},
    "metadata": {"user_id": str(USER_ID), "plan_price_id": str(PLAN_PRICE_ID)},
}
INVOICE: dict[str, Any] = {
    "id": "in_1",
    "object": "invoice",
    "currency": "eur",
    "customer_email": EMAIL_ADDRESS,
    "hosted_invoice_url": "https://invoice.stripe.com/i/acct_1/test_1?s=ap",
    "invoice_pdf": "https://pay.stripe.com/invoice/acct_1/test_1/pdf?s=ap",
    "number": "ABC-0001",
    "parent": {
        "type": "subscription_details",
        "subscription_details": {"subscription": "sub_1", "metadata": {}},
    },
    "status": "paid",
    "status_transitions": {
        "finalized_at": PERIOD_START,
        "marked_uncollectible_at": None,
        "paid_at": PERIOD_START + 60,
        "voided_at": None,
    },
    "total": 999,
}


async def _read_one_subscription(
    changed_values: dict[str, Any], *later_answers: httpx.Response
) -> ProviderSubscription:
    recorded_stripe = RecordedStripe(
        _build_list(SUBSCRIPTION | changed_values), *later_answers
    )
    (subscription,) = await recorded_stripe.adapter.list_subscriptions("cus_1")
    return subscription


async def _read_one_invoice(changed_values: dict[str, Any]) -> ProviderInvoice:
    recorded_stripe = RecordedStripe(_build_list(INVOICE | changed_values))
    (invoice,) = await recorded_stripe.adapter.list_invoices("cus_1")
    return invoice


async def test_subscription_is_read_with_its_period_and_our_ids() -> None:
    recorded_stripe = RecordedStripe(_build_list(SUBSCRIPTION))

    subscriptions = await recorded_stripe.adapter.list_subscriptions("cus_1")

    assert subscriptions == [
        ProviderSubscription(
            subscription_id="sub_1",
            status="active",
            user_id=USER_ID,
            plan_price_id=PLAN_PRICE_ID,
            provider_price_id="price_1",
            period_start=datetime.fromtimestamp(PERIOD_START, UTC),
            period_end=datetime.fromtimestamp(PERIOD_END, UTC),
            canceled_at=None,
            payment_method_type="visa",
        )
    ]
    (request,) = recorded_stripe.requests
    assert dict(request.url.params) == {
        "customer": "cus_1",
        "status": "all",
        "limit": "100",
        "expand[0]": "data.default_payment_method",
    }


@pytest.mark.parametrize(
    ("changed_values", "is_canceled"),
    [
        ({"cancel_at_period_end": True}, True),
        ({"cancel_at": PERIOD_END}, True),
        ({"status": "canceled"}, True),
        # The user took the cancellation back.
        ({}, False),
    ],
)
async def test_cancellation_counts_only_while_it_is_valid(
    changed_values: dict[str, Any], *, is_canceled: bool
) -> None:
    subscription = await _read_one_subscription(
        {"canceled_at": PERIOD_START + 5} | changed_values
    )

    assert subscription.canceled_at == (
        datetime.fromtimestamp(PERIOD_START + 5, UTC) if is_canceled else None
    )


@pytest.mark.parametrize("item_count", [0, 2])
async def test_subscription_without_exactly_one_price_has_no_price(
    item_count: int,
) -> None:
    items = {"object": "list", "data": [SUBSCRIPTION_ITEM] * item_count}

    subscription = await _read_one_subscription({"items": items})

    assert subscription.provider_price_id is None
    assert (subscription.period_start, subscription.period_end) == (None, None)


@pytest.mark.parametrize(
    "metadata", [{}, {"user_id": "no id", "plan_price_id": ""}, {"user_id": "1"}]
)
async def test_subscription_without_our_ids_has_none(metadata: dict[str, str]) -> None:
    subscription = await _read_one_subscription({"metadata": metadata})

    assert (subscription.user_id, subscription.plan_price_id) == (None, None)


@pytest.mark.parametrize(
    ("payment_method", "expected_type"),
    [
        (VISA, "visa"),
        (VISA | {"card": {"brand": "mastercard"}}, "mastercard"),
        ({"id": "pm_2", "object": "payment_method", "type": "paypal"}, "paypal"),
        (
            {"id": "pm_3", "object": "payment_method", "type": "sepa_debit"},
            "sepa_debit",
        ),
    ],
)
async def test_only_the_type_of_a_payment_method_is_read(
    payment_method: dict[str, Any], expected_type: str
) -> None:
    subscription = await _read_one_subscription(
        {"default_payment_method": payment_method}
    )

    assert subscription.payment_method_type == expected_type
    assert EMAIL_ADDRESS not in repr(subscription)
    assert "4242" not in repr(subscription)


@pytest.mark.parametrize(
    ("customer", "expected_type"),
    [
        ({"invoice_settings": {"default_payment_method": VISA}}, "visa"),
        ({"invoice_settings": {"default_payment_method": None}}, None),
        ({"deleted": True}, None),
    ],
)
async def test_payment_method_of_the_customer_is_the_second_choice(
    customer: dict[str, Any], expected_type: str | None
) -> None:
    subscription = await _read_one_subscription(
        {"default_payment_method": None},
        httpx.Response(200, json={"id": "cus_1", "object": "customer"} | customer),
    )

    assert subscription.payment_method_type == expected_type


@pytest.mark.parametrize("status", ["canceled", "incomplete_expired"])
async def test_ended_subscription_makes_no_second_call(status: str) -> None:
    subscription = await _read_one_subscription(
        {"default_payment_method": None, "status": status}
    )

    assert subscription.payment_method_type is None


async def test_payment_method_that_is_only_an_id_is_a_broken_answer() -> None:
    with pytest.raises(PaymentProviderUnavailableError):
        await _read_one_subscription({"default_payment_method": "pm_1"})


async def test_invoice_is_read_without_any_personal_value() -> None:
    recorded_stripe = RecordedStripe(_build_list(INVOICE))

    invoices = await recorded_stripe.adapter.list_invoices("cus_1")

    assert invoices == [
        ProviderInvoice(
            invoice_id="in_1",
            subscription_id="sub_1",
            status="paid",
            number="ABC-0001",
            total_cents=999,
            currency="EUR",
            page_url=INVOICE["hosted_invoice_url"],
            pdf_url=INVOICE["invoice_pdf"],
            issued_at=datetime.fromtimestamp(PERIOD_START, UTC),
            paid_at=datetime.fromtimestamp(PERIOD_START + 60, UTC),
        )
    ]
    assert EMAIL_ADDRESS not in repr(invoices)
    (request,) = recorded_stripe.requests
    assert dict(request.url.params) == {"customer": "cus_1", "limit": "100"}


async def test_draft_has_no_number_no_link_and_no_date() -> None:
    times = INVOICE["status_transitions"] | {"finalized_at": None, "paid_at": None}

    invoice = await _read_one_invoice(
        {
            "status": "draft",
            "number": None,
            "hosted_invoice_url": None,
            "invoice_pdf": None,
            "status_transitions": times,
        }
    )

    assert (invoice.number, invoice.page_url, invoice.pdf_url) == (None, None, None)
    assert (invoice.issued_at, invoice.paid_at) == (None, None)


async def test_open_invoice_keeps_no_old_payment_time() -> None:
    # Stripe can leave the time there after a bank has taken the money back.
    invoice = await _read_one_invoice({"status": "open"})

    assert invoice.paid_at is None


@pytest.mark.parametrize(
    ("parent", "expected_id"),
    [
        (None, None),
        ({"type": "quote_details", "subscription_details": None}, None),
        ({"subscription_details": {"subscription": {"id": "sub_2"}}}, "sub_2"),
    ],
)
async def test_invoice_names_its_subscription_when_it_has_one(
    parent: dict[str, Any] | None, expected_id: str | None
) -> None:
    invoice = await _read_one_invoice({"parent": parent})

    assert invoice.subscription_id == expected_id


@pytest.mark.parametrize(
    "link",
    [
        "http://invoice.stripe.com/i/1",
        "https://invoice.stripe.com.example/i/1",
        "https://checkout.stripe.com/c/pay/1",
        "https://invoice.stripe.com/i/\u00e4",
        "javascript:alert(1)",
    ],
)
async def test_wrong_invoice_link_is_left_out(link: str) -> None:
    invoice = await _read_one_invoice({"hosted_invoice_url": link, "invoice_pdf": link})

    assert (invoice.page_url, invoice.pdf_url) == (None, None)
    assert invoice.number == "ABC-0001"


@pytest.mark.parametrize(
    "changed_values",
    [{"id": None}, {"id": ""}, {"currency": None}, {"product": {"id": "plan_1"}}],
)
async def test_a_price_with_an_unknown_form_is_refused(
    changed_values: dict[str, Any],
) -> None:
    recorded_stripe = RecordedStripe(_build_list(PRICE | changed_values))

    with pytest.raises(PaymentProviderUnavailableError):
        await recorded_stripe.adapter.find_price(PLAN_PRICE_ID)
