"""Unit tests: a parameter that the Allure report cannot store stops the run.

Each test starts pytest on a small example file, with the hook of our own
`tests/conftest.py`.
"""

import allure
import pytest

pytest_plugins = ["pytester"]

pytestmark = [allure.feature("server")]

REPORT_STORY = "RULES §10.3"

EXAMPLE_CONFTEST = "from tests.conftest import pytest_collection_modifyitems"
EXAMPLE_TEST_FILE = """
from dataclasses import dataclass
import pytest

@dataclass
class Example:
    text: str

@pytest.mark.parametrize("value", [{value}])
def test_example(value):
    pass
"""


# The values are source code: here the broken character is only an escape.
@pytest.mark.parametrize(
    "value",
    [
        r'"a\ud800"',
        r'("a", ["\udfff"])',
        r'{"a": {"\ud800": 1}}',
        r'{"a": "\ud800"}',
        r'Example(text="\ud800")',
    ],
    ids=["text", "list_in_tuple", "key", "value", "dataclass"],
)
def test_run_stops_before_the_first_test_when_parameter_is_no_utf_8(
    value: str, pytester: pytest.Pytester
) -> None:
    allure.dynamic.story(REPORT_STORY)

    # Arrange
    pytester.makeconftest(EXAMPLE_CONFTEST)
    pytester.makepyfile(test_example=EXAMPLE_TEST_FILE.replace("{value}", value))

    # Act
    result = pytester.runpytest_inprocess("-p", "no:asyncio")

    # Assert
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "passed" not in result.stdout.str()
    message = result.stderr.str()
    assert "test_example.py::test_example[" in message
    assert "Put the value inside the test" in message
    assert "Allure report cannot store it" in message


def test_run_passes_when_every_parameter_is_utf_8(pytester: pytest.Pytester) -> None:
    allure.dynamic.story(REPORT_STORY)

    # Arrange: also bytes and a class, which hold no text.
    values = r'"ä€\ue000", ["ü"], {"a": None}, Example(text="b"), b"\xff", Example'
    pytester.makeconftest(EXAMPLE_CONFTEST)
    pytester.makepyfile(test_example=EXAMPLE_TEST_FILE.replace("{value}", values))

    # Act
    result = pytester.runpytest_inprocess("-p", "no:asyncio")

    # Assert
    result.assert_outcomes(passed=6)
