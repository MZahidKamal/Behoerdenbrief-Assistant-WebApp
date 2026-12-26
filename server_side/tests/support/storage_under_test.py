"""One view on every storage adapter, so the same tests run against all of them.

A test calls the adapter and looks at the storage behind it: which files it
has, and whether it is down or refuses requests.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import httpx
from pydantic import SecretStr

from app.integrations.storage.base import StorageAdapter, StorageBucket
from app.integrations.storage.fake import FakeStorageAdapter
from app.integrations.storage.supabase import SupabaseStorageAdapter
from tests.support.simulated_supabase_storage import SimulatedSupabaseStorage

# Invented test values (RULES §10.2). The URL ends with "/" like the setting.
SUPABASE_URL = "https://supabase.example.test/"
SECRET_KEY = SecretStr("sb_secret_invented_storage_key")


class StorageState(Protocol):
    """The storage behind an adapter, as a test sees and changes it."""

    files: dict[tuple[StorageBucket, str], bytes]
    creation_times: dict[str, datetime]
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


def build_supabase_storage() -> StorageUnderTest:
    """Build the real adapter with a simulated Supabase behind it.

    Returns:
        The real adapter and the simulated storage.
    """
    simulated_storage = SimulatedSupabaseStorage(SECRET_KEY.get_secret_value())
    return StorageUnderTest(
        adapter=SupabaseStorageAdapter(
            supabase_url=SUPABASE_URL,
            secret_key=SECRET_KEY,
            http_transport=httpx.MockTransport(simulated_storage.handle_request),
        ),
        state=simulated_storage,
    )


# Every adapter that must behave the same.
STORAGE_BUILDERS: dict[str, Callable[[], StorageUnderTest]] = {
    "fake": build_fake_storage,
    "supabase": build_supabase_storage,
}
