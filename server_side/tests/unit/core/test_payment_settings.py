"""Unit tests: the setting for the payments (ARCHITECTURE §11.1, SECURITY §14)."""

import logging
import traceback

import allure
import pytest

from app.core.config import InvalidSettingsError, load_settings
from app.integrations.payment.stripe_payment import (
    StripePaymentAdapter,
    create_payment_adapter,
    warn_when_payments_are_off,
)
from app.integrations.payment.stripe_webhook import (
    StripeEventReader,
    create_payment_event_reader,
)
from app.worker import worker_error_reports

pytestmark = [allure.feature("server"), allure.story("ARCHITECTURE §11.1")]

KEY_NAME = "STRIPE_SECRET_KEY"
WEBHOOK_SECRET_NAME = "STRIPE_WEBHOOK_SECRET"  # noqa: S105  (the name of a setting)
# Built from two parts, so no scanner takes them for real keys.
KEY_END = "inventedKey0123"
TEST_KEYS = ["sk_test_" + KEY_END, "rk_test_" + KEY_END]
WEBHOOK_SECRET = "whsec_" + KEY_END
WARNING_TEXT = "Payments are off, because STRIPE_SECRET_KEY is not set"
HALF_SETUP_TEXT = "Nobody can start a payment, because STRIPE_WEBHOOK_SECRET is not set"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_without_a_key_payments_are_off(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    monkeypatch.delenv(KEY_NAME, raising=False)
    if value is not None:
        monkeypatch.setenv(KEY_NAME, value)

    settings = load_settings(environment_file=None)

    assert settings.stripe_secret_key is None
    assert create_payment_adapter(settings) is None


@pytest.mark.parametrize("key", TEST_KEYS)
def test_a_test_key_turns_payments_on(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.setenv(KEY_NAME, key)

    settings = load_settings(environment_file=None)

    assert isinstance(create_payment_adapter(settings), StripePaymentAdapter)
    assert key not in repr(settings)


@pytest.mark.parametrize("app_env", ["development", "test", "production"])
@pytest.mark.parametrize(
    "key",
    [
        "sk_live_" + KEY_END,
        "rk_live_" + KEY_END,
        "pk_test_" + KEY_END,
        "whsec_" + KEY_END,
        "sk_test_",
        " sk_test_" + KEY_END,
        "sk_test_" + KEY_END + "\n",
        "sk_live_sk_test_" + KEY_END,
    ],
)
def test_every_other_key_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, app_env: str, key: str
) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv(KEY_NAME, key)

    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    # The whole text that a log could show: the message, every cause and the
    # traceback.
    shown_text = "".join(traceback.format_exception(error_information.value))
    assert f"{KEY_NAME} (Value error, must be a secret key of the test mode" in (
        shown_text
    )
    assert KEY_END not in shown_text
    assert key.strip() not in shown_text


@pytest.mark.parametrize("value", [None, "", "   "])
def test_without_a_webhook_secret_no_event_is_read(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    monkeypatch.setenv(KEY_NAME, TEST_KEYS[0])
    monkeypatch.delenv(WEBHOOK_SECRET_NAME, raising=False)
    if value is not None:
        monkeypatch.setenv(WEBHOOK_SECRET_NAME, value)

    settings = load_settings(environment_file=None)

    assert settings.stripe_webhook_secret is None
    assert create_payment_event_reader(settings) is None


def test_events_are_read_only_with_a_secret_and_a_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(KEY_NAME, raising=False)
    monkeypatch.setenv(WEBHOOK_SECRET_NAME, WEBHOOK_SECRET)
    settings_without_key = load_settings(environment_file=None)
    monkeypatch.setenv(KEY_NAME, TEST_KEYS[0])
    settings = load_settings(environment_file=None)

    assert create_payment_event_reader(settings_without_key) is None
    assert isinstance(create_payment_event_reader(settings), StripeEventReader)
    assert WEBHOOK_SECRET not in repr(settings)


@pytest.mark.parametrize(
    "secret",
    [
        "sk_test_" + KEY_END,
        "whsec_",
        "whsec_short",
        " whsec_" + KEY_END,
        "whsec_" + KEY_END + "\n",
        "whsec_" + KEY_END + "\u00e4",
    ],
)
def test_every_other_webhook_secret_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, secret: str
) -> None:
    monkeypatch.setenv(WEBHOOK_SECRET_NAME, secret)

    with pytest.raises(InvalidSettingsError) as error_information:
        load_settings(environment_file=None)

    shown_text = "".join(traceback.format_exception(error_information.value))
    assert f"{WEBHOOK_SECRET_NAME} (Value error, must be a webhook secret" in (
        shown_text
    )
    assert KEY_END not in shown_text
    assert "whsec_short" not in shown_text


@pytest.mark.parametrize(
    ("app_env", "has_key", "has_secret", "expected_lines"),
    [
        ("production", False, False, [WARNING_TEXT]),
        ("production", False, True, [WARNING_TEXT]),
        ("production", True, False, [HALF_SETUP_TEXT]),
        ("production", True, True, []),
        ("development", False, False, []),
        ("development", True, False, []),
        ("test", False, False, []),
    ],
)
def test_only_production_gets_one_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    app_env: str,
    expected_lines: list[str],
    *,
    has_key: bool,
    has_secret: bool,
) -> None:
    monkeypatch.delenv(KEY_NAME, raising=False)
    monkeypatch.delenv(WEBHOOK_SECRET_NAME, raising=False)
    if has_key:
        monkeypatch.setenv(KEY_NAME, TEST_KEYS[0])
    if has_secret:
        monkeypatch.setenv(WEBHOOK_SECRET_NAME, WEBHOOK_SECRET)
    settings = load_settings(environment_file=None).model_copy(
        update={"app_env": app_env}
    )

    with caplog.at_level(logging.WARNING, logger="app"):
        warn_when_payments_are_off(settings)

    assert [record.getMessage() for record in caplog.records] == expected_lines


def test_worker_warns_once_when_production_has_no_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = load_settings(environment_file=None).model_copy(
        update={"app_env": "production"}
    )
    monkeypatch.setattr(worker_error_reports, "get_settings", lambda: settings)

    with caplog.at_level(logging.WARNING, logger="app"):
        worker_error_reports._warn_once_in_main_process()

    messages = [record.getMessage() for record in caplog.records]
    assert messages.count(WARNING_TEXT) == 1
