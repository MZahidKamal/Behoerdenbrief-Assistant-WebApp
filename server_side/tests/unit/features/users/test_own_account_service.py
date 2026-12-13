"""Unit tests: the guard of the own account answer (T-091).

`require_account_value` stops `GET /me` when an identity value is missing.
The tests need no database (MEMORY D-197).
"""

import allure
import pytest

from app.features.users.service import require_account_value

pytestmark = [allure.feature("users")]

OWN_ACCOUNT_STORY = "API_DESIGN §4.3"


def test_require_account_value_raises_when_value_is_missing() -> None:
    allure.dynamic.story(OWN_ACCOUNT_STORY)

    # Act and Assert: the error names only the field, never a value.
    with pytest.raises(RuntimeError, match=r"^The account has no first_name\.$"):
        require_account_value(None, "first_name")
