"""A fake leaked-password check for tests.

It calls no service (ARCHITECTURE §8). A test says which passwords count as
leaked; every other password is allowed. It counts the checks, so a service
test can prove that the check ran.
"""

from pydantic import SecretStr


class FakeLeakedPasswordChecker:
    """An in-memory stand-in for `LeakedPasswordChecker`.

    Args:
        leaked_passwords: The passwords that count as leaked. `None` means
            that no password counts as leaked.

    Attributes:
        leaked_passwords: The passwords that count as leaked.
        checked_password_count: How many times `is_password_leaked` ran.
    """

    def __init__(self, leaked_passwords: set[str] | None = None) -> None:
        self.leaked_passwords: set[str] = (
            set() if leaked_passwords is None else set(leaked_passwords)
        )
        self.checked_password_count = 0

    async def is_password_leaked(self, password: SecretStr) -> bool:
        """Tell whether the password is in `leaked_passwords`.

        Args:
            password: The password to check.

        Returns:
            `True` when the password is in `leaked_passwords`, else `False`.
        """
        self.checked_password_count += 1
        return password.get_secret_value() in self.leaked_passwords
