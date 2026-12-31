"""Unit tests: `letters` and the steps of a reply import in one direction only.

`letters.service` calls `replies.service`. The steps of a reply use the pure
checks of `letters`. So these checks may never reach `replies`, and the steps may
never reach a service (ARCHITECTURE §5).
"""

import allure
import pytest

from tests.support.module_imports import find_reached_modules

pytestmark = [allure.feature("replies")]


@pytest.mark.parametrize(
    "step_name",
    ["reply_preview", "reply_chat_answer", "explanation_chat_answer", "german_letter"],
)
def test_reply_step_never_reaches_a_service(step_name: str) -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    reached_modules = find_reached_modules(f"app.features.replies.{step_name}")

    assert "app.features.letters.answer_checks" in reached_modules
    assert not [name for name in reached_modules if name.endswith("service")]


@pytest.mark.parametrize(
    "module_name",
    ["answer_checks", "explanation_block", "letter_text_comparison", "printed_dates"],
)
def test_shared_letter_module_never_reaches_the_replies(module_name: str) -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    reached_modules = find_reached_modules(f"app.features.letters.{module_name}")

    assert not [name for name in reached_modules if ".replies." in name]


def test_page_of_a_letter_shows_its_chat_without_an_import_circle() -> None:
    allure.dynamic.story("ARCHITECTURE §5")

    # The page of the letter needs both services. Neither may need the page.
    page_module = "app.features.letters.letter_response_service"
    chat_module = "app.features.replies.chat_state_service"

    assert {chat_module, "app.features.letters.service"} <= set(
        find_reached_modules(page_module)
    )
    assert "app.features.letters.service" not in find_reached_modules(chat_module)
    assert page_module not in find_reached_modules("app.features.letters.service")
