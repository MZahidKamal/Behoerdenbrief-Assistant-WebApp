"""Finds test parameters that the Allure report cannot store (RULES §10.3)."""

from collections.abc import Iterable, Mapping
from dataclasses import fields, is_dataclass

import pytest


def refuse_parameters_that_the_report_cannot_store(
    items: Iterable[pytest.Item],
) -> None:
    """Stop the test run when a parameter holds a text that is no UTF-8.

    Allure writes every parameter into a file. Half of a surrogate pair cannot
    be written, and then pytest stops in the middle of the run. That happens
    only with `--alluredir`, so a run without it would not show the mistake.

    Args:
        items: The collected tests.

    Raises:
        pytest.UsageError: With the names of the tests, never with the value.
    """
    messages = [
        f"{item.nodeid}: the parameter `{name}` holds a character that cannot be "
        "written as UTF-8. Put the value inside the test, because the Allure "
        "report cannot store it (RULES §10.3)."
        for item in items
        for name, value in _read_parameters(item).items()
        if _holds_text_that_is_no_utf_8(value)
    ]
    if messages:
        raise pytest.UsageError(*messages)


def _read_parameters(item: pytest.Item) -> Mapping[str, object]:
    # Only a test with parameters has a `callspec`.
    call_specification = getattr(item, "callspec", None)
    return {} if call_specification is None else call_specification.params


def _holds_text_that_is_no_utf_8(value: object) -> bool:
    parts: Iterable[object]
    match value:
        case str():
            try:
                value.encode()
            except UnicodeEncodeError:
                return True
            return False
        case Mapping():
            parts = (*value.keys(), *value.values())
        case list() | tuple() | set() | frozenset():
            parts = value
        case _ if is_dataclass(value):
            parts = [getattr(value, field.name, None) for field in fields(value)]
        case _:
            return False
    return any(_holds_text_that_is_no_utf_8(part) for part in parts)
