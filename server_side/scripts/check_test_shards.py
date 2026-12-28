"""Checks that the shards of the backend tests have run every test exactly once.

The CI runs the tests in several shards at the same time (ARCHITECTURE §13.3).
Each shard writes one result file. A green shard proves only its own tests, so
this script compares the files: a test that no shard has run makes it fail.

Run it in `server_side/`, with the folder that holds the result files:

    uv run python scripts/check_test_shards.py <folder>

The number of shards is not an argument: every file names it.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

# A long list of test ids hides the message, so only the first ones are shown.
MAX_SHOWN_TEST_IDS = 5


class ShardResultError(Exception):
    """A result file cannot be read."""


@dataclass(frozen=True)
class ShardResult:
    """What one shard knows after its run.

    Attributes:
        shard_number: The number of this shard, from 1 on.
        shard_total: How many shards there are.
        collected_count: How many tests pytest found, for all shards together.
        collected_ids_hash: The hash of the ids of all these tests.
        own_test_ids: The tests that this shard had to run.
        passed_count: How many of its own tests passed.
        skipped_count: How many of its own tests were skipped.
    """

    shard_number: int
    shard_total: int
    collected_count: int
    collected_ids_hash: str
    own_test_ids: list[str]
    passed_count: int
    skipped_count: int


def hash_test_ids(test_ids: Iterable[str]) -> str:
    """Build one short value for a list of tests, in any order.

    Args:
        test_ids: The ids as pytest writes them.

    Returns:
        The SHA-256 of the sorted ids, in hexadecimal digits.
    """
    return hashlib.sha256("\n".join(sorted(test_ids)).encode()).hexdigest()


def build_result_file_name(shard_number: int) -> str:
    """Name the result file of a shard.

    Args:
        shard_number: The number of the shard, from 1 on.

    Returns:
        The file name without a folder.
    """
    return f"shard-{shard_number}.json"


def write_shard_result(folder: Path, result: ShardResult) -> None:
    """Write the result file of one shard.

    Args:
        folder: Where the file goes. It is created when it does not exist.
        result: The result of the shard.
    """
    folder.mkdir(parents=True, exist_ok=True)
    file_path = folder / build_result_file_name(result.shard_number)
    file_path.write_text(json.dumps(asdict(result)), encoding="utf-8")


def read_shard_results(folder: Path) -> list[ShardResult]:
    """Read all result files of a folder.

    Args:
        folder: The folder with the files of all shards.

    Returns:
        One result per file, sorted by the file name.

    Raises:
        ShardResultError: A file is broken or has other fields.
    """
    results = []
    for file_path in sorted(folder.glob("shard-*.json")):
        try:
            content = json.loads(file_path.read_text(encoding="utf-8"))
            results.append(ShardResult(**content))
        except (ValueError, TypeError) as error:
            raise ShardResultError(f"{file_path.name} cannot be read.") from error
    return results


def find_problems(results: Sequence[ShardResult]) -> list[str]:
    """Find every reason why the shards together are not the whole test suite.

    Args:
        results: The results of all shards.

    Returns:
        One sentence per problem. An empty list means that every test has run.
    """
    if not results:
        return ["There is no result file of any shard."]

    problems = []

    # Every shard from 1 to the total has exactly one file.
    shard_totals = sorted({result.shard_total for result in results})
    shard_numbers = sorted(result.shard_number for result in results)
    if len(shard_totals) != 1:
        problems.append(f"The shards name different totals: {shard_totals}.")
    elif shard_numbers != list(range(1, shard_totals[0] + 1)):
        problems.append(
            f"There must be a file for each of the {shard_totals[0]} shards, "
            f"but there are files for {shard_numbers}."
        )

    # All shards must have seen the same tests. Otherwise each one has divided
    # another list, and a test can be in no shard.
    collected_counts = sorted({result.collected_count for result in results})
    if len(collected_counts) != 1:
        problems.append(f"The shards collected different numbers: {collected_counts}.")
    if len({result.collected_ids_hash for result in results}) != 1:
        problems.append("The shards collected different tests.")

    # No test runs twice, and none is missing. The hash shows which tests were
    # collected, so an exchanged id is found too.
    id_counts = Counter(
        test_id for result in results for test_id in result.own_test_ids
    )
    repeated_ids = sorted(test_id for test_id, count in id_counts.items() if count > 1)
    if repeated_ids:
        problems.append(
            f"{len(repeated_ids)} tests are in more than one shard: "
            f"{', '.join(repeated_ids[:MAX_SHOWN_TEST_IDS])}."
        )
    for result in results:
        if (len(id_counts), hash_test_ids(id_counts)) != (
            result.collected_count,
            result.collected_ids_hash,
        ):
            problems.append(
                f"All shards together have {len(id_counts)} tests, but not the same "
                f"ones as the {result.collected_count} that shard "
                f"{result.shard_number} collected."
            )

    # Every shard has work, and every one of its tests has a good end.
    for result in results:
        if not result.own_test_ids:
            problems.append(f"Shard {result.shard_number} has no tests.")
        if result.passed_count + result.skipped_count != len(result.own_test_ids):
            problems.append(
                f"Shard {result.shard_number} has {len(result.own_test_ids)} tests, "
                f"but {result.passed_count} passed and "
                f"{result.skipped_count} were skipped."
            )
    return problems


def main(arguments: Sequence[str] | None = None) -> int:
    """Check the result files and print the total.

    Args:
        arguments: The command-line arguments; `None` reads them from `sys.argv`.

    Returns:
        The exit code: 0 when every test has run exactly once, otherwise 1.
    """
    parser = argparse.ArgumentParser(
        description="Check that the test shards have run every test exactly once."
    )
    parser.add_argument("folder", type=Path, help="the folder with the result files")
    folder: Path = parser.parse_args(arguments).folder

    try:
        results = read_shard_results(folder)
    except ShardResultError as error:
        print(error, file=sys.stderr)
        return 1

    # The numbers are shown also when something is wrong; then they help most.
    for result in results:
        print(
            f"Shard {result.shard_number}/{result.shard_total}: "
            f"{len(result.own_test_ids)} of {result.collected_count} tests, "
            f"{result.passed_count} passed, {result.skipped_count} skipped"
        )

    problems = find_problems(results)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1

    passed_count = sum(result.passed_count for result in results)
    skipped_count = sum(result.skipped_count for result in results)
    print(
        f"All {results[0].collected_count} tests have run: "
        f"{passed_count} passed, {skipped_count} skipped"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
