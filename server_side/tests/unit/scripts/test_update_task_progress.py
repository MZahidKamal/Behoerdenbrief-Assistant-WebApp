"""Unit tests for the task progress view in `scripts/update_task_progress.py`."""

import re
import runpy
import sys
from pathlib import Path

import allure
import pytest

from scripts.update_task_progress import (
    DEFAULT_PROGRESS_FILE_PATH,
    DEFAULT_TASKS_FILE_PATH,
    main,
    read_tasks,
)

# Allure groups the results by feature. The script belongs to no feature.
pytestmark = [allure.feature("server")]

STORY = "RULES §11.4"
START_MARKER = (
    "<!-- progress:start (generated after each squash merge; do not edit by hand) -->"
)
END_MARKER = "<!-- progress:end -->"
EMPTY_PROGRESS_TEXT = f"# Tasks\n\n{START_MARKER}\n{END_MARKER}\n"

# Four tasks that count: two done and two open, not in the order of their ids.
EXAMPLE_TASKS_TEXT = (
    "# TASKS\n"
    "\n"
    "- [x] **T-010** · Write the guide\n"
    "  - Part: other\n"
    "  - Done when: The guide exists\n"
    "\n"
    "- [x] **T-001** **[Check K-01]** · Build the server\n"
    "  - Part: backend\n"
    "  - Done when: The server answers\n"
    "\n"
    "- [ ] **T-002** · Build the page\n"
    "  - Part: frontend\n"
    "  - Done when: The page shows\n"
    "\n"
    "- [ ] **T-003** · Build the worker\n"
    "  - Part: backend\n"
    "  - Done when: The worker runs\n"
)

# The whole file for the example, typed by hand as the oracle.
EXAMPLE_PROGRESS_TEXT = (
    "# Tasks\n"
    "\n"
    f"{START_MARKER}\n"
    "\n"
    "**2 / 4 done · 2 open · 50.0 %**\n"
    "\n"
    "🟦 frontend done · 🟧 backend done · ⬜ other done · a number alone = open\n"
    "\n"
    "| | | | | | | | | | | | | | | | | | | | |\n"
    "|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:"
    "|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|\n"
    "| 🟧 ₁ | ₂ | ₃ | ⬜ ₁₀ |   |   |   |   |   |   "
    "|   |   |   |   |   |   |   |   |   |   |\n"
    "\n"
    "| Part | Progress | ✅ Done | ⏳ Open | Total |\n"
    "|---|---|--:|--:|--:|\n"
    "| All | 🟩🟩🟩🟩🟩🟩🟩🟩🟩🟩⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛ "
    "| **2** · 50.0 % | **2** · 50.0 % | 4 |\n"
    "| 🟦 Frontend | ⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛ "
    "| **0** · 0.0 % | **1** · 100.0 % | 1 |\n"
    "| 🟧 Backend | 🟧🟧🟧🟧🟧🟧🟧🟧🟧🟧⬛⬛⬛⬛⬛⬛⬛⬛⬛⬛ "
    "| **1** · 50.0 % | **1** · 50.0 % | 2 |\n"
    "| ⬜ Other | ⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜⬜ "
    "| **1** · 100.0 % | **0** · 0.0 % | 1 |\n"
    "\n"
    "_Updated after each squash merge · last update: PR #12_\n"
    "\n"
    f"{END_MARKER}\n"
)


def _build_task_entry(number: int, status: str = " ", part: str = "backend") -> str:
    return f"- [{status}] **T-{number:03d}** · Invented task\n  - Part: {part}\n\n"


def _write_files(
    folder_path: Path, tasks_text: str, progress_text: str = EMPTY_PROGRESS_TEXT
) -> tuple[Path, Path]:
    tasks_file_path = folder_path / "TASKS.md"
    tasks_file_path.write_text(tasks_text, encoding="utf-8", newline="\n")
    progress_file_path = folder_path / "TASK.md"
    progress_file_path.write_text(progress_text, encoding="utf-8", newline="\n")
    return tasks_file_path, progress_file_path


def _build_progress_text(folder_path: Path, tasks_text: str) -> str:
    # Run the script once with new files and return the written view.
    tasks_file_path, progress_file_path = _write_files(folder_path, tasks_text)
    exit_code = main(["--pull-request", "12"], tasks_file_path, progress_file_path)
    assert exit_code == 0
    return progress_file_path.read_text(encoding="utf-8")


