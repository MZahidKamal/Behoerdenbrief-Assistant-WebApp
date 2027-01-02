"""Read the two Compose files of the project for the tests.

The project has no YAML package, so a small reader takes the lines of one block
and the tests compare them exactly. The same setting in another YAML form also
fails, and then a person has to look at it.
"""

from pathlib import Path
from typing import Final

_REPOSITORY_FOLDER: Final = Path(__file__).parents[3]

DEVELOPMENT_COMPOSE_FILE: Final = _REPOSITORY_FOLDER / "docker-compose.yml"
FULL_STACK_COMPOSE_FILE: Final = (
    _REPOSITORY_FOLDER / "docker-compose.full-stack-tests.yml"
)

_INDENTATION: Final = "  "


def read_compose_lines(compose_file: Path) -> list[str]:
    """Read a Compose file without its comments.

    Args:
        compose_file: The file.

    Returns:
        The lines, without empty lines and comments.
    """
    return [
        line
        for line in compose_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def read_compose_block(
    *names: str, compose_file: Path = DEVELOPMENT_COMPOSE_FILE
) -> list[str]:
    """Read the lines below the named keys.

    Args:
        *names: The keys from the outside to the inside, for example `services`
            and `worker`.
        compose_file: The file.

    Returns:
        The lines without empty lines, comments and the indentation of the block.
    """
    lines = read_compose_lines(compose_file)
    for name in names:
        # A key with a value on its own line is not a block, so it is not found.
        assert lines.count(f"{name}:") == 1, f"No single block {name}"
        block = []
        for line in lines[lines.index(f"{name}:") + 1 :]:
            if not line.startswith(_INDENTATION):
                break
            block.append(line.removeprefix(_INDENTATION))
        lines = block
    return lines


def read_compose_keys(block: list[str]) -> set[str]:
    """Read the names of the keys of a block, without the keys inside them.

    Args:
        block: The lines of `read_compose_block`.

    Returns:
        The names.
    """
    return {line.split(":")[0] for line in block if not line.startswith(" ")}
