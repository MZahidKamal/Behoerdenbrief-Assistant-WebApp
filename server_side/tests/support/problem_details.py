"""Helpers that read a Problem Details answer in API tests.

They use `.get(...)`, so a missing key fails on the test's own assert.
"""

import httpx


def read_problem_code(response: httpx.Response) -> object:
    """Return the `code` of a Problem Details answer, or `None`.

    Args:
        response: The answer of the app.

    Returns:
        The value of `code`, or `None` when it is missing.
    """
    return response.json().get("code")


def read_field_errors(response: httpx.Response) -> list[tuple[object, object]]:
    """Return each field error of a `422` answer as `(pointer, code)`, in order.

    Args:
        response: The answer of the app.

    Returns:
        The field errors. The test fails when `errors` is not a list.
    """
    errors = response.json().get("errors")
    assert isinstance(errors, list)
    return [(error.get("pointer"), error.get("code")) for error in errors]
