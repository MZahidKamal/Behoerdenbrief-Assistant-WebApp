"""Unit tests for the Supabase authentication adapter in `supabase.py`.

No test uses the network. A fake transport answers each request from a queue,
in order, and records every request, so a test can check what the adapter
sent. The answers copy what the local Supabase sent in the T-082 probe:
status, `error_code` and keys.
"""

import json
import logging
from collections.abc import Awaitable, Callable
from uuid import UUID

import allure
import httpx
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
from app.integrations.authentication.supabase import SupabaseAuthenticationAdapter

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
INTERFACE_STORY = "ARCHITECTURE §8"
SIGNUP_CODE_STORY = "MEMORY D-173"
SESSION_STORY = "SECURITY §4.2"
KEY_HANDLING_STORY = "SECURITY §13"
ERROR_STORY = "RULES §7"
LOGGING_STORY = "RULES §8"

ADAPTER_LOGGER_NAME = "app.integrations.authentication.supabase"

# Invented test values (RULES §10.2). The URL ends with "/" like the setting.
SUPABASE_URL = "https://supabase.example.test/"
PUBLISHABLE_KEY = SecretStr("sb_publishable_invented_adapter_key")
SECRET_KEY = SecretStr("sb_secret_invented_adapter_key")
EMAIL = "test.user@example.com"
PASSWORD = SecretStr("a-long-test-passphrase-2026")
NEW_PASSWORD = SecretStr("another-long-test-passphrase-2026")
CODE = "482913"
USER_ID = UUID("5f0c8d2e-3b1a-4c6d-9e7f-1a2b3c4d5e6f")
ACCESS_TOKEN = SecretStr("invented-user-access-token")
SESSION_ACCESS_TOKEN = "invented-session-access-token"  # noqa: S105  (invented)
SESSION_REFRESH_TOKEN = "invented-session-refresh-token"  # noqa: S105  (invented)

# The full addresses the adapter must call. Written out, not built from the
# constants in `supabase.py`, so a wrong constant there fails a test here.
SIGNUP_URL = "https://supabase.example.test/auth/v1/signup"
VERIFY_URL = "https://supabase.example.test/auth/v1/verify"
RESEND_URL = "https://supabase.example.test/auth/v1/resend"
RECOVER_URL = "https://supabase.example.test/auth/v1/recover"
LOGOUT_URL = "https://supabase.example.test/auth/v1/logout"
ADMIN_USERS_URL = "https://supabase.example.test/auth/v1/admin/users"


