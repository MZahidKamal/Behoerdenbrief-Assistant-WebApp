"""A store in memory for tests of the one-time download tokens."""

from app.core.download_tokens import DownloadTokenStoreUnavailableError


class InMemoryDownloadTokenStore:
    """Token values in a dictionary. It never deletes them by time.

    So a test can check the end time inside the value with a fake clock. A
    test can also change a stored value, for example to damage it.

    Attributes:
        values: The stored value of every token by key.
        expiry_seconds_by_key: The expiry that each key was saved with.
        taken_keys: The key of every `take_value` call, in order.
        is_unavailable: When `True`, every call raises
            `DownloadTokenStoreUnavailableError`, like a Redis that is down.
    """

    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.expiry_seconds_by_key: dict[str, int] = {}
        self.taken_keys: list[str] = []
        self.is_unavailable = False

    async def save_value(self, key: str, value: str, expiry_seconds: int) -> None:
        """Store one value.

        Args:
            key: The key of the token.
            value: The text to store.
            expiry_seconds: The expiry. Only written down.

        Raises:
            DownloadTokenStoreUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        self.values[key] = value.encode("utf-8")
        self.expiry_seconds_by_key[key] = expiry_seconds

    async def take_value(self, key: str) -> bytes | None:
        """Return one value and delete it.

        Args:
            key: The key of the token.

        Returns:
            The value, or `None` when the key does not exist.

        Raises:
            DownloadTokenStoreUnavailableError: `is_unavailable` is `True`.
        """
        self._raise_when_unavailable()
        self.taken_keys.append(key)
        return self.values.pop(key, None)

    def _raise_when_unavailable(self) -> None:
        if self.is_unavailable:
            raise DownloadTokenStoreUnavailableError()
