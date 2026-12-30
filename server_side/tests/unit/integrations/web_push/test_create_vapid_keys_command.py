"""Unit tests: the command that creates the key pair for Web Push.

The output is read inside the process and never shown. Each check gives only yes
or no, so a failed test shows no key.
"""

import logging
from pathlib import Path

import allure
import pytest

from app.command_line import main
from app.integrations.web_push.vapid import is_vapid_key_pair

pytestmark = [allure.feature("notifications"), allure.story("MEMORY D-377")]


def _read_values(output: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def test_the_command_prints_a_new_pair_each_time(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_codes, all_values = [], []
    for _ in range(2):
        exit_codes.append(main(["create_vapid_keys"]))
        all_values.append(_read_values(capsys.readouterr().out))

    first, second = all_values
    names = [sorted(values) for values in all_values]
    is_pair = is_vapid_key_pair(first["VAPID_PUBLIC_KEY"], first["VAPID_PRIVATE_KEY"])
    has_same_public_key = (
        first["VAPID_PUBLIC_KEY"] == first["NEXT_PUBLIC_VAPID_PUBLIC_KEY"]
    )
    is_new_pair = first["VAPID_PRIVATE_KEY"] != second["VAPID_PRIVATE_KEY"]
    assert exit_codes == [0, 0]
    assert (
        names
        == [["NEXT_PUBLIC_VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY"]]
        * 2
    )
    assert (is_pair, has_same_public_key, is_new_pair) == (True, True, True)


def test_the_command_saves_and_logs_nothing(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)

    with caplog.at_level(logging.DEBUG):
        main(["create_vapid_keys"])

    has_error_output = capsys.readouterr().err != ""
    assert not has_error_output
    assert len(caplog.records) == 0
    assert list(tmp_path.iterdir()) == []