class QueuedAnswers:
    """A fake Supabase: answers requests in order and records each request.

    Attributes:
        requests: Every request the adapter sent, in order.
    """

    def __init__(self, *answers: httpx.Response | httpx.HTTPError) -> None:
        self._answers = list(answers)
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Record the request and give the next answer, or raise the error."""
        self.requests.append(request)
        answer = self._answers.pop(0)
        if isinstance(answer, httpx.HTTPError):
            raise answer
        return answer


def _build_adapter(answers: QueuedAnswers) -> SupabaseAuthenticationAdapter:
    return SupabaseAuthenticationAdapter(
        supabase_url=SUPABASE_URL,
        publishable_key=PUBLISHABLE_KEY,
        secret_key=SECRET_KEY,
        http_transport=httpx.MockTransport(answers.handle_request),
    )


def _error_answer(status_code: int, error_code: str) -> httpx.Response:
    # The error form of Supabase Auth (T-082 probe).
    return httpx.Response(
        status_code,
        json={"code": status_code, "error_code": error_code, "msg": "Invented."},
    )


def _signup_answer() -> httpx.Response:
    return httpx.Response(
        200, json={"id": str(USER_ID), "identities": [{"identity_id": "invented"}]}
    )


def _verify_answer() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "access_token": SESSION_ACCESS_TOKEN,
            "refresh_token": SESSION_REFRESH_TOKEN,
            "token_type": "bearer",
            "user": {"id": str(USER_ID)},
        },
    )


def _empty_answer() -> httpx.Response:
    return httpx.Response(200, json={})


def _logout_answer() -> httpx.Response:
    return httpx.Response(204)


def _admin_answer() -> httpx.Response:
    return httpx.Response(200, json={"id": str(USER_ID)})


def _read_json(request: httpx.Request) -> object:
    return json.loads(request.content)


def _adapter_messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == ADAPTER_LOGGER_NAME and record.levelno == level
    ]


AdapterCall = Callable[[AuthenticationAdapter], Awaitable[object]]

# One call of each adapter method.
METHOD_CALLS: dict[str, AdapterCall] = {
    "create_unconfirmed_user": lambda adapter: adapter.create_unconfirmed_user(
        EMAIL, PASSWORD
    ),
    "verify_signup_code": lambda adapter: adapter.verify_signup_code(EMAIL, CODE),
    "resend_signup_code": lambda adapter: adapter.resend_signup_code(EMAIL),
    "send_password_reset_email": lambda adapter: adapter.send_password_reset_email(
        EMAIL
    ),
    "set_user_password": lambda adapter: adapter.set_user_password(
        USER_ID, NEW_PASSWORD
    ),
    "disable_user": lambda adapter: adapter.disable_user(USER_ID),
    "enable_user": lambda adapter: adapter.enable_user(USER_ID),
    "revoke_sessions": lambda adapter: adapter.revoke_sessions(
        ACCESS_TOKEN, SessionRevocationScope.ALL_SESSIONS
    ),
}

ADMIN_METHOD_NAMES = ["set_user_password", "disable_user", "enable_user"]

# Each public call with the answers it needs to finish without an error.
PUBLIC_METHOD_ANSWERS: dict[str, Callable[[], tuple[httpx.Response, ...]]] = {
    "create_unconfirmed_user": lambda: (_signup_answer(),),
    "verify_signup_code": lambda: (_verify_answer(), _logout_answer()),
    "resend_signup_code": lambda: (_empty_answer(),),
    "send_password_reset_email": lambda: (_empty_answer(),),
    "revoke_sessions": lambda: (_logout_answer(),),
}

NETWORK_ERRORS: dict[str, Callable[[], httpx.HTTPError]] = {
    "connect_error": lambda: httpx.ConnectError("Invented connection error."),
    "read_timeout": lambda: httpx.ReadTimeout("Invented timeout."),
}


async def test_create_user_sends_signup_with_publishable_key() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    answers = QueuedAnswers(_signup_answer())
    adapter: AuthenticationAdapter = _build_adapter(answers)

    # Act
    await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Assert: one POST to the sign-up path with the publishable key.
    [request] = answers.requests
    assert request.method == "POST"
    assert str(request.url) == SIGNUP_URL
    assert request.headers["apikey"] == PUBLISHABLE_KEY.get_secret_value()
    assert _read_json(request) == {
        "email": EMAIL,
        "password": PASSWORD.get_secret_value(),
    }


async def test_create_user_returns_the_new_user_id() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    adapter = _build_adapter(QueuedAnswers(_signup_answer()))

    # Act
    user_id = await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Assert: the id from the answer, so the `users` row gets the same id.
    assert user_id == USER_ID


async def test_create_user_with_empty_identities_raises_email_registered() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange: the answer has a valid id, so a missing check would return
    # normally. This answer was not seen locally (T-082 Change 1).
    hidden_user_answer = httpx.Response(
        200, json={"id": str(USER_ID), "identities": []}
    )
    adapter = _build_adapter(QueuedAnswers(hidden_user_answer))

    # Act and assert
    with pytest.raises(EmailAlreadyRegisteredError):
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)


@pytest.mark.parametrize("error_code", ["email_exists", "user_already_exists"])
async def test_create_user_with_exists_code_raises_email_registered(
    error_code: str,
) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange: probe P09 gave `422 user_already_exists`.
    adapter = _build_adapter(QueuedAnswers(_error_answer(422, error_code)))

    # Act and assert
    with pytest.raises(EmailAlreadyRegisteredError):
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)


async def test_create_user_with_weak_password_raises_password_rejected() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange: probe P03.
    adapter = _build_adapter(QueuedAnswers(_error_answer(422, "weak_password")))

    # Act and assert
    with pytest.raises(PasswordRejectedError):
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)


async def test_verify_code_sends_signup_type_with_email_and_code() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    answers = QueuedAnswers(_verify_answer(), _logout_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.verify_signup_code(EMAIL, CODE)

    # Assert: the first request is the code check of type `signup`.
    verify_request = answers.requests[0]
    assert str(verify_request.url) == VERIFY_URL
    assert _read_json(verify_request) == {
        "type": "signup",
        "email": EMAIL,
        "token": CODE,
    }


async def test_verify_code_ends_returned_session_with_local_logout() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    answers = QueuedAnswers(_verify_answer(), _logout_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.verify_signup_code(EMAIL, CODE)

    # Assert: a second request ends exactly the returned session.
    assert len(answers.requests) == 2
    logout_request = answers.requests[1]
    assert logout_request.method == "POST"
    assert str(logout_request.url) == f"{LOGOUT_URL}?scope=local"
    assert logout_request.headers["authorization"] == f"Bearer {SESSION_ACCESS_TOKEN}"


async def test_verify_code_with_otp_expired_raises_code_invalid() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange: probe P04 (wrong, used and expired codes all give this).
    answers = QueuedAnswers(_error_answer(403, "otp_expired"))
    adapter = _build_adapter(answers)

    # Act
    with pytest.raises(VerificationCodeInvalidError):
        await adapter.verify_signup_code(EMAIL, CODE)

    # Assert: no logout, because there is no session.
    assert len(answers.requests) == 1


async def test_verify_code_succeeds_and_warns_when_logout_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    caplog.set_level(logging.WARNING, logger=ADAPTER_LOGGER_NAME)
    answers = QueuedAnswers(_verify_answer(), _error_answer(500, "unexpected_failure"))
    adapter = _build_adapter(answers)

    # Act: no error, because the email is already confirmed (Q6).
    await adapter.verify_signup_code(EMAIL, CODE)

    # Assert: the line of this case, not only the general warning.
    assert (
        "The session of a signup code check could not be ended "
        "(AuthenticationServiceUnavailableError)"
    ) in _adapter_messages(caplog, logging.WARNING)


async def test_verify_code_never_logs_session_tokens(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange: the logout fails, so the adapter writes its warnings.
    caplog.set_level(logging.DEBUG, logger=ADAPTER_LOGGER_NAME)
    answers = QueuedAnswers(_verify_answer(), _error_answer(500, "unexpected_failure"))
    adapter = _build_adapter(answers)

    # Act
    await adapter.verify_signup_code(EMAIL, CODE)

    # Assert: no token, code or email in any text or argument of a log line.
    logged_text = caplog.text + "".join(str(record.args) for record in caplog.records)
    for private_value in (SESSION_ACCESS_TOKEN, SESSION_REFRESH_TOKEN, CODE, EMAIL):
        assert private_value not in logged_text


async def test_resend_code_sends_signup_type_with_email() -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange
    answers = QueuedAnswers(_empty_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.resend_signup_code(EMAIL)

    # Assert
    [request] = answers.requests
    assert str(request.url) == RESEND_URL
    assert _read_json(request) == {"type": "signup", "email": EMAIL}


async def test_resend_code_rate_limited_logs_and_returns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(SIGNUP_CODE_STORY)

    # Arrange: probe P13.
    caplog.set_level(logging.INFO, logger=ADAPTER_LOGGER_NAME)
    answers = QueuedAnswers(_error_answer(429, "over_email_send_rate_limit"))
    adapter = _build_adapter(answers)

    # Act: no error (Q7).
    await adapter.resend_signup_code(EMAIL)

    # Assert
    assert "Supabase Auth sent no new email for now (resend_signup_code)" in (
        _adapter_messages(caplog, logging.INFO)
    )


async def test_reset_email_sends_recover_with_email() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    answers = QueuedAnswers(_empty_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.send_password_reset_email(EMAIL)

    # Assert: no `redirect_to` (Q10).
    [request] = answers.requests
    assert str(request.url) == RECOVER_URL
    assert _read_json(request) == {"email": EMAIL}


async def test_set_password_sends_admin_put_with_secret_key() -> None:
    allure.dynamic.story(KEY_HANDLING_STORY)

    # Arrange
    answers = QueuedAnswers(_admin_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.set_user_password(USER_ID, NEW_PASSWORD)

    # Assert: only the `apikey` header carries the secret key (probe P17).
    [request] = answers.requests
    assert request.method == "PUT"
    assert str(request.url) == f"{ADMIN_USERS_URL}/{USER_ID}"
    assert request.headers["apikey"] == SECRET_KEY.get_secret_value()
    assert "authorization" not in request.headers
    assert _read_json(request) == {"password": NEW_PASSWORD.get_secret_value()}


async def test_set_password_with_weak_password_raises_password_rejected() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange: probe P24.
    adapter = _build_adapter(QueuedAnswers(_error_answer(422, "weak_password")))

    # Act and assert
    with pytest.raises(PasswordRejectedError):
        await adapter.set_user_password(USER_ID, NEW_PASSWORD)


@pytest.mark.parametrize("method_name", ADMIN_METHOD_NAMES)
async def test_admin_call_for_unknown_user_raises_user_not_found(
    method_name: str,
) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange: probe P26.
    adapter = _build_adapter(QueuedAnswers(_error_answer(404, "user_not_found")))

    # Act and assert
    with pytest.raises(AuthenticationUserNotFoundError):
        await METHOD_CALLS[method_name](adapter)


async def test_disable_user_sends_permanent_ban() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    answers = QueuedAnswers(_admin_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.disable_user(USER_ID)

    # Assert: about 100 years (probe P17, P19).
    [request] = answers.requests
    assert _read_json(request) == {"ban_duration": "876000h"}


async def test_enable_user_sends_ban_none() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    answers = QueuedAnswers(_admin_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.enable_user(USER_ID)

    # Assert: probe P20.
    [request] = answers.requests
    assert _read_json(request) == {"ban_duration": "none"}


@pytest.mark.parametrize(
    ("scope", "logout_scope"),
    [
        (SessionRevocationScope.CURRENT_SESSION, "local"),
        (SessionRevocationScope.OTHER_SESSIONS, "others"),
        (SessionRevocationScope.ALL_SESSIONS, "global"),
    ],
    ids=["current_session", "other_sessions", "all_sessions"],
)
async def test_revoke_sessions_sends_logout_scope(
    scope: SessionRevocationScope, logout_scope: str
) -> None:
    allure.dynamic.story(SESSION_STORY)

    # Arrange
    answers = QueuedAnswers(_logout_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.revoke_sessions(ACCESS_TOKEN, scope)

    # Assert
    [request] = answers.requests
    assert str(request.url) == f"{LOGOUT_URL}?scope={logout_scope}"


async def test_revoke_sessions_sends_bearer_access_token() -> None:
    allure.dynamic.story(SESSION_STORY)

    # Arrange
    answers = QueuedAnswers(_logout_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.revoke_sessions(ACCESS_TOKEN, SessionRevocationScope.ALL_SESSIONS)

    # Assert
    [request] = answers.requests
    expected_header = f"Bearer {ACCESS_TOKEN.get_secret_value()}"
    assert request.headers["authorization"] == expected_header


@pytest.mark.parametrize("error_code", ["session_not_found", "bad_jwt"])
async def test_revoke_sessions_with_refused_token_logs_and_returns(
    caplog: pytest.LogCaptureFixture, error_code: str
) -> None:
    allure.dynamic.story(SESSION_STORY)

    # Arrange: probe P07, P08.
    caplog.set_level(logging.INFO, logger=ADAPTER_LOGGER_NAME)
    adapter = _build_adapter(QueuedAnswers(_error_answer(403, error_code)))

    # Act: no error (T-082 Change 2).
    await adapter.revoke_sessions(ACCESS_TOKEN, SessionRevocationScope.CURRENT_SESSION)

    # Assert
    assert f"There was no session left to end ({error_code})" in (
        _adapter_messages(caplog, logging.INFO)
    )


@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_server_error_raises_service_unavailable(method_name: str) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    adapter = _build_adapter(QueuedAnswers(_error_answer(500, "unexpected_failure")))

    # Act and assert
    with pytest.raises(AuthenticationServiceUnavailableError):
        await METHOD_CALLS[method_name](adapter)


@pytest.mark.parametrize("error_name", list(NETWORK_ERRORS))
@pytest.mark.parametrize("method_name", list(METHOD_CALLS))
async def test_network_error_raises_service_unavailable(
    method_name: str, error_name: str
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    adapter = _build_adapter(QueuedAnswers(NETWORK_ERRORS[error_name]()))

    # Act and assert
    with pytest.raises(AuthenticationServiceUnavailableError):
        await METHOD_CALLS[method_name](adapter)


async def test_unavailable_warning_has_no_email_password_or_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange: an error answer whose text holds the email and the password.
    caplog.set_level(logging.WARNING, logger=ADAPTER_LOGGER_NAME)
    leaking_answer = httpx.Response(
        500,
        json={
            "code": 500,
            "error_code": "unexpected_failure",
            "msg": f"{EMAIL} {PASSWORD.get_secret_value()}",
        },
    )
    adapter = _build_adapter(QueuedAnswers(leaking_answer))

    # Act
    with pytest.raises(AuthenticationServiceUnavailableError):
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Assert: a warning was written, and it holds none of the private values.
    records = [r for r in caplog.records if r.name == ADAPTER_LOGGER_NAME]
    assert records
    for record in records:
        for private_value in (EMAIL, PASSWORD.get_secret_value()):
            assert private_value not in record.getMessage()
            assert private_value not in str(record.args)


async def test_requests_use_the_timeout_seconds() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange
    answers = QueuedAnswers(_empty_answer())
    adapter = _build_adapter(answers)

    # Act
    await adapter.resend_signup_code(EMAIL)

    # Assert: 10 seconds for each phase (Q4).
    [request] = answers.requests
    assert request.extensions["timeout"] == {
        "connect": 10.0,
        "read": 10.0,
        "write": 10.0,
        "pool": 10.0,
    }


@pytest.mark.parametrize("method_name", list(PUBLIC_METHOD_ANSWERS))
async def test_public_endpoints_never_send_the_secret_key(method_name: str) -> None:
    allure.dynamic.story(KEY_HANDLING_STORY)

    # Arrange
    answers = QueuedAnswers(*PUBLIC_METHOD_ANSWERS[method_name]())
    adapter = _build_adapter(answers)

    # Act
    await METHOD_CALLS[method_name](adapter)

    # Assert: the publishable key, and the secret key in no header at all.
    for request in answers.requests:
        assert request.headers["apikey"] == PUBLISHABLE_KEY.get_secret_value()
        for header_value in request.headers.values():
            assert SECRET_KEY.get_secret_value() not in header_value


def test_supabase_adapter_is_an_authentication_adapter() -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange and act
    adapter = _build_adapter(QueuedAnswers())

    # Assert: it has every method of the interface.
    assert isinstance(adapter, AuthenticationAdapter)


@pytest.mark.parametrize(
    "answer_content",
    [
        b"not json",
        b"[]",
        b'{"identities": [{}]}',
        b'{"id": "not-a-uuid", "identities": [{}]}',
    ],
    ids=["not_json", "not_object", "no_id", "id_not_uuid"],
)
async def test_create_user_with_unexpected_body_raises_unavailable(
    answer_content: bytes,
) -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange
    answer = httpx.Response(200, content=answer_content)
    adapter = _build_adapter(QueuedAnswers(answer))

    # Act and assert
    with pytest.raises(AuthenticationServiceUnavailableError):
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)


async def test_create_user_rate_limited_raises_service_unavailable() -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: probe P02. The Q7 rule is only for a new code and a reset email.
    answer = _error_answer(429, "over_email_send_rate_limit")
    adapter = _build_adapter(QueuedAnswers(answer))

    # Act and assert
    with pytest.raises(AuthenticationServiceUnavailableError):
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)


async def test_create_user_with_unknown_422_code_raises_unavailable() -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: a 422 that is neither "exists" nor "weak password".
    adapter = _build_adapter(QueuedAnswers(_error_answer(422, "validation_failed")))

    # Act
    with pytest.raises(AuthenticationAdapterError) as error_information:
        await adapter.create_unconfirmed_user(EMAIL, PASSWORD)

    # Assert: exactly the unavailable error, not a password or email error.
    assert type(error_information.value) is AuthenticationServiceUnavailableError


async def test_reset_email_rate_limited_logs_and_returns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(INTERFACE_STORY)

    # Arrange: probe P15.
    caplog.set_level(logging.INFO, logger=ADAPTER_LOGGER_NAME)
    answer = _error_answer(429, "over_email_send_rate_limit")
    adapter = _build_adapter(QueuedAnswers(answer))

    # Act: no error (Q7).
    await adapter.send_password_reset_email(EMAIL)

    # Assert
    assert "Supabase Auth sent no new email for now (send_password_reset_email)" in (
        _adapter_messages(caplog, logging.INFO)
    )


async def test_verify_code_with_unexpected_body_raises_unavailable() -> None:
    allure.dynamic.story(ERROR_STORY)

    # Arrange: a success answer without an access token. The logout answer
    # after it lets a missing body check finish normally, so this test then
    # fails on its own check instead of on an empty queue.
    answers = QueuedAnswers(httpx.Response(200, json={}), _logout_answer())
    adapter = _build_adapter(answers)

    # Act and assert
    with pytest.raises(AuthenticationServiceUnavailableError):
        await adapter.verify_signup_code(EMAIL, CODE)
