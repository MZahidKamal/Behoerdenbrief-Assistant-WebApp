"""The Have I Been Pwned adapter for the leaked-password check.

Only the first 5 characters of the SHA-1 hash of the password leave the server
(k-anonymity, SECURITY §4.1). The range API answers with every known hash
suffix for that prefix, one `SUFFIX:COUNT` per line. With `Add-Padding: true`
it adds lines with count 0, so the size of the answer tells nothing. The
password is leaked when its suffix is listed with a count of 1 or more.

The check fails open (MEMORY D-170): a timeout, a network error, a status
other than 200 or a broken answer allows the password and logs one warning.
The whole call may take at most 3 seconds, and there is no retry. No log line
has the password, the hash, the prefix or the answer body (SECURITY §15,
RULES §8).
"""

import asyncio
import hashlib
import logging
from typing import Final

import httpx
from pydantic import SecretStr

logger = logging.getLogger(__name__)

HAVE_I_BEEN_PWNED_RANGE_URL: Final = "https://api.pwnedpasswords.com/range/"
# Have I Been Pwned asks every caller to name its app.
HAVE_I_BEEN_PWNED_USER_AGENT: Final = "Behoerdenbrief-Assistant"
HAVE_I_BEEN_PWNED_TIMEOUT_SECONDS: Final = 3.0
HASH_PREFIX_LENGTH: Final = 5
HAVE_I_BEEN_PWNED_OPERATION_NAME: Final = "check_leaked_password"


class BrokenRangeAnswerError(ValueError):
    """A line of the range answer is not `SUFFIX:COUNT` with a whole number."""


class HaveIBeenPwnedLeakedPasswordChecker:
    """Checks passwords against the Have I Been Pwned range API.

    Args:
        http_transport: Only for tests: a fake transport, so no network is
            used. `None` means the real network.
    """

    def __init__(self, http_transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http_transport = http_transport

    async def is_password_leaked(self, password: SecretStr) -> bool:
        """Tell whether the password appears in known data leaks.

        Args:
            password: The new password to check.

        Returns:
            `True` when the suffix is listed with a count of 1 or more.
            `False` when it is not listed, or when the check failed.
        """
        # SHA-1 is only the lookup key of the range API, not password storage.
        password_hash = (
            hashlib.sha1(password.get_secret_value().encode(), usedforsecurity=False)
            .hexdigest()
            .upper()
        )
        hash_prefix = password_hash[:HASH_PREFIX_LENGTH]
        hash_suffix = password_hash[HASH_PREFIX_LENGTH:]
        try:
            # The constant is read here, at call time, so a test can lower it.
            async with asyncio.timeout(HAVE_I_BEEN_PWNED_TIMEOUT_SECONDS):
                response = await self._send_range_request(hash_prefix)
            if response.status_code != httpx.codes.OK:
                _log_check_failure({"status_code": response.status_code})
                return False
            leak_count = _find_leak_count(response.text, hash_suffix)
        except (httpx.HTTPError, TimeoutError, BrokenRangeAnswerError) as error:
            _log_check_failure({"error_type": type(error).__name__})
            return False
        return leak_count >= 1

    async def _send_range_request(self, hash_prefix: str) -> httpx.Response:
        async with httpx.AsyncClient(
            transport=self._http_transport,
            timeout=HAVE_I_BEEN_PWNED_TIMEOUT_SECONDS,
        ) as client:
            return await client.get(
                HAVE_I_BEEN_PWNED_RANGE_URL + hash_prefix,
                headers={
                    "Add-Padding": "true",
                    "User-Agent": HAVE_I_BEEN_PWNED_USER_AGENT,
                },
            )


def _find_leak_count(range_answer: str, hash_suffix: str) -> int:
    leak_count = 0
    for answer_line in range_answer.splitlines():
        # An empty line (for example a blank line at the end) is not a broken line.
        if not answer_line:
            continue
        listed_suffix, separator, count_text = answer_line.partition(":")
        if not separator or not (count_text.isascii() and count_text.isdigit()):
            raise BrokenRangeAnswerError("A line of the range answer is broken.")
        if listed_suffix == hash_suffix:
            leak_count = int(count_text)
    return leak_count


def _log_check_failure(failure_fields: dict[str, str | int]) -> None:
    # Only these fields: never the password, the hash, the prefix or the answer.
    logger.warning(
        "Leaked-password check failed; the password is allowed",
        extra={"operation": HAVE_I_BEEN_PWNED_OPERATION_NAME, **failure_fields},
    )
