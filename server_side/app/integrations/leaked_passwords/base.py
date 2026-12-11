"""The interface to the leaked-password check.

Services never call Have I Been Pwned directly. They use
`LeakedPasswordChecker`. The real adapter (`have_i_been_pwned.py`) and the
fake for tests (`fake.py`) both have its method, so a test can pass the fake
(ARCHITECTURE §8, RULES §4.1).

The check fails open (MEMORY D-170): if the service fails or is too slow, the
adapter allows the password and logs a warning. So the method never raises
for an outage, and callers only look at `True` or `False`.
"""

from typing import Protocol, runtime_checkable

from pydantic import SecretStr


@runtime_checkable
class LeakedPasswordChecker(Protocol):
    """What the backend needs from the leaked-password check (SECURITY §4.1)."""

    async def is_password_leaked(self, password: SecretStr) -> bool:
        """Tell whether the password appears in known data leaks.

        Args:
            password: The new password to check.

        Returns:
            `True` when the password is known from a leak. `False` when it is
            not known, or when the check could not run (MEMORY D-170).
        """
        ...
