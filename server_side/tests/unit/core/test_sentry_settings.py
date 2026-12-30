"""Unit tests: the settings for the error reports (ARCHITECTURE §11.1)."""

import traceback

import allure
import pytest

from app.core.config import InvalidSettingsError, load_settings
from tests.support.error_reports import TEST_COMMIT, TEST_SENTRY_DSN, TEST_SENTRY_KEY

pytestmark = [allure.feature("server"), allure.story("SECURITY §15")]


@pytest.mark.parametrize("value", ["", " ", " \t "], ids=["empty", "space", "tab"])
def test_reports_are_off_when_dsn_is_blank(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SENTRY_DSN", value)

    assert load_settings(environment_file=None).sentry_dsn is None


def test_dsn_is_kept_as_secret_when_it_is_right(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENTRY_DSN", TEST_SENTRY_DSN)

    settings = load_settings(environment_file=None)

    assert settings.sentry_dsn is not None
    assert settings.sentry_dsn.get_secret_value() == TEST_SENTRY_DSN
    assert TEST_SENTRY_KEY not in repr(settings)
    assert TEST_SENTRY_KEY not in str(settings)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(TEST_SENTRY_DSN.replace("https", "http"), id="no-https"),
        pytest.param(TEST_SENTRY_DSN.replace(".de.", ".us."), id="other-region"),
        pytest.param(TEST_SENTRY_DSN.replace(".de.", "."), id="no-region"),
        pytest.param(
            TEST_SENTRY_DSN.replace(".io/", ".io.example.test/"), id="other-host"
        ),
        pytest.param(TEST_SENTRY_DSN.removesuffix("/2"), id="no-project"),
        pytest.param(f"{TEST_SENTRY_DSN}?a=1", id="with-query"),
        pytest.param(f" {TEST_SENTRY_DSN}", id="space-before"),
        pytest.param(f"{TEST_SENTRY_DSN}\n", id="line-end"),
        pytest.param(TEST_SENTRY_KEY, id="only-key"),
    ],
)
def test_start_stops_without_showing_value_when_dsn_is_wrong(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    # Arrange
    monkeypatch.setenv("SENTRY_DSN", value)

    # Act
    with pytest.raises(InvalidSettingsError) as error_info:
        load_settings(environment_file=None)

    # Assert: the whole text that a log could show, with every cause.
    error_text = "".join(traceback.format_exception(error_info.value))
    assert "SENTRY_DSN" in error_text
    assert TEST_SENTRY_KEY not in error_text


@pytest.mark.parametrize(
    ("value", "expected_commit"),
    [
        pytest.param(TEST_COMMIT, TEST_COMMIT, id="complete"),
        pytest.param("a1b2c3d", "a1b2c3d", id="short"),
        pytest.param("", None, id="empty"),
        pytest.param("main", None, id="branch-name"),
        pytest.param(f"{TEST_COMMIT}0", None, id="too-long"),
    ],
)
def test_commit_is_used_only_when_it_is_commit_id(
    monkeypatch: pytest.MonkeyPatch, value: str, expected_commit: str | None
) -> None:
    monkeypatch.setenv("RENDER_GIT_COMMIT", value)

    settings = load_settings(environment_file=None)

    assert settings.render_git_commit == expected_commit
