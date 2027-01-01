"""Tests: the check of the real sandbox of Stripe, here with the fake.

The database is the TestDB. Nothing reaches Stripe or the local database.
"""

import asyncio

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import InvalidSettingsError, load_settings
from app.integrations.payment.base import (
    PaymentAccountRefusedError,
    PaymentProviderUnavailableError,
)
from app.integrations.payment.fake import FakePaymentAdapter
from scripts import check_stripe_sandbox
from tests.factories.billing import build_plan, build_plan_price
from tests.factories.users import build_user
from tests.support.database_rows import add_and_flush
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("billing"), allure.story("ARCHITECTURE §12.2")]

# Built from two parts, so no scanner takes it for a real key.
TEST_KEY = "sk_test_" + "inventedKey0123"
LIVE_KEY = "sk_live_" + "inventedKey0123"
EMAIL_ADDRESS = "invented-payer@example.test"
GOOD_OUTPUT = """\
Prices, first run: 1 created or found, 0 refused, 0 waiting.
Second run creates nothing: yes
Stripe knows the saved price: yes
The amount at Stripe is ours: yes
At Stripe for this plan: 1 product, 1 price.
Nothing was created twice: yes
Payment page opened: yes
A second click gives the same page: yes
Exactly one page is open: yes
Offered on the page, card: yes
Offered on the page, PayPal: no
Offered on the page, SEPA direct debit: no
Offered on the page, Link: no
Offered on the page, other kinds: 0
Payment page ended: yes
Portal opened: yes
Result: everything is good.
"""


@pytest.fixture
def stripe(
    monkeypatch: pytest.MonkeyPatch, worker_runtime_on_test_database: SecretStr
) -> FakePaymentAdapter:
    """Point the script to the empty TestDB and to a fake of Stripe."""
    fake = FakePaymentAdapter()
    _use_settings(monkeypatch, database_url=worker_runtime_on_test_database)
    monkeypatch.setattr(
        check_stripe_sandbox, "create_payment_adapter", lambda _settings: fake
    )
    # The setup of the log would stay for the other tests.
    monkeypatch.setattr(
        check_stripe_sandbox, "configure_logging", lambda *_args, **_kwargs: None
    )
    return fake


def _use_settings(monkeypatch: pytest.MonkeyPatch, **values: object) -> None:
    good_values = {"app_env": "development", "stripe_secret_key": SecretStr(TEST_KEY)}
    settings = load_settings().model_copy(update=good_values | values)
    monkeypatch.setattr(check_stripe_sandbox, "get_settings", lambda: settings)


def _save_rows(
    database_url: SecretStr, *, has_plan: bool = True, email: str = EMAIL_ADDRESS
) -> None:
    async def save(session: AsyncSession) -> None:
        await add_and_flush(session, build_user(account_status="active", email=email))
        if has_plan:
            plan = build_plan()
            await add_and_flush(session, plan)
            await add_and_flush(session, build_plan_price(plan.id))

    asyncio.run(use_own_session(database_url, save))


