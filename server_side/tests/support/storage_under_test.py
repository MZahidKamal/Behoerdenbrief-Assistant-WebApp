"""One view on every storage adapter, so the same tests run against all of them.

A test calls the adapter and looks at the storage behind it: which files it
has, and whether it is down or refuses requests.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from app.integrations.storage.base import StorageAdapter, StorageBucket
from app.integrations.storage.fake import FakeStorageAdapter


class StorageState(Protocol):
    """The storage behind an adapter, as a test sees and changes it."""

    files: dict[tuple[StorageBucket, str], bytes]
    is_unavailable: bool
    is_refusing_requests: bool


@dataclass(frozen=True)
class StorageUnderTest:
    """An adapter and the storage behind it.

    Attributes:
        adapter: The adapter that the test calls.
        state: The storage that the adapter talks to.
    """

    adapter: StorageAdapter
    state: StorageState


def build_fake_storage() -> StorageUnderTest:
    """Build the fake adapter. It is its own storage.

    Returns:
        The fake as adapter and as storage.
    """
    fake_storage_adapter = FakeStorageAdapter()
    return StorageUnderTest(adapter=fake_storage_adapter, state=fake_storage_adapter)


# Every adapter that must behave the same.
STORAGE_BUILDERS: dict[str, Callable[[], StorageUnderTest]] = {
    "fake": build_fake_storage,
}