def _get_grid_rows(progress_text: str) -> list[str]:
    # The rows between the column line and the next empty line.
    lines = progress_text.splitlines()
    first_row_index = lines.index("|" + ":-:|" * 20) + 1
    return lines[first_row_index : lines.index("", first_row_index)]


def _get_progress_row(progress_text: str, label: str) -> str:
    rows = [
        line for line in progress_text.splitlines() if line.startswith(f"| {label} |")
    ]
    assert len(rows) == 1
    return rows[0]


def test_main_writes_the_whole_file_when_example_is_given(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Act
    progress_text = _build_progress_text(tmp_path, EXAMPLE_TASKS_TEXT)

    # Assert
    assert progress_text == EXAMPLE_PROGRESS_TEXT


def test_main_adds_a_cell_and_new_counts_when_task_is_added(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_text = EXAMPLE_TASKS_TEXT + "\n" + _build_task_entry(11, "x", "frontend")

    # Act
    progress_text = _build_progress_text(tmp_path, tasks_text)

    # Assert
    assert "**3 / 5 done · 2 open · 60.0 %**" in progress_text
    assert "| ⬜ ₁₀ | 🟦 ₁₁ |   |" in progress_text
    assert _get_progress_row(progress_text, "🟦 Frontend").endswith(
        "| **1** · 50.0 % | **1** · 50.0 % | 2 |"
    )


def test_main_shows_empty_bars_when_no_task_is_done(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Act
    progress_text = _build_progress_text(
        tmp_path, _build_task_entry(1) + _build_task_entry(2)
    )

    # Assert
    assert "**0 / 2 done · 2 open · 0.0 %**" in progress_text
    assert _get_grid_rows(progress_text) == ["| ₁ | ₂ |" + "   |" * 18]
    assert _get_progress_row(progress_text, "All") == (
        f"| All | {'⬛' * 20} | **0** · 0.0 % | **2** · 100.0 % | 2 |"
    )


def test_main_shows_full_bars_when_all_tasks_are_done(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Act
    progress_text = _build_progress_text(
        tmp_path,
        _build_task_entry(1, "x", "frontend")
        + _build_task_entry(2, "x", "backend")
        + _build_task_entry(3, "x", "other"),
    )

    # Assert: each row has its own colour.
    assert "**3 / 3 done · 0 open · 100.0 %**" in progress_text
    for label, square, total in [
        ("All", "🟩", 3),
        ("🟦 Frontend", "🟦", 1),
        ("🟧 Backend", "🟧", 1),
        ("⬜ Other", "⬜", 1),
    ]:
        assert _get_progress_row(progress_text, label) == (
            f"| {label} | {square * 20} "
            f"| **{total}** · 100.0 % | **0** · 0.0 % | {total} |"
        )


def test_main_shows_zero_when_part_has_no_tasks(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Act
    progress_text = _build_progress_text(tmp_path, _build_task_entry(1, "x"))

    # Assert
    assert _get_progress_row(progress_text, "⬜ Other") == (
        f"| ⬜ Other | {'⬛' * 20} | 0 · 0.0 % | 0 · 0.0 % | 0 |"
    )


@pytest.mark.parametrize(
    ("done_count", "total_count", "filled_count", "done_percent"),
    [
        pytest.param(1, 40, 1, "2.5 %", id="half a segment goes up"),
        pytest.param(1, 41, 0, "2.4 %", id="less than half goes down"),
        pytest.param(1, 16, 1, "6.3 %", id="half a tenth goes up"),
    ],
)
def test_main_rounds_half_up_when_share_is_between_two_steps(
    tmp_path: Path,
    done_count: int,
    total_count: int,
    filled_count: int,
    done_percent: str,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_text = "".join(
        _build_task_entry(number, "x" if number <= done_count else " ")
        for number in range(1, total_count + 1)
    )

    # Act
    progress_text = _build_progress_text(tmp_path, tasks_text)

    # Assert
    bar = "🟩" * filled_count + "⬛" * (20 - filled_count)
    assert _get_progress_row(progress_text, "All").startswith(
        f"| All | {bar} | **{done_count}** · {done_percent} |"
    )


def test_main_adds_no_blank_cell_when_last_row_is_full(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Act
    progress_text = _build_progress_text(
        tmp_path, "".join(_build_task_entry(number) for number in range(1, 21))
    )

    # Assert
    grid_rows = _get_grid_rows(progress_text)
    assert len(grid_rows) == 1
    assert grid_rows[0].endswith("| ₁₉ | ₂₀ |")
    assert "|   |" not in grid_rows[0]


def test_main_fills_last_row_with_blanks_when_it_is_not_full(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Act
    progress_text = _build_progress_text(
        tmp_path, "".join(_build_task_entry(number) for number in range(1, 22))
    )

    # Assert
    grid_rows = _get_grid_rows(progress_text)
    assert len(grid_rows) == 2
    assert grid_rows[1] == "| ₂₁ |" + "   |" * 19


def test_main_leaves_task_out_when_it_is_cancelled(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_text = EXAMPLE_TASKS_TEXT + "\n" + _build_task_entry(4, "-", "frontend")

    # Act
    progress_text = _build_progress_text(tmp_path, tasks_text)

    # Assert: no cell and no number changes.
    assert progress_text == EXAMPLE_PROGRESS_TEXT


def test_main_keeps_text_outside_when_block_is_rebuilt(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Arrange: own text before and after the markers, an old block between them.
    text_before = "# My tasks\n\nText before.\n\n"
    text_after = "\n\nText after.\n"
    tasks_file_path, progress_file_path = _write_files(
        tmp_path,
        EXAMPLE_TASKS_TEXT,
        f"{text_before}{START_MARKER}\nold block\n{END_MARKER}{text_after}",
    )

    # Act
    main(["--pull-request", "12"], tasks_file_path, progress_file_path)

    # Assert
    progress_text = progress_file_path.read_text(encoding="utf-8")
    assert progress_text.startswith(f"{text_before}{START_MARKER}\n\n**2 / 4 done")
    assert progress_text.endswith(f"PR #12_\n\n{END_MARKER}{text_after}")
    assert "old block" not in progress_text


def test_main_writes_utf_8_with_newline_only_when_file_is_written(
    tmp_path: Path,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_file_path, progress_file_path = _write_files(tmp_path, EXAMPLE_TASKS_TEXT)

    # Act
    main(["--pull-request", "12"], tasks_file_path, progress_file_path)

    # Assert: the exact bytes, also on Windows.
    assert progress_file_path.read_bytes() == EXAMPLE_PROGRESS_TEXT.encode("utf-8")


def test_main_keeps_the_number_when_option_is_missing(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Arrange: the file already names pull request 12.
    tasks_file_path, progress_file_path = _write_files(
        tmp_path,
        EXAMPLE_TASKS_TEXT + "\n" + _build_task_entry(11),
        EXAMPLE_PROGRESS_TEXT,
    )

    # Act
    exit_code = main([], tasks_file_path, progress_file_path)

    # Assert: the counts are new, the number is the old one.
    progress_text = progress_file_path.read_text(encoding="utf-8")
    assert exit_code == 0
    assert "**2 / 5 done · 3 open · 40.0 %**" in progress_text
    assert "last update: PR #12_" in progress_text


def test_main_changes_the_number_when_option_is_given(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_file_path, progress_file_path = _write_files(
        tmp_path, EXAMPLE_TASKS_TEXT, EXAMPLE_PROGRESS_TEXT
    )

    # Act
    main(["--pull-request", "345"], tasks_file_path, progress_file_path)

    # Assert: only the number differs.
    assert progress_file_path.read_text(encoding="utf-8") == (
        EXAMPLE_PROGRESS_TEXT.replace("PR #12_", "PR #345_")
    )


@pytest.mark.parametrize(
    ("tasks_text", "expected_message"),
    [
        pytest.param(
            "- [ ] **T-007** · Invented task\n  - Done when: It works\n",
            "T-007: the line under the title must be '  - Part: ",
            id="no part line",
        ),
        pytest.param(
            "- [ ] **T-007** · Invented task\n",
            "T-007: the line under the title must be '  - Part: ",
            id="title is the last line",
        ),
        pytest.param(
            "- [ ] **T-007** · Task\n  - Done when: It works\n  - Part: other\n",
            "T-007: the line under the title must be '  - Part: ",
            id="part line not under the title",
        ),
        pytest.param(
            _build_task_entry(7, " ", "design"),
            "T-007: unknown part 'design'",
            id="unknown part",
        ),
        pytest.param(
            _build_task_entry(7) + _build_task_entry(8) + _build_task_entry(7),
            "T-007: this id is used twice",
            id="id used twice",
        ),
        pytest.param(
            _build_task_entry(7, "y"),
            "T-007: unknown status '[y]'",
            id="unknown status",
        ),
        pytest.param(
            "- **T-007** · Invented task\n  - Part: other\n",
            "T-007: the title line has no status",
            id="no status",
        ),
    ],
)
def test_main_returns_1_and_names_the_task_when_entry_is_wrong(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    tasks_text: str,
    expected_message: str,
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_file_path, progress_file_path = _write_files(tmp_path, tasks_text)

    # Act
    exit_code = main(["--pull-request", "12"], tasks_file_path, progress_file_path)

    # Assert: a clear message and no change of the file.
    assert exit_code == 1
    assert expected_message in capsys.readouterr().err
    assert progress_file_path.read_text(encoding="utf-8") == EMPTY_PROGRESS_TEXT


@pytest.mark.parametrize(
    "progress_text",
    [
        pytest.param("# Tasks\n", id="no markers"),
        pytest.param(f"{START_MARKER}\n", id="no end marker"),
        pytest.param(f"{END_MARKER}\n", id="no start marker"),
        pytest.param(f"{END_MARKER}\n{START_MARKER}\n", id="wrong order"),
        pytest.param(EMPTY_PROGRESS_TEXT * 2, id="markers twice"),
    ],
)
def test_main_returns_1_when_markers_are_wrong(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], progress_text: str
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_file_path, progress_file_path = _write_files(
        tmp_path, EXAMPLE_TASKS_TEXT, progress_text
    )

    # Act
    exit_code = main(["--pull-request", "12"], tasks_file_path, progress_file_path)

    # Assert
    assert exit_code == 1
    assert "TASK.md needs each marker line once" in capsys.readouterr().err
    assert progress_file_path.read_text(encoding="utf-8") == progress_text


@pytest.mark.parametrize("missing_file_name", ["TASKS.md", "TASK.md"])
def test_main_returns_1_when_file_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], missing_file_name: str
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_file_path, progress_file_path = _write_files(tmp_path, EXAMPLE_TASKS_TEXT)
    missing_file_path = tmp_path / missing_file_name
    missing_file_path.unlink()

    # Act
    exit_code = main(["--pull-request", "12"], tasks_file_path, progress_file_path)

    # Assert
    assert exit_code == 1
    assert f"Cannot read {missing_file_path}" in capsys.readouterr().err
    assert not missing_file_path.exists()


def test_main_returns_1_when_no_number_is_known(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: an empty block and no option.
    tasks_file_path, progress_file_path = _write_files(tmp_path, EXAMPLE_TASKS_TEXT)

    # Act
    exit_code = main([], tasks_file_path, progress_file_path)

    # Assert
    assert exit_code == 1
    assert "--pull-request" in capsys.readouterr().err
    assert progress_file_path.read_text(encoding="utf-8") == EMPTY_PROGRESS_TEXT


@pytest.mark.parametrize("pull_request_number", ["12", "9999"])
def test_check_returns_0_when_file_is_equal(
    tmp_path: Path, pull_request_number: str
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: the number in the file never decides about the result.
    progress_text = EXAMPLE_PROGRESS_TEXT.replace(
        "PR #12_", f"PR #{pull_request_number}_"
    )
    tasks_file_path, progress_file_path = _write_files(
        tmp_path, EXAMPLE_TASKS_TEXT, progress_text
    )

    # Act
    exit_code = main(["--check"], tasks_file_path, progress_file_path)

    # Assert
    assert exit_code == 0
    assert progress_file_path.read_text(encoding="utf-8") == progress_text


@pytest.mark.parametrize(
    "progress_text",
    [
        pytest.param(
            EXAMPLE_PROGRESS_TEXT.replace("| ₃ |", "| 🟧 ₃ |"), id="changed cell"
        ),
        pytest.param(EMPTY_PROGRESS_TEXT, id="empty block"),
    ],
)
def test_check_returns_1_and_writes_nothing_when_file_differs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], progress_text: str
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_file_path, progress_file_path = _write_files(
        tmp_path, EXAMPLE_TASKS_TEXT, progress_text
    )

    # Act
    exit_code = main(["--check"], tasks_file_path, progress_file_path)

    # Assert: the message names the command that repairs the file.
    assert exit_code == 1
    assert (
        "uv run python scripts/update_task_progress.py --pull-request <number>"
        in capsys.readouterr().err
    )
    assert progress_file_path.read_text(encoding="utf-8") == progress_text


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(["--pull-request", "0"], id="zero"),
        pytest.param(["--pull-request", "abc"], id="not a number"),
        pytest.param(["--check", "--pull-request", "12"], id="both options"),
    ],
)
def test_main_stops_with_exit_code_2_when_options_are_wrong(
    tmp_path: Path, arguments: list[str]
) -> None:
    allure.dynamic.story(STORY)

    # Arrange
    tasks_file_path, progress_file_path = _write_files(tmp_path, EXAMPLE_TASKS_TEXT)

    # Act
    with pytest.raises(SystemExit) as system_exit:
        main(arguments, tasks_file_path, progress_file_path)

    # Assert
    assert system_exit.value.code == 2
    assert progress_file_path.read_text(encoding="utf-8") == EMPTY_PROGRESS_TEXT


def test_read_tasks_finds_the_part_of_every_id_in_current_tasks_file() -> None:
    allure.dynamic.story(STORY)

    # Arrange: find each title with its next line in a second, simple way.
    # No number is typed here, so the test stays right when a task changes.
    tasks_text = DEFAULT_TASKS_FILE_PATH.read_text(encoding="utf-8")
    part_by_number = {
        int(number): part
        for number, part in re.findall(
            r"^- \[.\] \*\*T-(\d+)\*\*.*\n  - Part: (frontend|backend|other)$",
            tasks_text,
            flags=re.MULTILINE,
        )
    }

    # Act
    tasks = read_tasks(tasks_text)

    # Assert: every title line has its part.
    assert len(part_by_number) == tasks_text.count("\n- [") > 0
    assert {task.number: task.part.value for task in tasks} == part_by_number


def test_main_shows_the_counts_of_the_current_tasks_file(tmp_path: Path) -> None:
    allure.dynamic.story(STORY)

    # Arrange: count the titles of the real file in a second, simple way.
    tasks_text = DEFAULT_TASKS_FILE_PATH.read_text(encoding="utf-8")
    done_count = tasks_text.count("\n- [x] **T-")
    open_count = tasks_text.count("\n- [ ] **T-")

    # Act
    progress_text = _build_progress_text(tmp_path, tasks_text)

    # Assert: the first line, and one cell for each task that counts.
    assert (
        f"**{done_count} / {done_count + open_count} done · {open_count} open · "
        in progress_text
    )
    grid_text = "\n".join(_get_grid_rows(progress_text))
    assert len(re.findall("[₀-₉]+", grid_text)) == done_count + open_count

    # Assert: each part has its counts and its done squares.
    for part, label, square in [
        ("frontend", "🟦 Frontend", "🟦"),
        ("backend", "🟧 Backend", "🟧"),
        ("other", "⬜ Other", "⬜"),
    ]:
        statuses = re.findall(
            rf"^- \[([ x])\] .*\n  - Part: {part}$", tasks_text, flags=re.MULTILINE
        )
        part_row = _get_progress_row(progress_text, label)
        assert f"| **{statuses.count('x')}** · " in part_row
        assert f"| **{statuses.count(' ')}** · " in part_row
        assert part_row.endswith(f"| {len(statuses)} |")
        assert grid_text.count(square) == statuses.count("x")


def test_default_paths_name_the_files_in_docs() -> None:
    allure.dynamic.story(STORY)

    # Assert
    assert DEFAULT_TASKS_FILE_PATH.parts[-2:] == ("docs", "TASKS.md")
    assert DEFAULT_PROGRESS_FILE_PATH.parts[-2:] == ("docs", "TASK.md")


def test_script_shows_its_help_when_started_as_a_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(STORY)

    # Arrange: the same as `python scripts/update_task_progress.py --help`.
    script_path = Path(__file__).parents[3] / "scripts" / "update_task_progress.py"
    monkeypatch.setattr(sys, "argv", [str(script_path), "--help"])

    # Act
    with pytest.raises(SystemExit) as system_exit:
        runpy.run_path(str(script_path), run_name="__main__")

    # Assert
    assert system_exit.value.code == 0
    assert "--pull-request" in capsys.readouterr().out
