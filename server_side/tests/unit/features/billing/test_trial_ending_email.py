"""Unit tests: the text of the email before the end of the trial (T-314)."""

from datetime import UTC, datetime
from uuid import UUID

import allure
import pytest
from pydantic import HttpUrl

from app.core.config import load_settings
from app.core.date_and_time import SystemClock
from app.features.billing import tasks
from app.features.billing.trial_ending_email_repository import TrialClaim
from app.features.billing.trial_ending_email_service import (
    TRIAL_ENDING_NOTICE_PERIOD,
    build_trial_ending_email,
)
from app.integrations.email.base import check_email_message

pytestmark = [allure.feature("billing"), allure.story("B-09")]

MOMENT = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)
CLAIM = TrialClaim(
    subscription_id=UUID("00000000-0000-4000-8000-000000000001"),
    trial_ends_at=MOMENT,
    claimed_until=MOMENT,
    previous_next_attempt_at=None,
)
RECIPIENT = "invented-reader@example.com"


@pytest.mark.parametrize(
    "frontend_base_url", ["https://app.example.test", "https://app.example.test/"]
)
def test_email_has_both_languages_and_only_the_link_to_the_plan(
    frontend_base_url: str,
) -> None:
    message = build_trial_ending_email(CLAIM, RECIPIENT, HttpUrl(frontend_base_url))

    # Also a check of the length, the line breaks and the repeat key.
    check_email_message(message)
    bengali_text, english_text = message.text.split("\n---\n")
    for text in (bengali_text, english_text):
        lines_with_link = [line for line in text.splitlines() if "://" in line]
        assert lines_with_link == ["https://app.example.test/subscription"]
        assert "{" not in text
    assert "ফ্রি ট্রায়াল" in bengali_text
    assert "free trial" in english_text
    assert "ফ্রি ট্রায়াল" in message.subject
    assert "free trial" in message.subject


def test_text_names_the_days_of_the_notice_period() -> None:
    message = build_trial_ending_email(
        CLAIM, RECIPIENT, HttpUrl("https://app.example.test")
    )

    days = TRIAL_ENDING_NOTICE_PERIOD.days
    bengali_days = str(days).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))
    assert f"within the next {days} days" in message.text
    assert f"আগামী {bengali_days} দিনের মধ্যে" in message.text


def test_email_names_neither_the_user_nor_the_trial() -> None:
    message = build_trial_ending_email(
        CLAIM, RECIPIENT, HttpUrl("https://app.example.test")
    )

    for private_value in (RECIPIENT, str(CLAIM.subscription_id)):
        assert private_value not in message.subject + message.text


def test_task_uses_the_real_clock_and_no_sender_without_settings() -> None:
    settings = load_settings(environment_file=None).model_copy(
        update={"mailjet_api_key": None}
    )
    clock = tasks.build_clock()

    assert isinstance(clock, SystemClock)
    assert tasks.build_email_sender(settings, clock) is None
