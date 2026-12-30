"""Unit tests: the three settings for Web Push (ARCHITECTURE §11.1).

Every key is made new in the test. A test compares keys only with yes or no, so
a failed test shows no key.
"""

import traceback
from itertools import product

import allure
import pytest

from app.core.config import InvalidSettingsError, load_settings
from app.integrations.web_push.vapid import VapidKeys, create_vapid_key_texts
from app.integrations.web_push.vapid_web_push import (
    VapidWebPushSender,
    create_web_push_sender,
)
from app.main import create_app
from tests.support.authenticated_requests import NOW
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("server"), allure.story("MEMORY D-377")]

PUBLIC_NAME = "VAPID_PUBLIC_KEY"
PRIVATE_NAME = "VAPID_PRIVATE_KEY"
SUBJECT_NAME = "VAPID_SUBJECT"
SUBJECT = "mailto:push-contact@example.com"


@pytest.fixture(autouse=True)
def _remove_vapid_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (PUBLIC_NAME, PRIVATE_NAME, SUBJECT_NAME):
        monkeypatch.delenv(name, raising=False)


def _create_values() -> dict[str, str]:
    public_key, private_key = create_vapid_key_texts()
    return {
        PUBLIC_NAME: public_key,
        PRIVATE_NAME: private_key.get_secret_value(),
        SUBJECT_NAME: SUBJECT,
    }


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


def _shows_a_value(error_text: str, values: dict[str, str]) -> bool:
    return any(value and value in error_text for value in values.values())


def test_without_the_three_settings_push_is_off() -> None:
    settings = load_settings(environment_file=None)

    assert settings.vapid_public_key is None
    assert VapidKeys.from_settings(settings) is None
    assert create_web_push_sender(settings, ManualClock(NOW)) is None


def test_empty_values_count_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    error_text = _load_error(
        monkeypatch, {PUBLIC_NAME: "", PRIVATE_NAME: "", SUBJECT_NAME: ""}
    )

    assert error_text is None


def test_a_complete_set_turns_push_on(monkeypatch: pytest.MonkeyPatch) -> None:
    values = _create_values()
    for name, value in values.items():
        monkeypatch.setenv(name, value)

    settings = load_settings(environment_file=None)

    vapid_keys = VapidKeys.from_settings(settings)
    assert vapid_keys is not None
    assert vapid_keys.public_key == values[PUBLIC_NAME]
    assert vapid_keys.subject == SUBJECT
    sender = create_web_push_sender(settings, ManualClock(NOW))
    assert isinstance(sender, VapidWebPushSender)
    is_hidden = values[PRIVATE_NAME] not in repr(settings)
    assert is_hidden
    assert SUBJECT not in repr(settings)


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
        for (name, value), is_present in zip(
            _create_values().items(), present, strict=True
        )
        if is_present
    }

    error_text = _load_error(monkeypatch, values)

    assert error_text is not None
    assert "must be set together or not at all" in error_text
    shows_a_value = _shows_a_value(error_text, values)
    assert not shows_a_value


@pytest.mark.parametrize(
    ("name", "broken_value", "expected_text"),
    [
        (PUBLIC_NAME, "invented-broken-key", "VAPID_PUBLIC_KEY (Value error, must be"),
        (PRIVATE_NAME, "invented-broken-key", "VAPID_PRIVATE_KEY (Value error, must"),
        (PRIVATE_NAME, "A" * 43, "VAPID_PRIVATE_KEY (Value error, must be a private"),
        (SUBJECT_NAME, "broken@example.com", "VAPID_SUBJECT (Value error, must look"),
    ],
)
def test_a_broken_value_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, name: str, broken_value: str, expected_text: str
) -> None:
    values = _create_values() | {name: broken_value}

    error_text = _load_error(monkeypatch, values)

    assert error_text is not None
    has_expected_text = expected_text in error_text
    assert has_expected_text
    shows_a_value = _shows_a_value(error_text, values)
    assert not shows_a_value


def test_a_pair_that_does_not_fit_stops_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values = _create_values() | {PRIVATE_NAME: _create_values()[PRIVATE_NAME]}

    error_text = _load_error(monkeypatch, values)

    assert error_text is not None
    assert "must be the private key of VAPID_PUBLIC_KEY" in error_text
    shows_a_value = _shows_a_value(error_text, values)
    assert not shows_a_value


def test_the_server_starts_without_and_with_the_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings_without = load_settings(environment_file=None)
    monkeypatch.setattr("app.main.get_settings", lambda: settings_without)
    application_without = create_app()
    for name, value in _create_values().items():
        monkeypatch.setenv(name, value)
    settings_with = load_settings(environment_file=None)
    monkeypatch.setattr("app.main.get_settings", lambda: settings_with)
    application_with = create_app()

    assert application_without.state.is_web_push_available is False
    assert application_with.state.is_web_push_available is True
