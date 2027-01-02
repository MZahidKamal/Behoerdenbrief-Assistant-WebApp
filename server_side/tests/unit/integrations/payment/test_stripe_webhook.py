"""Unit tests: only a fresh event that Stripe signed for us is read (T-307)."""

import json
import traceback
from typing import Any

import allure
import pytest
from pydantic import SecretStr

from app.integrations.payment.base import (
    PaymentEvent,
    PaymentEventReader,
    PaymentEventRefusedError,
)
from app.integrations.payment.stripe_webhook import (
    PROCESSED_EVENT_TYPES,
    StripeEventReader,
)
from tests.support.stripe_events import (
    CUSTOMER_ID,
    PRIVATE_TEXTS,
    WEBHOOK_SECRET,
    build_event_body,
    sign_event,
)

pytestmark = [allure.feature("billing"), allure.story("SECURITY §14")]

OTHER_SECRET = "whsec_" + "anotherInventedSecret0123"


@pytest.fixture
def reader() -> StripeEventReader:
    """Give a reader with the secret of the tests."""
    return StripeEventReader(SecretStr(WEBHOOK_SECRET))


def _is_refused(reader: StripeEventReader, body: bytes, header: str | None) -> bool:
    try:
        reader.read_event(body, header)
    except PaymentEventRefusedError:
        return True
    return False


def test_reader_fits_the_protocol(reader: StripeEventReader) -> None:
    assert isinstance(reader, PaymentEventReader)


@pytest.mark.parametrize("event_type", sorted(PROCESSED_EVENT_TYPES))
def test_signed_event_gives_only_its_ids(
    reader: StripeEventReader, event_type: str
) -> None:
    body = build_event_body("evt_1AbC", event_type)

    event = reader.read_event(body, sign_event(body))

    assert event == PaymentEvent(
        event_id="evt_1AbC", event_type=event_type, customer_id=CUSTOMER_ID
    )
    assert not any(text in repr(event) for text in PRIVATE_TEXTS)


@pytest.mark.parametrize(
    "event_type",
    [
        "checkout.session.completed",
        "customer.updated",
        "customer.subscription.trial_will_end",
        "invoice.created",
        "invoice.upcoming",
        "a.new.kind",
    ],
)
def test_event_that_we_do_not_need_has_no_customer(
    reader: StripeEventReader, event_type: str
) -> None:
    body = build_event_body(event_type=event_type)

    event = reader.read_event(body, sign_event(body))

    assert event.customer_id is None


def test_one_of_several_signatures_is_enough(reader: StripeEventReader) -> None:
    # While a secret is changed, Stripe signs with the old and the new one.
    body = build_event_body()
    header = sign_event(body, OTHER_SECRET)
    right_signature = sign_event(body).partition(",")[2]

    event = reader.read_event(body, f"{header},{right_signature}")

    assert event.event_id == "evt_invented1"


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "no signature",
        "t=,v1=",
        "t=abc,v1=abc",
        "v1=abc",
        "t=1800000000",
        "t=1800000000,v1=\u00e4",
        "t=\u0661,v1=abc",
    ],
)
def test_broken_signature_is_refused(
    reader: StripeEventReader, header: str | None
) -> None:
    assert _is_refused(reader, build_event_body(), header)


def test_signature_of_another_secret_is_refused(reader: StripeEventReader) -> None:
    body = build_event_body()

    assert _is_refused(reader, body, sign_event(body, OTHER_SECRET))


def test_signature_of_another_scheme_is_refused(reader: StripeEventReader) -> None:
    # `v0` is the scheme of test events. It is no proof.
    body = build_event_body()

    assert _is_refused(reader, body, sign_event(body).replace("v1=", "v0="))


def test_changed_body_is_refused(reader: StripeEventReader) -> None:
    body = build_event_body()
    header = sign_event(body)

    assert _is_refused(reader, body.replace(b"cus_", b"cus_X"), header)
    # The same content in another form is another body.
    assert _is_refused(reader, json.dumps(json.loads(body)).encode(), header)


@pytest.mark.parametrize(
    ("age_seconds", "is_refused"), [(0, False), (290, False), (305, True), (9999, True)]
)
def test_signature_is_good_for_five_minutes(
    reader: StripeEventReader, age_seconds: int, *, is_refused: bool
) -> None:
    body = build_event_body()

    header = sign_event(body, age_seconds=age_seconds)

    assert _is_refused(reader, body, header) is is_refused


@pytest.mark.parametrize("live_mode", [True, None, "false", 0])
def test_event_that_is_not_of_a_sandbox_is_refused(
    reader: StripeEventReader, live_mode: object
) -> None:
    body = build_event_body(livemode=live_mode)

    assert _is_refused(reader, body, sign_event(body))


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"no json",
        b"\xff\xfe",
        b"[]",
        b'"evt_1"',
        b"{}",
        build_event_body(object="customer"),
        build_event_body("evil id"),
        build_event_body("evt_1\n"),
        build_event_body(id=5),
        build_event_body(event_type="A Type"),
        build_event_body(type=None),
    ],
)
def test_signed_body_that_is_no_event_is_refused(
    reader: StripeEventReader, body: bytes
) -> None:
    assert _is_refused(reader, body, sign_event(body))


@pytest.mark.parametrize(
    "changes",
    [
        {"customer": None},
        {"customer": "no customer"},
        {"customer": {"id": CUSTOMER_ID}},
        {"data": None},
        {"data": {"object": "text"}},
    ],
)
def test_event_without_a_customer_number_gives_no_work(
    reader: StripeEventReader, changes: dict[str, Any]
) -> None:
    body = build_event_body(**changes)

    assert reader.read_event(body, sign_event(body)).customer_id is None


def test_error_shows_neither_the_content_nor_the_secret(
    reader: StripeEventReader,
) -> None:
    body = build_event_body()

    with pytest.raises(PaymentEventRefusedError) as error_information:
        reader.read_event(body, sign_event(body, OTHER_SECRET))

    error = error_information.value
    shown_text = "".join(traceback.format_exception(error))
    assert WEBHOOK_SECRET[-4:] not in shown_text
    assert not any(text in shown_text for text in PRIVATE_TEXTS)
    # A report would also read the hidden cause.
    assert error.__cause__ is None
    assert error.__context__ is None
