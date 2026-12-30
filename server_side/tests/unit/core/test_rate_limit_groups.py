"""Unit tests for the rate limit groups in `app/core/rate_limit_groups.py`."""

import allure

from app.core.config import Settings, load_settings
from app.core.rate_limit import RateLimit
from app.core.rate_limit_groups import RateLimitGroups, build_rate_limit_groups

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3, MEMORY D-181).
RATE_LIMIT_GROUPS_STORY = "SECURITY §11"


def _build_settings() -> Settings:
    # The required settings come from `tests/conftest.py`. A different number
    # for each limit, so a mix-up between two settings shows.
    return load_settings(environment_file=None).model_copy(
        update={
            "rate_limit_per_minute_ip": 11,
            "rate_limit_per_minute_user": 12,
            "rate_limit_authentication_per_15_minutes_ip": 13,
            "rate_limit_verification_code_per_15_minutes_email": 17,
            "rate_limit_verification_code_resend_per_15_minutes_email": 19,
            "rate_limit_password_reset_per_15_minutes_email": 18,
            "rate_limit_uploads_per_hour_user": 14,
            "rate_limit_chat_per_minute_user": 15,
            "rate_limit_exports_per_day_user": 16,
        }
    )


def _build_groups() -> RateLimitGroups:
    return build_rate_limit_groups(_build_settings())


def test_build_rate_limit_groups_uses_setting_values_when_groups_are_built() -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange and act
    groups = _build_groups()

    # Assert: each group reads its own setting.
    assert groups.general_ip.limit == 11
    assert groups.general_user.limit == 12
    assert groups.authentication.limit == 13
    assert groups.verification_code_email.limit == 17
    assert groups.verification_code_resend_email.limit == 19
    assert groups.password_reset_email.limit == 18
    assert groups.upload.limit == 14
    assert groups.chat.limit == 15
    assert groups.export.limit == 16


def test_build_rate_limit_groups_uses_windows_of_security_when_groups_are_built() -> (
    None
):
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange and act
    groups = _build_groups()

    # Assert: one minute, 15 minutes, one hour and one day, in seconds.
    assert groups.general_ip.window_seconds == 60
    assert groups.general_user.window_seconds == 60
    assert groups.authentication.window_seconds == 900
    assert groups.verification_code_email.window_seconds == 900
    assert groups.verification_code_resend_email.window_seconds == 900
    assert groups.password_reset_email.window_seconds == 900
    assert groups.upload.window_seconds == 3600
    assert groups.chat.window_seconds == 60
    assert groups.export.window_seconds == 86400


def test_build_rate_limit_groups_sets_fail_rules_when_groups_are_built() -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange and act
    groups = _build_groups()

    # Assert: the general limits fail open. The groups that guard against
    # guessing or start background work fail closed (MEMORY D-181).
    assert groups.general_ip.allow_requests_when_store_unavailable is True
    assert groups.general_user.allow_requests_when_store_unavailable is True
    assert groups.authentication.allow_requests_when_store_unavailable is False
    assert groups.verification_code_email.allow_requests_when_store_unavailable is False
    assert (
        groups.verification_code_resend_email.allow_requests_when_store_unavailable
        is False
    )
    assert groups.password_reset_email.allow_requests_when_store_unavailable is False
    assert groups.upload.allow_requests_when_store_unavailable is False
    assert groups.chat.allow_requests_when_store_unavailable is False
    assert groups.export.allow_requests_when_store_unavailable is False


def test_mcp_groups_have_a_minute_and_a_day_and_fail_closed() -> None:
    allure.dynamic.story("SECURITY §10a.2")
    settings = _build_settings().model_copy(
        update={
            "rate_limit_mcp_per_minute_token": 21,
            "rate_limit_mcp_per_day_token": 22,
        }
    )

    groups = build_rate_limit_groups(settings)

    assert groups.mcp_per_minute == RateLimit(
        name="mcp_per_minute",
        limit=21,
        window_seconds=60,
        allow_requests_when_store_unavailable=False,
    )
    assert groups.mcp_per_day == RateLimit(
        name="mcp_per_day",
        limit=22,
        window_seconds=86400,
        allow_requests_when_store_unavailable=False,
    )


def test_failed_mcp_checks_have_the_value_of_authentication_and_an_own_name() -> None:
    allure.dynamic.story("SECURITY §10a.2")

    groups = _build_groups()

    assert groups.mcp_failed_check == RateLimit(
        name="mcp_failed_check",
        limit=13,
        window_seconds=900,
        allow_requests_when_store_unavailable=False,
    )


def test_build_rate_limit_groups_gives_each_group_its_own_name_when_built() -> None:
    allure.dynamic.story(RATE_LIMIT_GROUPS_STORY)

    # Arrange and act
    groups = _build_groups()

    # Assert: the name is part of the Redis key, so two groups with one name
    # would share a counter.
    names = [
        groups.general_ip.name,
        groups.general_user.name,
        groups.authentication.name,
        groups.verification_code_email.name,
        groups.verification_code_resend_email.name,
        groups.password_reset_email.name,
        groups.upload.name,
        groups.chat.name,
        groups.export.name,
        groups.mcp_failed_check.name,
        groups.mcp_per_minute.name,
        groups.mcp_per_day.name,
    ]
    assert len(set(names)) == 12
    assert groups.verification_code_email.name == "verification_code_email"
    assert (
        groups.verification_code_resend_email.name == "verification_code_resend_email"
    )
    assert groups.password_reset_email.name == "password_reset_email"
