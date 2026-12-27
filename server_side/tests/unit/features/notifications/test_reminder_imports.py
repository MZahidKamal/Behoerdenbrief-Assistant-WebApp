"""Unit tests: the modules of the reminders import in one direction (MEMORY D-228).

`letters` uses `notifications` and `users`, never the other way round. The tests
read the import lines of the files.
"""

import allure

from tests.support.module_imports import find_reached_modules

pytestmark = [allure.feature("notifications")]

IMPORT_STORY = "ARCHITECTURE §5"


def test_reminder_service_reaches_only_modules_of_notifications() -> None:
    allure.dynamic.story(IMPORT_STORY)

    reached_modules = find_reached_modules("app.features.notifications.service")

    assert reached_modules == {
        "app.features.notifications.service",
        "app.features.notifications.repository",
        "app.features.notifications.models",
        "app.features.notifications.constants",
    }


def test_only_the_settings_module_reaches_users_and_letters() -> None:
    allure.dynamic.story(IMPORT_STORY)
    settings_module = "app.features.users.notification_settings_service"

    modules_of_settings = find_reached_modules(settings_module)
    modules_of_letters = find_reached_modules("app.features.letters.service")

    assert {
        "app.features.users.service",
        "app.features.letters.service",
        "app.features.notifications.service",
    } <= modules_of_settings
    assert "app.features.users.service" in modules_of_letters
    assert settings_module not in modules_of_letters


def test_users_service_never_reaches_letters_or_reminders() -> None:
    allure.dynamic.story(IMPORT_STORY)

    reached_modules = find_reached_modules("app.features.users.service")

    # The empty case would also pass without this line.
    assert "app.features.users.repository" in reached_modules
    assert not [
        name
        for name in reached_modules
        if name.startswith(("app.features.letters", "app.features.notifications"))
    ]
