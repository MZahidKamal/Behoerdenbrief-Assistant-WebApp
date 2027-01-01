"""Unit tests: the three settings for email (ARCHITECTURE §11.1)."""

import logging
import traceback
from itertools import product

import allure
import pytest

from app.core.config import InvalidSettingsError, Settings, load_settings
from app.integrations.email.mailjet import (
    MailjetEmailSender,
    create_email_sender,
    warn_when_email_is_off,
)
from app.worker import worker_error_reports
from tests.support.authenticated_requests import NOW
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server"), allure.story("ARCHITECTURE §11.1")]

KEY_NAME = "MAILJET_API_KEY"
LOGIN_NAME = "MAILJET_API_SECRET"
ADDRESS_NAME = "EMAIL_SENDER_ADDRESS"
VALUES = {
    KEY_NAME: "invented-mailjet-key",
    LOGIN_NAME: "invented-mailjet-login",
    ADDRESS_NAME: "invented-sender@example.com",
}


@pytest.fixture(autouse=True)
def _remove_email_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in VALUES:
        monkeypatch.delenv(name, raising=False)


def _load_error(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> str | None:
    # The whole text that a log could show: the message, every cause and the
    # traceback. `None` when the settings are fine.
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    try:
        load_settings(environment_file=None)
    except InvalidSettingsError as error:
        return "".join(traceback.format_exception(error))
    return None


def _load_settings_with_email(monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name, value in VALUES.items():
        monkeypatch.setenv(name, value)
    return load_settings(environment_file=None)


def test_without_the_three_settings_email_is_off() -> None:
    settings = load_settings(environment_file=None)

    assert settings.mailjet_api_key is None
    assert create_email_sender(settings, ManualClock(NOW)) is None


def test_empty_values_count_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _load_error(monkeypatch, dict.fromkeys(VALUES, "")) is None


def test_a_complete_set_turns_email_on(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _load_settings_with_email(monkeypatch)

    sender = create_email_sender(settings, ManualClock(NOW))

    assert isinstance(sender, MailjetEmailSender)
    for value in VALUES.values():
        assert value not in repr(settings)


@pytest.mark.parametrize(
    "present",
    [
        present
        for present in product([True, False], repeat=3)
        if any(present) and not all(present)
    ],
)
def test_a_half_set_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, present: tuple[bool, bool, bool]
) -> None:
    values = {
        name: value
        for (name, value), is_present in zip(VALUES.items(), present, strict=True)
        if is_present
    }

    error_text = _load_error(monkeypatch, values)

    assert error_text is not None
    assert "must be set together or not at all" in error_text
    for name, value in VALUES.items():
        assert name in error_text
        assert value not in error_text


@pytest.mark.parametrize(
    ("name", "broken_value"),
    [
        (KEY_NAME, "invented key"),
        (KEY_NAME, "invented:key"),
        (KEY_NAME, "invented-kéy"),
        (LOGIN_NAME, "   "),
        (LOGIN_NAME, "invented\nlogin"),
        (ADDRESS_NAME, "invented-sender"),
        (ADDRESS_NAME, "Invented Sender <invented-sender@example.com>"),
        (ADDRESS_NAME, "first@example.com,second@example.com"),
    ],
)
def test_a_broken_value_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, name: str, broken_value: str
) -> None:
    values = VALUES | {name: broken_value}

    error_text = _load_error(monkeypatch, values)

    assert error_text is not None
    assert f"{name} (Value error, must" in error_text
    # A wrong value gives only its own error, not also the one of a half set.
    assert "must be set together" not in error_text
    for value in values.values():
        assert not value.strip() or value not in error_text


@pytest.mark.parametrize(
    ("app_env", "is_email_on", "line_count"),
    [
        ("production", False, 1),
        ("production", True, 0),
        ("development", False, 0),
        ("test", False, 0),
    ],
)
def test_only_production_without_email_gets_a_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    app_env: str,
    *,
    is_email_on: bool,
    line_count: int,
) -> None:
    settings = (
        _load_settings_with_email(monkeypatch)
        if is_email_on
        else load_settings(environment_file=None)
    ).model_copy(update={"app_env": app_env})

    with caplog.at_level(logging.WARNING, logger="app"):
        warn_when_email_is_off(settings)

    assert len(caplog.records) == line_count


def test_worker_warns_once_when_production_has_no_email(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = load_settings(environment_file=None).model_copy(
        update={"app_env": "production"}
    )
    monkeypatch.setattr(worker_error_reports, "get_settings", lambda: settings)

    with caplog.at_level(logging.WARNING, logger="app"):
        worker_error_reports._warn_once_in_main_process()

    messages = [record.getMessage() for record in caplog.records]
    assert messages.count("Email is off, because the Mailjet settings are not set") == 1
