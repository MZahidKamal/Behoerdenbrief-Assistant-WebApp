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
from app.worker import worker_error_reports

pytestmark = [allure.feature("server"), allure.story("ARCHITECTURE §11.1")]

KEY_NAME = "STRIPE_SECRET_KEY"
# Built from two parts, so no scanner takes them for real keys.
KEY_END = "inventedKey0123"
TEST_KEYS = ["sk_test_" + KEY_END, "rk_test_" + KEY_END]
WARNING_TEXT = "Payments are off, because STRIPE_SECRET_KEY is not set"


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


@pytest.mark.parametrize(
    ("app_env", "has_key", "line_count"),
    [
        ("production", False, 1),
        ("production", True, 0),
        ("development", False, 0),
        ("test", False, 0),
    ],
)
def test_only_production_without_a_key_gets_a_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    app_env: str,
    *,
    has_key: bool,
    line_count: int,
) -> None:
    if has_key:
        monkeypatch.setenv(KEY_NAME, TEST_KEYS[0])
    settings = load_settings(environment_file=None).model_copy(
        update={"app_env": app_env}
    )

    with caplog.at_level(logging.WARNING, logger="app"):
        warn_when_payments_are_off(settings)

    assert [record.getMessage() for record in caplog.records] == (
        [WARNING_TEXT] * line_count
    )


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
