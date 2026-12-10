"""Unit tests for the fake authentication adapter in `fake.py`.

The fake stands in for Supabase Auth in every test (ARCHITECTURE §8). These
tests prove that it behaves like the interface in `base.py` says, so tests of
services can trust it. Each test calls the fake through a variable typed as
`AuthenticationAdapter`, so mypy also checks that the fake fits the interface.
"""

from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr

from app.integrations.authentication.base import (
    AuthenticationAdapter,
    AuthenticationAdapterError,
    AuthenticationServiceUnavailableError,
    AuthenticationUserNotFoundError,
    EmailAlreadyRegisteredError,
    PasswordRejectedError,
    SessionRevocationScope,
    VerificationCodeInvalidError,
)
from app.integrations.authentication.fake import (
    FakeAuthenticationAdapter,
    FakeAuthenticationUser,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
INTERFACE_STORY = "ARCHITECTURE §8"
SIGNUP_CODE_STORY = "MEMORY D-173"
SESSION_STORY = "SECURITY §4.2"
ERROR_STORY = "RULES §7"

# Invented test values (RULES §10.2).
EMAIL = "test.user@example.com"
OTHER_EMAIL = "other.test.user@example.com"
PASSWORD = SecretStr("a-long-test-passphrase-2026")
NEW_PASSWORD = SecretStr("another-long-test-passphrase-2026")
ACCESS_TOKEN = SecretStr("test-access-token")
FIRST_CODE = "000001"
WRONG_CODE = "999999"

# One call of each adapter method. Every call works for the user `user_id`,
# who exists and has the valid code FIRST_CODE. So when a call fails, only
# the reason that a test sets up (unknown user, service down) can be the cause.
METHOD_CALLS: dict[str, Callable[[AuthenticationAdapter, UUID], Awaitable[object]]] = {
    "create_unconfirmed_user": lambda adapter, user_id: adapter.create_unconfirmed_user(
        OTHER_EMAIL, PASSWORD
    ),
    "verify_signup_code": lambda adapter, user_id: adapter.verify_signup_code(
        EMAIL, FIRST_CODE
    ),
    "resend_signup_code": lambda adapter, user_id: adapter.resend_signup_code(EMAIL),
    "send_password_reset_email": lambda adapter, user_id: (
        adapter.send_password_reset_email(EMAIL)
    ),
    "set_user_password": lambda adapter, user_id: adapter.set_user_password(
        user_id, NEW_PASSWORD
    ),
    "disable_user": lambda adapter, user_id: adapter.disable_user(user_id),
    "enable_user": lambda adapter, user_id: adapter.enable_user(user_id),
    "revoke_sessions": lambda adapter, user_id: adapter.revoke_sessions(
        ACCESS_TOKEN, SessionRevocationScope.ALL_SESSIONS
    ),
}

# The methods that take a user id.
USER_ID_METHOD_NAMES = ["set_user_password", "disable_user", "enable_user"]


def _create_adapter() -> tuple[AuthenticationAdapter, FakeAuthenticationAdapter]:
    # The same fake twice: once typed as the interface (for the calls), once
    # as the fake (to read what it stored).
    fake = FakeAuthenticationAdapter()
    return fake, fake


def test_fake_authentication_adapter_matches_interface_when_built() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    fake = FakeAuthenticationAdapter()

    # Act
    matches_interface = isinstance(fake, AuthenticationAdapter)

    # Assert
    assert matches_interface is True


async def test_create_unconfirmed_user_returns_stored_user_id_when_email_is_new() -> (
    None
):
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()

    # Act
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Assert
    assert user_id in fake.users


async def test_create_unconfirmed_user_stores_unconfirmed_user_when_email_is_new() -> (
    None
):
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()

    # Act
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Assert
    assert fake.users[user_id] == FakeAuthenticationUser(
        email=EMAIL,
        password=PASSWORD,
        is_email_confirmed=False,
        is_enabled=True,
    )


async def test_create_unconfirmed_user_sends_signup_code_when_email_is_new() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, fake = _create_adapter()

    # Act
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Assert
    assert fake.sent_signup_codes == {EMAIL: FIRST_CODE}


async def test_create_unconfirmed_user_raises_error_when_email_is_registered() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, _fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act and assert
    with pytest.raises(EmailAlreadyRegisteredError):
        await adapter.create_unconfirmed_user(EMAIL, NEW_PASSWORD)


async def test_create_unconfirmed_user_raises_error_when_password_is_rejected() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    fake.rejected_passwords.add(PASSWORD.get_secret_value())

    # Act and assert
    with pytest.raises(PasswordRejectedError):
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)


async def test_verify_signup_code_confirms_email_when_code_is_right() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act
    await adapter.verify_signup_code(EMAIL, FIRST_CODE)

    # Assert
    assert fake.users[user_id].is_email_confirmed is True


async def test_verify_signup_code_ends_code_check_session_when_code_is_right() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act
    await adapter.verify_signup_code(EMAIL, FIRST_CODE)

    # Assert
    assert fake.ended_signup_code_sessions == [EMAIL]


async def test_verify_signup_code_raises_invalid_code_error_when_code_is_wrong() -> (
    None
):
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, _fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act and assert
    with pytest.raises(VerificationCodeInvalidError):
        await adapter.verify_signup_code(EMAIL, WRONG_CODE)


async def test_verify_signup_code_raises_invalid_code_error_when_code_was_used() -> (
    None
):
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, _fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    await adapter.verify_signup_code(EMAIL, FIRST_CODE)

    # Act and assert
    with pytest.raises(VerificationCodeInvalidError):
        await adapter.verify_signup_code(EMAIL, FIRST_CODE)


