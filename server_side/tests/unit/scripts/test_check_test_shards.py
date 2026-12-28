"""Unit tests for the check of the test shards in `scripts/check_test_shards.py`."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import allure
import pytest

from scripts.check_test_shards import (
    ShardResult,
    find_problems,
    hash_test_ids,
    main,
    write_shard_result,
)

pytestmark = [allure.feature("server")]

PIPELINE_STORY = "ARCHITECTURE §13.3"

ALL_TEST_IDS = ["a.py::test_1", "a.py::test_2", "b.py::test_1", "c.py::test_1"]


def _build_results() -> list[ShardResult]:
    # Three good shards; the last one has a skipped test.
    return [
        ShardResult(
            shard_number=number,
            shard_total=3,
            collected_count=len(ALL_TEST_IDS),
            collected_ids_hash=hash_test_ids(ALL_TEST_IDS),
            own_test_ids=own_test_ids,
            passed_count=passed_count,
            skipped_count=skipped_count,
        )
        for number, own_test_ids, passed_count, skipped_count in [
            (1, ALL_TEST_IDS[:2], 2, 0),
            (2, ALL_TEST_IDS[2:3], 1, 0),
            (3, ALL_TEST_IDS[3:], 0, 1),
        ]
    ]


def _write_results(folder: Path, results: list[ShardResult]) -> None:
    for result in results:
        write_shard_result(folder, result)


def test_hash_is_the_sha_256_of_the_sorted_ids() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    expected_hash = hashlib.sha256(b"a\nb").hexdigest()

    assert hash_test_ids(["b", "a"]) == expected_hash
    assert hash_test_ids(["a", "b"]) == expected_hash


def test_find_problems_returns_nothing_when_every_test_has_run() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    assert find_problems(_build_results()) == []


def test_find_problems_reports_when_there_is_no_file() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    assert find_problems([]) == ["There is no result file of any shard."]


@pytest.mark.parametrize("missing_index", [0, 1, 2])
def test_find_problems_reports_a_missing_shard(missing_index: int) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    results = _build_results()
    del results[missing_index]
    numbers = [result.shard_number for result in results]

    # Act
    problems = find_problems(results)

    # Assert
    assert (
        "There must be a file for each of the 3 shards, "
        f"but there are files for {numbers}."
    ) in problems


def test_find_problems_reports_a_missing_shard_without_tests() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange: the two files hold all tests, but a third shard never ended.
    first, second, third = _build_results()
    second = replace(second, own_test_ids=ALL_TEST_IDS[2:], passed_count=2)

    # Act
    problems = find_problems([first, second])

    # Assert
    assert problems == [
        "There must be a file for each of the 3 shards, but there are files for [1, 2]."
    ]


def test_find_problems_reports_different_totals() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    first, second, third = _build_results()

    # Act
    problems = find_problems([first, second, replace(third, shard_total=4)])

    # Assert
    assert problems == ["The shards name different totals: [3, 4]."]


def test_find_problems_reports_different_collected_numbers() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    first, second, third = _build_results()

    # Act
    problems = find_problems([first, second, replace(third, collected_count=5)])

    # Assert
    assert "The shards collected different numbers: [4, 5]." in problems


def test_find_problems_reports_different_collected_tests() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange: the same number, but shard 2 has seen another test.
    first, second, third = _build_results()
    other_hash = hash_test_ids([*ALL_TEST_IDS[:3], "d.py::test_1"])

    # Act
    problems = find_problems(
        [first, replace(second, collected_ids_hash=other_hash), third]
    )

    # Assert
    assert "The shards collected different tests." in problems


def test_find_problems_reports_a_test_in_two_shards() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange: shard 2 has run the tests of shard 1 too.
    first, second, third = _build_results()
    second = replace(second, own_test_ids=ALL_TEST_IDS[:3], passed_count=3)

    # Act
    problems = find_problems([first, second, third])

    # Assert
    assert problems == [
        "2 tests are in more than one shard: a.py::test_1, a.py::test_2."
    ]


def test_find_problems_reports_a_test_in_no_shard() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange: all shards are green, but nobody has run `a.py::test_2`.
    first, second, third = _build_results()
    first = replace(first, own_test_ids=ALL_TEST_IDS[:1], passed_count=1)

    # Act
    problems = find_problems([first, second, third])

    # Assert: every shard knows that a test is missing.
    assert problems == [
        "All shards together have 3 tests, but not the same ones as the 4 that "
        f"shard {number} collected."
        for number in (1, 2, 3)
    ]


def test_find_problems_reports_an_exchanged_test_id() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange: the number is right, but one id is not from the list.
    first, second, third = _build_results()

    # Act
    problems = find_problems(
        [first, replace(second, own_test_ids=["b.py::test_other"]), third]
    )

    # Assert
    assert len(problems) == 3
    assert problems[0] == (
        "All shards together have 4 tests, but not the same ones as the 4 that "
        "shard 1 collected."
    )


def test_find_problems_reports_an_empty_shard() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange: shard 1 has run all tests, so no test is missing.
    first, second, third = _build_results()
    first = replace(first, own_test_ids=[*ALL_TEST_IDS[:2], *ALL_TEST_IDS[3:]])
    first = replace(first, passed_count=3)
    third = replace(third, own_test_ids=[], skipped_count=0)

    # Act
    problems = find_problems([first, second, third])

    # Assert
    assert problems == ["Shard 3 has no tests."]


def test_find_problems_reports_a_test_that_did_not_pass() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    first, second, third = _build_results()

    # Act
    problems = find_problems([replace(first, passed_count=1), second, third])

    # Assert
    assert problems == ["Shard 1 has 2 tests, but 1 passed and 0 were skipped."]


def test_main_prints_the_total_when_every_test_has_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _write_results(tmp_path, _build_results())

    # Act
    exit_code = main([str(tmp_path)])

    # Assert
    assert exit_code == 0
    assert capsys.readouterr().out.splitlines() == [
        "Shard 1/3: 2 of 4 tests, 2 passed, 0 skipped",
        "Shard 2/3: 1 of 4 tests, 1 passed, 0 skipped",
        "Shard 3/3: 1 of 4 tests, 0 passed, 1 skipped",
        "All 4 tests have run: 3 passed, 1 skipped",
    ]


def test_main_fails_and_prints_no_total_when_a_file_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _write_results(tmp_path, _build_results()[:2])

    # Act
    exit_code = main([str(tmp_path)])

    # Assert
    assert exit_code == 1
    output = capsys.readouterr()
    assert "have run" not in output.out
    assert "but there are files for [1, 2]." in output.err


def test_main_fails_when_the_folder_does_not_exist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    assert main([str(tmp_path / "missing")]) == 1
    assert "There is no result file of any shard." in capsys.readouterr().err


@pytest.mark.parametrize(
    "content",
    ["", "{", "[]", "{}", json.dumps({"shard_number": 3})],
    ids=["empty", "broken", "list", "no_field", "one_field"],
)
def test_main_fails_when_a_file_cannot_be_read(
    content: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _write_results(tmp_path, _build_results())
    (tmp_path / "shard-3.json").write_text(content, encoding="utf-8")

    # Act
    exit_code = main([str(tmp_path)])

    # Assert
    assert exit_code == 1
    assert capsys.readouterr().err.strip() == "shard-3.json cannot be read."
