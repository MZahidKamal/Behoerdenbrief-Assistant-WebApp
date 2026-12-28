"""Unit tests: `pytest --shard` divides the test suite and loses no test.

Some tests start pytest on small example files, with the plugin that our own
`tests/conftest.py` names.
"""

import argparse
import random
from collections import Counter
from pathlib import Path

import allure
import pytest

from scripts.check_test_shards import find_problems, read_shard_results
from tests.support.suite_shards import Shard, assign_files_to_shards, parse_shard

pytest_plugins = ["pytester"]

pytestmark = [allure.feature("server")]

PIPELINE_STORY = "ARCHITECTURE §13.3"

EXAMPLE_CONFTEST = """
import pytest
from tests.conftest import pytest_plugins

@pytest.fixture
def test_database_url():
    return "invented"

@pytest.fixture
def database_session(test_database_url):
    return test_database_url
"""
SERVICE_TEST_FILE = "def test_service(database_session): pass"
OTHER_TEST_FILE = """
import pytest

@pytest.mark.parametrize("number", range(3))
def test_other(number): pass
"""


def _make_example_suite(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(EXAMPLE_CONFTEST)
    pytester.makepyfile(
        test_a=OTHER_TEST_FILE,
        test_b=OTHER_TEST_FILE,
        test_c=SERVICE_TEST_FILE,
        test_d=OTHER_TEST_FILE,
    )


def _run_example_suite(pytester: pytest.Pytester, *arguments: str) -> pytest.RunResult:
    return pytester.runpytest_inprocess("-p", "no:asyncio", *arguments)


@pytest.mark.parametrize(
    ("text", "shard"),
    [("1/1", Shard(1, 1)), ("2/3", Shard(2, 3)), ("12/12", Shard(12, 12))],
)
def test_parse_shard_returns_number_and_total(text: str, shard: Shard) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    assert parse_shard(text) == shard


@pytest.mark.parametrize(
    "text",
    ["", "x", "3", "0/3", "4/3", "0/0", "1/0", "-1/3", "1/3/3", " 1/3", "1/3\n", "²/3"],
)
def test_parse_shard_refuses_a_wrong_value(text: str) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    with pytest.raises(argparse.ArgumentTypeError, match="is no shard"):
        parse_shard(text)


@pytest.mark.parametrize("value", ["0/3", "4/3", "x"])
def test_run_stops_with_a_clear_message_when_shard_is_wrong(
    value: str, pytester: pytest.Pytester
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _make_example_suite(pytester)

    # Act
    result = _run_example_suite(pytester, "--shard", value)

    # Assert
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "passed" not in result.stdout.str()
    assert f"'{value}' is no shard. Write the number and" in result.stderr.str()


def test_run_stops_when_result_folder_has_no_shard(pytester: pytest.Pytester) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _make_example_suite(pytester)

    # Act
    result = _run_example_suite(pytester, "--shard-result-folder", "results")

    # Assert
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "--shard-result-folder needs --shard." in result.stderr.str()


def test_assign_files_gives_the_next_heaviest_file_to_the_lightest_shard() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    file_weights = {"a": 3, "b": 5, "c": 1, "d": 4, "e": 3}

    # b: 5 | d: 4 → a: 4 + 3 = 7 → e: 5 + 3 = 8 → c: 7 + 1
    assert assign_files_to_shards(file_weights, 2) == {
        "b": 1,
        "d": 2,
        "a": 2,
        "e": 1,
        "c": 2,
    }


def test_assign_files_sorts_by_name_when_weights_are_equal() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    file_weights = {"c": 1, "a": 1, "d": 1, "b": 1}

    assert assign_files_to_shards(file_weights, 3) == {"a": 1, "b": 2, "c": 3, "d": 1}


def test_assign_files_gives_every_file_once_for_random_weights() -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # The first rounds have no file, one file and so on; then any number.
    for seed in range(300):
        generator = random.Random(seed)  # noqa: S311  (only test data)
        file_count = seed if seed < 8 else generator.randrange(80)
        # Small numbers, so many weights are equal.
        entries = [
            (f"tests/test_{index}.py", generator.randint(1, 12))
            for index in range(file_count)
        ]
        shuffled_entries = generator.sample(entries, k=file_count)

        for shard_total in range(1, 7):
            shard_numbers = assign_files_to_shards(dict(entries), shard_total)

            # Every file is there, in one of the shards.
            assert sorted(shard_numbers) == sorted(name for name, _ in entries)
            assert set(shard_numbers.values()) <= set(range(1, shard_total + 1))
            # Another order of the files gives the same split.
            assert (
                assign_files_to_shards(dict(shuffled_entries), shard_total)
                == shard_numbers
            )
            # No shard is heavier than another one by more than one file.
            loads = Counter(dict.fromkeys(range(1, shard_total + 1), 0))
            for name, weight in entries:
                loads[shard_numbers[name]] += weight
            heaviest_file = max((weight for _, weight in entries), default=0)
            assert max(loads.values()) - min(loads.values()) <= heaviest_file


def test_shards_together_run_every_test_once(
    pytester: pytest.Pytester, tmp_path: Path
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _make_example_suite(pytester)

    # Act
    for shard in ("1/3", "2/3", "3/3"):
        result = _run_example_suite(
            pytester, f"--shard={shard}", f"--shard-result-folder={tmp_path}"
        )
        assert result.ret == pytest.ExitCode.OK

    # Assert: the test with the database is heavier than three others, also
    # when it asks for the database only through another fixture.
    results = read_shard_results(tmp_path)
    assert find_problems(results) == []
    assert [result.own_test_ids for result in results] == [
        ["test_c.py::test_service"],
        [f"test_a.py::test_other[{number}]" for number in range(3)]
        + [f"test_d.py::test_other[{number}]" for number in range(3)],
        [f"test_b.py::test_other[{number}]" for number in range(3)],
    ]
    assert [result.collected_count for result in results] == [10, 10, 10]


def test_run_without_shard_runs_every_test(pytester: pytest.Pytester) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _make_example_suite(pytester)

    # Act
    result = _run_example_suite(pytester)

    # Assert
    result.assert_outcomes(passed=10, deselected=0)


def test_run_with_shard_writes_no_file_without_a_folder(
    pytester: pytest.Pytester,
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _make_example_suite(pytester)

    # Act
    result = _run_example_suite(pytester, "--shard=1/3")

    # Assert
    result.assert_outcomes(passed=1, deselected=9)
    assert list(pytester.path.rglob("shard-*.json")) == []


def test_result_file_counts_only_tests_that_really_passed(
    pytester: pytest.Pytester, tmp_path: Path
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange: one good test, two skipped ones and three that fail in one part.
    pytester.makeconftest(EXAMPLE_CONFTEST)
    pytester.makepyfile(
        """
        import pytest

        @pytest.fixture
        def broken_setup():
            raise ValueError

        @pytest.fixture
        def broken_teardown():
            yield
            raise ValueError

        def test_good(): pass

        @pytest.mark.skip
        def test_skipped_before(): pass

        def test_skipped_inside(): pytest.skip()

        def test_failed(): assert False

        def test_failed_before(broken_setup): pass

        def test_failed_after(broken_teardown): pass
        """
    )

    # Act
    run = _run_example_suite(
        pytester, "--shard=1/1", f"--shard-result-folder={tmp_path}"
    )

    # Assert
    assert run.ret == pytest.ExitCode.TESTS_FAILED
    [result] = read_shard_results(tmp_path)
    assert len(result.own_test_ids) == 6
    assert (result.passed_count, result.skipped_count) == (1, 2)
    assert find_problems([result]) == [
        "Shard 1 has 6 tests, but 1 passed and 2 were skipped."
    ]


def test_result_file_shows_tests_that_another_option_removed(
    pytester: pytest.Pytester, tmp_path: Path
) -> None:
    allure.dynamic.story(PIPELINE_STORY)

    # Arrange
    _make_example_suite(pytester)

    # Act: `-k` leaves out the test with the database.
    run = _run_example_suite(
        pytester, "--shard=1/1", f"--shard-result-folder={tmp_path}", "-k", "other"
    )

    # Assert: the run itself is green, but the check finds the missing test.
    assert run.ret == pytest.ExitCode.OK
    assert find_problems(read_shard_results(tmp_path)) == [
        "Shard 1 has 10 tests, but 9 passed and 0 were skipped."
    ]