async def test_verify_signup_code_raises_invalid_code_error_when_code_is_expired() -> (
    None
):
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    fake.expire_signup_code(EMAIL)

    # Act and assert
    with pytest.raises(VerificationCodeInvalidError):
        await adapter.verify_signup_code(EMAIL, FIRST_CODE)


async def test_verify_signup_code_raises_invalid_code_error_when_email_is_unknown() -> (
    None
):
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, _fake = _create_adapter()

    # Act and assert
    with pytest.raises(VerificationCodeInvalidError):
        await adapter.verify_signup_code(EMAIL, FIRST_CODE)


async def test_verify_signup_code_hides_email_and_code_when_code_is_wrong() -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    adapter, _fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act
    with pytest.raises(VerificationCodeInvalidError) as error_information:
        await adapter.verify_signup_code(EMAIL, WRONG_CODE)

    # Assert
    error_message = str(error_information.value)
    assert EMAIL not in error_message
    assert WRONG_CODE not in error_message


async def test_resend_signup_code_makes_old_code_invalid_when_user_is_unconfirmed() -> (
    None
):
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, _fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    await adapter.resend_signup_code(EMAIL)

    # Act and assert
    with pytest.raises(VerificationCodeInvalidError):
        await adapter.verify_signup_code(EMAIL, FIRST_CODE)


async def test_resend_signup_code_sends_working_code_when_user_is_unconfirmed() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    await adapter.resend_signup_code(EMAIL)
    new_code = fake.sent_signup_codes[EMAIL]

    # Act
    await adapter.verify_signup_code(EMAIL, new_code)

    # Assert
    assert fake.users[user_id].is_email_confirmed is True


async def test_resend_signup_code_sends_nothing_when_email_is_confirmed() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    await adapter.verify_signup_code(EMAIL, FIRST_CODE)

    # Act
    await adapter.resend_signup_code(EMAIL)

    # Assert
    assert fake.sent_signup_codes == {}


async def test_resend_signup_code_sends_nothing_when_email_is_unknown() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    adapter, fake = _create_adapter()

    # Act
    await adapter.resend_signup_code(EMAIL)

    # Assert
    assert fake.sent_signup_codes == {}


async def test_send_password_reset_email_records_email_when_user_exists() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act
    await adapter.send_password_reset_email(EMAIL)

    # Assert
    assert fake.sent_password_reset_emails == [EMAIL]


async def test_send_password_reset_email_sends_nothing_when_email_is_unknown() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()

    # Act
    await adapter.send_password_reset_email(EMAIL)

    # Assert
    assert fake.sent_password_reset_emails == []


async def test_send_password_reset_email_records_email_when_two_users_exist() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange: the other user is stored first, so the search must skip it.
    adapter, fake = _create_adapter()
    await adapter.create_unconfirmed_user(OTHER_EMAIL, PASSWORD)
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act
    await adapter.send_password_reset_email(EMAIL)

    # Assert
    assert fake.sent_password_reset_emails == [EMAIL]


async def test_set_user_password_replaces_password_when_user_exists() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act
    await adapter.set_user_password(user_id, NEW_PASSWORD)

    # Assert
    assert fake.users[user_id].password == NEW_PASSWORD


async def test_set_user_password_raises_error_when_password_is_rejected() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    fake.rejected_passwords.add(NEW_PASSWORD.get_secret_value())

    # Act and assert
    with pytest.raises(PasswordRejectedError):
        await adapter.set_user_password(user_id, NEW_PASSWORD)


async def test_disable_user_marks_user_disabled_when_user_exists() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Act
    await adapter.disable_user(user_id)

    # Assert
    assert fake.users[user_id].is_enabled is False


async def test_enable_user_marks_user_enabled_when_user_was_disabled() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter, fake = _create_adapter()
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    await adapter.disable_user(user_id)

    # Act
    await adapter.enable_user(user_id)

    # Assert
    assert fake.users[user_id].is_enabled is True


@pytest.mark.parametrize("method_name", USER_ID_METHOD_NAMES)
async def test_user_id_method_raises_user_not_found_error_when_user_is_unknown(
    method_name: str,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    adapter, _fake = _create_adapter()

    # Act: catch every adapter error, so a wrong error type fails on the assert.
    with pytest.raises(AuthenticationAdapterError) as error_information:
        await METHOD_CALLS[method_name](adapter, uuid4())

    # Assert
    assert type(error_information.value) is AuthenticationUserNotFoundError


@pytest.mark.parametrize("scope", list(SessionRevocationScope))
async def test_revoke_sessions_records_token_and_scope_when_called(
    scope: SessionRevocationScope,
) -> None:
    allure.dynamic.story(SESSION_STORY)

    # Arrange
    adapter, fake = _create_adapter()

    # Act
    await adapter.revoke_sessions(ACCESS_TOKEN, scope)

    # Assert
    assert fake.revoked_sessions == [(ACCESS_TOKEN.get_secret_value(), scope)]


@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_every_method_raises_unavailable_error_when_service_is_unavailable(
    method_name: str,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: a user with a valid code, so every call would work.
    adapter, fake = _create_adapter()
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)
    fake.is_unavailable = True

    # Act and assert
    with pytest.raises(AuthenticationServiceUnavailableError):
        await METHOD_CALLS[method_name](adapter, user_id)


@pytest.mark.parametrize(
    "error_class",
    [
        AuthenticationServiceUnavailableError,
        VerificationCodeInvalidError,
        PasswordRejectedError,
        EmailAlreadyRegisteredError,
        AuthenticationUserNotFoundError,
    ],
)
def test_every_adapter_error_is_authentication_adapter_error_when_raised(
    error_class: type[Exception],
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: nothing to set up; the class is the input.

    # Act
    is_adapter_error = issubclass(error_class, AuthenticationAdapterError)

    # Assert
    assert is_adapter_error is True
