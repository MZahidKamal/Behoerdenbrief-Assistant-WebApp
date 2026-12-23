"""Unit tests: which errors of the app count as temporary."""

import allure
import pytest

from app.core.database import DatabaseUnavailableError
from app.core.exceptions import AppException, TemporaryError
from app.integrations.authentication.base import (
    AuthenticationServiceUnavailableError,
    EmailAlreadyRegisteredError,
    PasswordRejectedError,
    VerificationCodeInvalidError,
)

pytestmark = [allure.feature("server")]

TEMPORARY_ERROR_STORY = "RULES §7"


@pytest.mark.parametrize(
    "error_type", [AuthenticationServiceUnavailableError, DatabaseUnavailableError]
)
def test_unreachable_service_is_temporary_and_no_api_answer(
    error_type: type[Exception],
) -> None:
    allure.dynamic.story(TEMPORARY_ERROR_STORY)

    # Assert: the services turn it into an API answer themselves, as before.
    assert issubclass(error_type, TemporaryError)
    assert not issubclass(error_type, AppException)


@pytest.mark.parametrize(
    "error_type",
    [EmailAlreadyRegisteredError, PasswordRejectedError, VerificationCodeInvalidError],
)
def test_refusal_of_a_service_is_not_temporary(error_type: type[Exception]) -> None:
    allure.dynamic.story(TEMPORARY_ERROR_STORY)

    # Assert: the same call would be refused again.
    assert not issubclass(error_type, TemporaryError)
