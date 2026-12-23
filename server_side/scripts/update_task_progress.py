"""Build the progress view in `docs/TASK.md` from `docs/TASKS.md`.

Run it in `server_side/` (RULES §11.4, MEMORY D-160):

    uv run python scripts/update_task_progress.py --pull-request <number>
    uv run python scripts/update_task_progress.py --check

Only the block between the two marker lines is built again. The script uses
only the Python standard library, so it runs without the app and its settings.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

DOCUMENTS_FOLDER_PATH = Path(__file__).resolve().parents[2] / "docs"
DEFAULT_TASKS_FILE_PATH = DOCUMENTS_FOLDER_PATH / "TASKS.md"
DEFAULT_PROGRESS_FILE_PATH = DOCUMENTS_FOLDER_PATH / "TASK.md"

UPDATE_COMMAND = "uv run python scripts/update_task_progress.py --pull-request <number>"
START_MARKER = (
    "<!-- progress:start (generated after each squash merge; do not edit by hand) -->"
)
END_MARKER = "<!-- progress:end -->"

# A title line, for example "- [x] **T-001** · Root files". The status box is
# optional here, so a title without one is found and reported.
TITLE_LINE_PATTERN = re.compile(r"- (?:\[(?P<status>[^\]]*)\] ?)?\*\*T-(?P<number>\d+)")
PART_LINE_PREFIX = "  - Part: "
LAST_UPDATE_PATTERN = re.compile(r"last update: PR #(\d+)_")

GRID_COLUMN_COUNT = 20
SEGMENT_COUNT = 20
EMPTY_SEGMENT = "⬛"
SUBSCRIPT_DIGITS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


class TaskProgressError(Exception):
    """A file does not have the form that the script needs."""


class TaskStatus(StrEnum):
    """The status box of a task (TASKS §1)."""

    OPEN = " "
    DONE = "x"
    CANCELLED = "-"


class TaskPart(StrEnum):
    """The part of the project with most of the work of a task (TASKS §1)."""

    FRONTEND = "frontend"
    BACKEND = "backend"
    OTHER = "other"


PART_SQUARES = {
    TaskPart.FRONTEND: "🟦",
    TaskPart.BACKEND: "🟧",
    TaskPart.OTHER: "⬜",
}


@dataclass(frozen=True)
class Task:
    """One task of `docs/TASKS.md`.

    Attributes:
        number: The number in the id, for example 108 for T-108.
        status: Open, done or cancelled.
        part: Frontend, backend or other.
    """

    number: int
    status: TaskStatus
    part: TaskPart


def read_tasks(tasks_text: str) -> list[Task]:
    """Read all tasks from the text of `docs/TASKS.md`.

    Args:
        tasks_text: The whole text of the file.

    Returns:
        The tasks, ordered by the number in the id.

    Raises:
        TaskProgressError: An entry is wrong; the message names the task id.
    """
    tasks_by_number: dict[int, Task] = {}
    lines = tasks_text.splitlines()

    # The next line of the last title does not exist, so "" stands for it.
    for line, next_line in zip(lines, [*lines[1:], ""], strict=True):
        title_match = TITLE_LINE_PATTERN.match(line)
        if title_match is None:
            continue

        # An id is never used again (TASKS §1).
        task_id = f"T-{title_match['number']}"
        number = int(title_match["number"])
        if number in tasks_by_number:
            raise TaskProgressError(f"{task_id}: this id is used twice.")

        tasks_by_number[number] = Task(
            number=number,
            status=_read_status(task_id, title_match["status"]),
            part=_read_part(task_id, next_line),
        )
    return [tasks_by_number[number] for number in sorted(tasks_by_number)]


def _read_status(task_id: str, status_text: str | None) -> TaskStatus:
    if status_text is None:
        raise TaskProgressError(f"{task_id}: the title line has no status.")
    try:
        return TaskStatus(status_text)
    except ValueError:
        raise TaskProgressError(
            f"{task_id}: unknown status '[{status_text}]'. Use [ ], [x] or [-]."
        ) from None


def _read_part(task_id: str, line_under_title: str) -> TaskPart:
    if not line_under_title.startswith(PART_LINE_PREFIX):
        raise TaskProgressError(
            f"{task_id}: the line under the title must be '{PART_LINE_PREFIX}<part>'. "
            "Use frontend, backend or other."
        )
    part_text = line_under_title.removeprefix(PART_LINE_PREFIX)
    try:
        return TaskPart(part_text)
    except ValueError:
        raise TaskProgressError(
            f"{task_id}: unknown part '{part_text}'. Use frontend, backend or other."
        ) from None


def build_progress_block(tasks: Sequence[Task], pull_request_number: int) -> str:
    """Build the Markdown between the two marker lines.

    Args:
        tasks: All tasks, in the order of the cells.
        pull_request_number: The number for the last line of the block.

    Returns:
        The parts of the block with one empty line between them.
    """
    # A cancelled task gets no cell and is in no number.
    counted_tasks = [task for task in tasks if task.status != TaskStatus.CANCELLED]
    done_count = _count_done(counted_tasks)
    total_count = len(counted_tasks)

    part_legend = " · ".join(
        f"{square} {part.value} done" for part, square in PART_SQUARES.items()
    )
    return "\n\n".join(
        [
            f"**{done_count} / {total_count} done · {total_count - done_count} open · "
            f"{_format_percent(done_count, total_count)}**",
            f"{part_legend} · a number alone = open",
            _build_grid(counted_tasks),
            _build_progress_table(counted_tasks),
            "_Updated after each squash merge · "
            f"last update: PR #{pull_request_number}_",
        ]
    )


def _build_grid(tasks: Sequence[Task]) -> str:
    # Blank cells fill the last row, so every row has the same length.
    cells = [_build_cell(task) for task in tasks]
    cells += [" "] * (-len(cells) % GRID_COLUMN_COUNT)

    rows = [
        f"| {' | '.join(cells[start : start + GRID_COLUMN_COUNT])} |"
        for start in range(0, len(cells), GRID_COLUMN_COUNT)
    ]
    header_row = "|" + " |" * GRID_COLUMN_COUNT
    alignment_row = "|" + ":-:|" * GRID_COLUMN_COUNT
    return "\n".join([header_row, alignment_row, *rows])


def _build_cell(task: Task) -> str:
    small_number = str(task.number).translate(SUBSCRIPT_DIGITS)
    if task.status == TaskStatus.DONE:
        return f"{PART_SQUARES[task.part]} {small_number}"
    return small_number


def _build_progress_table(tasks: Sequence[Task]) -> str:
    rows = [_build_progress_row("All", "🟩", tasks)]
    for part, square in PART_SQUARES.items():
        part_tasks = [task for task in tasks if task.part == part]
        rows.append(
            _build_progress_row(f"{square} {part.value.title()}", square, part_tasks)
        )
    return "\n".join(
        [
            "| Part | Progress | ✅ Done | ⏳ Open | Total |",
            "|---|---|--:|--:|--:|",
            *rows,
        ]
    )


def _build_progress_row(label: str, square: str, tasks: Sequence[Task]) -> str:
    done_count = _count_done(tasks)
    total_count = len(tasks)

    filled_count = _divide_and_round_half_up(done_count * SEGMENT_COUNT, total_count)
    progress_bar = square * filled_count + EMPTY_SEGMENT * (
        SEGMENT_COUNT - filled_count
    )
    done_text = _format_count(done_count, total_count)
    open_text = _format_count(total_count - done_count, total_count)
    return f"| {label} | {progress_bar} | {done_text} | {open_text} | {total_count} |"


def _count_done(tasks: Sequence[Task]) -> int:
    return sum(task.status == TaskStatus.DONE for task in tasks)


def _format_count(count: int, total_count: int) -> str:
    # A part with no tasks has nothing to point out, so its zero is not bold.
    count_text = f"**{count}**" if total_count else "0"
    return f"{count_text} · {_format_percent(count, total_count)}"


def _format_percent(count: int, total_count: int) -> str:
    # Count in tenths of a percent, so no float can change the rounding.
    tenths = _divide_and_round_half_up(count * 1000, total_count)
    return f"{tenths // 10}.{tenths % 10} %"


def _divide_and_round_half_up(dividend: int, divisor: int) -> int:
    # A part with no tasks has the divisor 0; its share is 0.
    if divisor == 0:
        return 0
    return (2 * dividend + divisor) // (2 * divisor)


def split_at_markers(progress_text: str) -> tuple[str, str, str]:
    """Split the text of `docs/TASK.md` at its two marker lines.

    Args:
        progress_text: The whole text of the file.

    Returns:
        The text up to and with the start marker, the old block, and the text
        from the end marker on.

    Raises:
        TaskProgressError: A marker is missing, used twice or in the wrong order.
    """
    start_index = progress_text.find(START_MARKER)
    end_index = progress_text.find(END_MARKER)
    each_marker_is_there_once = (
        progress_text.count(START_MARKER) == 1 and progress_text.count(END_MARKER) == 1
    )
    if not each_marker_is_there_once or end_index < start_index:
        raise TaskProgressError(
            "TASK.md needs each marker line once, the start before the end:\n"
            f"{START_MARKER}\n{END_MARKER}"
        )

    block_index = start_index + len(START_MARKER)
    return (
        progress_text[:block_index],
        progress_text[block_index:end_index],
        progress_text[end_index:],
    )


def _read_file(file_path: Path) -> str:
    try:
        return file_path.read_text(encoding="utf-8")
    except OSError as error:
        raise TaskProgressError(f"Cannot read {file_path}.") from error


def _parse_pull_request_number(text: str) -> int:
    # Only a number from 1 on can be a pull request.
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise argparse.ArgumentTypeError("it must be a whole number from 1 on")
    return int(text)


def _parse_arguments(arguments: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="update_task_progress.py",
        description="Build the progress view in docs/TASK.md from docs/TASKS.md.",
    )
    # The check keeps the number of the file, so the two options exclude
    # each other.
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--pull-request",
        type=_parse_pull_request_number,
        metavar="<number>",
        help="number for the last line; without it, the number in the file stays",
    )
    options.add_argument(
        "--check",
        action="store_true",
        help="write nothing; fail when docs/TASK.md is not up to date",
    )
    return parser.parse_args(arguments)


def main(
    arguments: Sequence[str] | None = None,
    tasks_file_path: Path = DEFAULT_TASKS_FILE_PATH,
    progress_file_path: Path = DEFAULT_PROGRESS_FILE_PATH,
) -> int:
    """Write the progress view, or check it with `--check`.

    Args:
        arguments: The command-line arguments; `None` reads them from `sys.argv`.
        tasks_file_path: The file with the tasks. Tests give another one.
        progress_file_path: The file with the view. Tests give another one.

    Returns:
        0 when it worked, 1 for a wrong file or a view that is not up to date.
    """
    parsed_arguments = _parse_arguments(arguments)
    is_check: bool = parsed_arguments.check
    pull_request_number: int | None = parsed_arguments.pull_request

    try:
        tasks = read_tasks(_read_file(tasks_file_path))
        progress_text = _read_file(progress_file_path)
        text_before, old_block, text_after = split_at_markers(progress_text)

        # Without the option, the number in the old block stays.
        if pull_request_number is None:
            last_update_match = LAST_UPDATE_PATTERN.search(old_block)
            if last_update_match is None:
                raise TaskProgressError(
                    f"TASK.md names no pull request yet. Run: {UPDATE_COMMAND}"
                )
            pull_request_number = int(last_update_match[1])
    except TaskProgressError as error:
        print(error, file=sys.stderr)
        return 1

    new_block = build_progress_block(tasks, pull_request_number)
    new_progress_text = f"{text_before}\n\n{new_block}\n\n{text_after}"

    if is_check:
        if new_progress_text == progress_text:
            return 0
        print(
            f"docs/TASK.md is not up to date. Run in server_side/: {UPDATE_COMMAND}",
            file=sys.stderr,
        )
        return 1

    # "\n" also on Windows, as .gitattributes asks for.
    progress_file_path.write_text(new_progress_text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
