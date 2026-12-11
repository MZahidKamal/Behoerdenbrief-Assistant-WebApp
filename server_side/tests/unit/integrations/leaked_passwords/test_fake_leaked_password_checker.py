"""Unit tests for the fake leaked-password check in `fake.py`.

The fake stands in for Have I Been Pwned in every service test (ARCHITECTURE
§8). These tests prove that it behaves like the interface in `base.py` says,
so tests of services can trust it. Each check goes through a variable typed as
`LeakedPasswordChecker`, so mypy also checks that the fake fits the interface.
"""

import allure
from pydantic import SecretStr

from app.integrations.leaked_passwords.base import LeakedPasswordChecker
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
INTERFACE_STORY = "ARCHITECTURE §8"
LEAK_CHECK_STORY = "SECURITY §4.1"

# Invented test values (RULES §10.2).
LEAKED_PASSWORD = SecretStr("a-leaked-test-passphrase-2026")
SAFE_PASSWORD = SecretStr("a-long-test-passphrase-2026")


def _create_checker(
    leaked_passwords: set[str] | None = None,
) -> tuple[LeakedPasswordChecker, FakeLeakedPasswordChecker]:
    # The same fake twice: once typed as the interface, once as the fake, so a
    # test can check through the interface and still read the counter.
    fake = FakeLeakedPasswordChecker(leaked_passwords)
    return fake, fake


def test_fake_matches_interface_when_checked_with_isinstance() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    fake = FakeLeakedPasswordChecker()

    # Act
    matches_interface = isinstance(fake, LeakedPasswordChecker)

    # Assert
    assert matches_interface is True


async def test_check_password_returns_true_when_password_is_in_leaked_set() -> None:
    allure.dynamic.story(LEAK_CHECK_STORY)

    # Arrange
    checker, _ = _create_checker({LEAKED_PASSWORD.get_secret_value()})

    # Act
    is_leaked = await checker.is_password_leaked(LEAKED_PASSWORD)

    # Assert
    assert is_leaked is True


async def test_check_password_returns_false_when_password_is_not_in_leaked_set() -> (
    None
):
    allure.dynamic.story(LEAK_CHECK_STORY)

    # Arrange
    checker, _ = _create_checker({LEAKED_PASSWORD.get_secret_value()})

    # Act
    is_leaked = await checker.is_password_leaked(SAFE_PASSWORD)

    # Assert
    assert is_leaked is False


async def test_check_password_returns_false_when_fake_has_no_leaked_set() -> None:
    allure.dynamic.story(LEAK_CHECK_STORY)

    # Arrange
    checker, _ = _create_checker()

    # Act
    is_leaked = await checker.is_password_leaked(LEAKED_PASSWORD)

    # Assert
    assert is_leaked is False


async def test_check_password_counts_each_check_when_called_several_times() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    checker, fake = _create_checker({LEAKED_PASSWORD.get_secret_value()})

    # Act
    await checker.is_password_leaked(LEAKED_PASSWORD)
    await checker.is_password_leaked(SAFE_PASSWORD)
    await checker.is_password_leaked(LEAKED_PASSWORD)

    # Assert
    assert fake.checked_password_count == 3
