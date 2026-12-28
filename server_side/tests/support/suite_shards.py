"""pytest plugin: runs one part (shard) of the test suite (ARCHITECTURE §13.3).

`pytest --shard 2/3` collects all tests and then keeps only its own files. The
CI starts every shard at the same time, each with its own database. No shard
knows the others, so all of them must calculate the same split: from the
collected tests alone, without chance and without a stored list of times.
Without `--shard`, nothing changes.
"""

import argparse
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from scripts.check_test_shards import ShardResult, hash_test_ids, write_shard_result

# Every fixture for the TestDB or the test Redis asks for one of these two
# (`tests/conftest.py`). pytest lists them for a test also when it uses them
# only through another fixture.
SERVICE_FIXTURES = frozenset({"test_database_url", "test_redis_url"})

# Measured on 2026-12-28 in one local run with coverage: the 3,198 tests with a
# service took 155 ms on average, the 6,477 others 17 ms. A single file can be
# much slower than its weight; then the shards are less equal, but complete.
SERVICE_TEST_WEIGHT = 9
OTHER_TEST_WEIGHT = 1


@dataclass(frozen=True)
class Shard:
    """One part of the test suite.

    Attributes:
        number: Which part, from 1 on.
        total: How many parts there are.
    """

    number: int
    total: int


def parse_shard(text: str) -> Shard:
    """Read the value of `--shard`.

    Args:
        text: The number and the total, for example `2/3`.

    Returns:
        The shard.

    Raises:
        argparse.ArgumentTypeError: The value is wrong. pytest then stops with
            this message before it collects a test.
    """
    match = re.fullmatch(r"([0-9]+)/([0-9]+)", text)
    if match is not None:
        shard = Shard(number=int(match[1]), total=int(match[2]))
        if 1 <= shard.number <= shard.total:
            return shard
    raise argparse.ArgumentTypeError(
        f"{text!r} is no shard. Write the number and the total, from 1/3 to 3/3 "
        "for three shards."
    )


def assign_files_to_shards(
    file_weights: Mapping[str, int], shard_total: int
) -> dict[str, int]:
    """Give every test file to one shard, so that all shards take equally long.

    The heaviest file comes first, and each file goes to the shard with the
    least weight so far. Equal weights are sorted by the file name, and of two
    equal shards the first one gets the file, so the result is always the same.

    Args:
        file_weights: The weight of each file.
        shard_total: How many shards there are.

    Returns:
        The number of the shard for each file, from 1 on.
    """
    shard_weights = [0] * shard_total
    shard_numbers = {}
    for file_name, weight in sorted(
        file_weights.items(), key=lambda entry: (-entry[1], entry[0])
    ):
        lightest_index = shard_weights.index(min(shard_weights))
        shard_weights[lightest_index] += weight
        shard_numbers[file_name] = lightest_index + 1
    return shard_numbers


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the two options of this plugin.

    Args:
        parser: Reads the command line of pytest.
    """
    group = parser.getgroup("shards", "run one part of the test suite")
    group.addoption(
        "--shard",
        type=parse_shard,
        metavar="NUMBER/TOTAL",
        help="run only the test files of this shard, for example 2/3",
    )
    group.addoption(
        "--shard-result-folder",
        type=Path,
        metavar="FOLDER",
        help="write the result file for scripts/check_test_shards.py into this folder",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Turn the split on when the run has the option `--shard`.

    Args:
        config: The configuration of the run.

    Raises:
        pytest.UsageError: There is a folder for the result, but no shard.
    """
    shard: Shard | None = config.getoption("--shard")
    result_folder: Path | None = config.getoption("--shard-result-folder")
    if shard is not None:
        config.pluginmanager.register(ShardRun(shard, result_folder))
    elif result_folder is not None:
        raise pytest.UsageError("--shard-result-folder needs --shard.")


class ShardRun:
    """Keeps the tests of one shard and writes down what happened to them.

    Args:
        shard: The shard of this run.
        result_folder: Where the result file goes; `None` writes no file.
    """

    def __init__(self, shard: Shard, result_folder: Path | None) -> None:
        self._shard = shard
        self._result_folder = result_folder
        self._collected_ids: list[str] = []
        self._own_ids: list[str] = []
        self._outcomes: dict[str, str] = {}

    # First of all plugins: when another option such as `-k` removes tests
    # later, they stay in the list, and the missing results are found.
    @pytest.hookimpl(tryfirst=True)
    def pytest_collection_modifyitems(
        self, config: pytest.Config, items: list[pytest.Item]
    ) -> None:
        """Keep only the tests of this shard.

        Args:
            config: The configuration of the run.
            items: All collected tests. The list is changed in place.
        """
        file_weights: Counter[str] = Counter()
        for item in items:
            file_weights[_read_file_name(item)] += _weigh_test(item)
        shard_numbers = assign_files_to_shards(file_weights, self._shard.total)

        # A file stays in one shard, because its tests can share something.
        own_items: list[pytest.Item] = []
        other_items: list[pytest.Item] = []
        for item in items:
            is_own = shard_numbers[_read_file_name(item)] == self._shard.number
            (own_items if is_own else other_items).append(item)

        self._collected_ids = [item.nodeid for item in items]
        self._own_ids = [item.nodeid for item in own_items]
        config.hook.pytest_deselected(items=other_items)
        items[:] = own_items

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Note the outcome of a test.

        A test has up to three reports: setup, call and teardown. It passed
        only when its call passed and no part failed.

        Args:
            report: The report of one part.
        """
        if report.failed or report.skipped or report.when == "call":
            self._outcomes[report.nodeid] = report.outcome

    def pytest_sessionfinish(self) -> None:
        """Write the result file, also after failed tests."""
        if self._result_folder is None:
            return

        outcome_counts = Counter(self._outcomes.values())
        write_shard_result(
            self._result_folder,
            ShardResult(
                shard_number=self._shard.number,
                shard_total=self._shard.total,
                collected_count=len(self._collected_ids),
                collected_ids_hash=hash_test_ids(self._collected_ids),
                own_test_ids=self._own_ids,
                passed_count=outcome_counts["passed"],
                skipped_count=outcome_counts["skipped"],
            ),
        )


def _read_file_name(item: pytest.Item) -> str:
    # The id starts with the path and has `/` on every system.
    return item.nodeid.partition("::")[0]


def _weigh_test(item: pytest.Item) -> int:
    uses_service = SERVICE_FIXTURES.intersection(getattr(item, "fixturenames", ()))
    return SERVICE_TEST_WEIGHT if uses_service else OTHER_TEST_WEIGHT
