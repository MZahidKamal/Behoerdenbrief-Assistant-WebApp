"""Unit tests: the command `send_test_email`. No test reaches Mailjet."""

import builtins

import allure
import pytest

from app.command_line import TEST_EMAIL_SUBJECT, TEST_EMAIL_TEXT, main
from app.core.config import InvalidSettingsError, load_settings
from app.integrations.email import mailjet
from app.integrations.email.base import EmailOutcome, EmailResult
from app.integrations.email.fake import FakeEmailSender

pytestmark = [allure.feature("server"), allure.story("ARCHITECTURE §12.2")]

RECIPIENT = "invented-reader@example.com"


@pytest.fixture
def fake_sender(monkeypatch: pytest.MonkeyPatch) -> FakeEmailSender:
    """Put a fake sender and a typed address into the command."""
    sender = FakeEmailSender()
    settings = load_settings(environment_file=None)
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    monkeypatch.setattr(builtins, "input", lambda _question: f" {RECIPIENT} ")
    return sender


@pytest.mark.parametrize(
    ("arguments", "is_sandbox", "expected_text"),
    [
        ([], True, "Sandbox: nothing is sent."),
        (["--really-send"], False, "This sends one real email."),
    ],
)
def test_command_sends_the_fixed_text_and_the_sandbox_is_the_default(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_sender: FakeEmailSender,
    arguments: list[str],
    *,
    is_sandbox: bool,
    expected_text: str,
) -> None:
    modes: list[bool] = []

    def create(
        _settings: object, _clock: object, *, is_sandbox: bool = False
    ) -> FakeEmailSender:
        modes.append(is_sandbox)
        return fake_sender

    monkeypatch.setattr(mailjet, "create_email_sender", create)

    exit_code = main(["send_test_email", *arguments])

    assert exit_code == 0
    assert modes == [is_sandbox]
    (message,) = fake_sender.sent_messages
    assert message.recipient_address == RECIPIENT
    assert (message.subject, message.text) == (TEST_EMAIL_SUBJECT, TEST_EMAIL_TEXT)
    output = capsys.readouterr()
    assert expected_text in output.out
    assert RECIPIENT not in output.out + output.err


def test_command_shows_only_the_code_when_the_email_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fake_sender: FakeEmailSender,
) -> None:
    fake_sender.results_by_recipient_address[RECIPIENT] = EmailResult(
        outcome=EmailOutcome.ACCOUNT_REFUSED, error_code="mj-0015"
    )
    monkeypatch.setattr(
        mailjet, "create_email_sender", lambda *_, **_options: fake_sender
    )

    exit_code = main(["send_test_email"])

    output = capsys.readouterr()
    assert exit_code == 1
    assert output.err == "Not accepted: account_refused. Error code: mj-0015.\n"
    assert RECIPIENT not in output.out


@pytest.mark.usefixtures("fake_sender")
def test_command_stops_when_email_is_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = load_settings(environment_file=None).model_copy(
        update={
            "mailjet_api_key": None,
            "mailjet_api_secret": None,
            "email_sender_address": None,
        }
    )
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)

    exit_code = main(["send_test_email"])

    assert exit_code == 1
    assert "Email is off" in capsys.readouterr().err


def test_command_stops_when_a_setting_is_wrong(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail() -> None:
        raise InvalidSettingsError("MAILJET_API_KEY is wrong")

    monkeypatch.setattr("app.core.config.get_settings", fail)

    exit_code = main(["send_test_email"])

    assert exit_code == 1
    assert "Cannot read the settings: MAILJET_API_KEY" in capsys.readouterr().err


def test_command_takes_no_address_as_an_argument(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["send_test_email", RECIPIENT])

    assert caught.value.code == 2
    assert "usage" in capsys.readouterr().err
