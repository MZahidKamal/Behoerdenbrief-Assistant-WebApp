"""Refuse every write to the disk, for the tests of uploaded letters.

A letter must never reach the disk without encryption (SECURITY §5.2). Python
tells an audit hook about every file that it opens, also when `tempfile` or
`os.open` does it. So no way to create a file is forgotten here.
"""

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

# Python saves compiled modules here. They hold only our code.
_COMPILED_MODULES_FOLDER = "__pycache__"


class DiskWriteRefusedError(Exception):
    """The code tried to write a file while this was not allowed."""


class _DiskWriteGuard:
    """Remembers whether writes are refused now, and what was tried."""

    def __init__(self) -> None:
        self.is_active = False
        self.is_installed = False
        self.refused_paths: list[str] = []

    def handle_event(self, event: str, arguments: tuple[object, ...]) -> None:
        if not self.is_active or event != "open":
            return
        path, _, flags = arguments
        if not isinstance(flags, int) or not flags & _WRITE_FLAGS:
            return
        if _COMPILED_MODULES_FOLDER in str(path):
            return
        self.refused_paths.append(str(path))
        raise DiskWriteRefusedError("This test allows no write to the disk.")


_guard = _DiskWriteGuard()


@contextmanager
def refuse_disk_writes() -> Iterator[list[str]]:
    """Let every try to create or write a file fail inside the `with` block.

    Yields:
        The paths that the code tried to write. The test checks that the list
        is empty, because the code could catch the error.
    """
    # Python cannot remove an audit hook, so there is only one, and it does
    # nothing outside the block.
    if not _guard.is_installed:
        sys.addaudithook(_guard.handle_event)
        _guard.is_installed = True

    _guard.refused_paths = []
    _guard.is_active = True
    try:
        yield _guard.refused_paths
    finally:
        _guard.is_active = False