def test_check_runs_all_steps_and_prints_only_own_words(
    stripe: FakePaymentAdapter,
    worker_runtime_on_test_database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _save_rows(worker_runtime_on_test_database)

    exit_code = check_stripe_sandbox.main()

    # The whole output: an id, an address or a link would be one line too much.
    assert capsys.readouterr() == (GOOD_OUTPUT, "")
    assert exit_code == 0
    assert stripe.list_open_sessions() == []
    assert len(stripe.prices) == len(stripe.products) == 1
    assert list(stripe.customer_email_addresses.values()) == [EMAIL_ADDRESS]


def test_check_ends_the_page_also_after_a_problem(
    stripe: FakePaymentAdapter,
    worker_runtime_on_test_database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _save_rows(worker_runtime_on_test_database)

    async def fail_at_the_second_click(name: str) -> None:
        if name == "create_checkout_session":
            stripe.problems["list_running_subscriptions"] = [
                PaymentProviderUnavailableError("Invented.")
            ]

    stripe.during_call = fail_at_the_second_click

    exit_code = check_stripe_sandbox.main()

    assert exit_code == 1
    assert capsys.readouterr().err == (
        "Stopped: the app answers service_unavailable.\n"
    )
    assert len(stripe.new_sessions) == 1
    assert stripe.list_open_sessions() == []


def test_check_says_when_a_result_is_wrong(
    stripe: FakePaymentAdapter,
    worker_runtime_on_test_database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _save_rows(worker_runtime_on_test_database)

    listings: list[str] = []

    async def lose_the_open_page(name: str) -> None:
        # As if Stripe did not show the open page after the two clicks. The first
        # click lists the pages twice and the second one once.
        if name == "list_checkout_sessions":
            listings.append(name)
            if len(listings) > 3:
                stripe.sessions.clear()

    stripe.during_call = lose_the_open_page

    exit_code = check_stripe_sandbox.main()

    assert exit_code == 1
    output = capsys.readouterr().out
    assert "Exactly one page is open: NO" in output
    assert output.endswith("Result: NOT good.\n")


@pytest.mark.parametrize(
    ("has_plan", "email", "message"),
    [
        (False, EMAIL_ADDRESS, "No paid plan is ready in the local database."),
        (True, "person@example.com", "No invented active user without a paid plan."),
    ],
    ids=["no-plan", "no-invented-user"],
)
def test_check_stops_when_the_local_data_is_missing(
    has_plan: bool,
    email: str,
    message: str,
    stripe: FakePaymentAdapter,
    worker_runtime_on_test_database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _save_rows(worker_runtime_on_test_database, has_plan=has_plan, email=email)

    exit_code = check_stripe_sandbox.main()

    assert exit_code == 1
    assert capsys.readouterr().err == f"Stopped: {message}\n"
    assert stripe.customer_email_addresses == {}


def test_check_shows_only_the_short_code_of_a_problem(
    stripe: FakePaymentAdapter,
    worker_runtime_on_test_database: SecretStr,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _save_rows(worker_runtime_on_test_database)

    async def refuse_the_look_at_the_price(name: str) -> None:
        if name == "find_price" and stripe.prices:
            raise PaymentAccountRefusedError("Invented.", error_code="invented_code")

    stripe.during_call = refuse_the_look_at_the_price

    exit_code = check_stripe_sandbox.main()

    assert exit_code == 1
    assert capsys.readouterr().err == "Stopped: Invented. Code: invented_code.\n"


@pytest.mark.parametrize("copies", [(2, 1), (1, 2), (1, 0)])
def test_check_sees_when_something_exists_twice(
    copies: tuple[int, int],
    stripe: FakePaymentAdapter,
    worker_runtime_on_test_database: SecretStr,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _save_rows(worker_runtime_on_test_database)

    async def count_copies(*_ids: object) -> tuple[int, int]:
        return copies

    monkeypatch.setattr(stripe, "count_plan_copies", count_copies)

    exit_code = check_stripe_sandbox.main()

    assert exit_code == 1
    assert "Nothing was created twice: NO" in capsys.readouterr().out


def test_check_says_in_one_line_that_the_database_is_missing(
    stripe: FakePaymentAdapter,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Nothing listens on this port.
    closed_address = SecretStr("postgresql+asyncpg://invented@127.0.0.1:1/invented")
    _use_settings(monkeypatch, database_url=closed_address)

    exit_code = check_stripe_sandbox.main()

    assert exit_code == 1
    assert capsys.readouterr() == (
        "",
        "Stopped: The database cannot be reached. Run this check inside the "
        "container of the server.\n",
    )
    assert stripe.calls == []


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"app_env": "production"}, "This check runs only in development."),
        ({"app_env": "test"}, "This check runs only in development."),
        (
            {"stripe_secret_key": None},
            "Payments are off: STRIPE_SECRET_KEY is not set.",
        ),
        (
            {"stripe_secret_key": SecretStr(LIVE_KEY)},
            "STRIPE_SECRET_KEY is not a test key.",
        ),
    ],
    ids=["production", "test", "no-key", "live-key"],
)
def test_check_refuses_other_keys_and_environments(
    values: dict[str, object],
    message: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def never_run(*_arguments: object) -> bool:
        raise AssertionError("the check has started")

    _use_settings(monkeypatch, **values)
    monkeypatch.setattr(check_stripe_sandbox, "_run", never_run)

    exit_code = check_stripe_sandbox.main()

    assert exit_code == 1
    assert capsys.readouterr() == ("", f"Stopped: {message}\n")


def test_check_names_only_the_wrong_setting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse_settings() -> None:
        raise InvalidSettingsError("STRIPE_SECRET_KEY")

    monkeypatch.setattr(check_stripe_sandbox, "get_settings", refuse_settings)

    assert check_stripe_sandbox.main() == 1
    assert capsys.readouterr().err == "Cannot read the settings: STRIPE_SECRET_KEY\n"
