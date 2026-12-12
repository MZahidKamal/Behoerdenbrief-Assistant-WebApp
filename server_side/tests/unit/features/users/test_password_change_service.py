"""Unit tests: setting a new password (T-391).

The service gets the fake authentication adapter and the fake leaked-password
check, so these tests need no database and no Supabase. The tests write the
5-minute limit out and do not use `RECENT_LOGIN_LIFETIME`, so a wrong value in
the code cannot move the test values with it. Every password is invented.
"""

import logging
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import allure
import pytest
from pydantic import SecretStr

from app.core.security import (
    AuthenticationMethod,
    InvalidTokenError,
    MfaLevel,
    RecentLoginRequiredError,
    VerifiedAccessToken,
)
from app.features.users.exceptions import (
    PasswordChangeServiceUnavailableError,
    PasswordRejectedError,
)
from app.features.users.service import change_password
from app.integrations.authentication.base import SessionRevocationScope
from app.integrations.authentication.fake import FakeAuthenticationAdapter
from app.integrations.leaked_passwords.fake import FakeLeakedPasswordChecker
from tests.support.account_rows import LOGIN_PASSWORD
from tests.support.authenticated_requests import NOW
from tests.support.manual_clock import ManualClock
from tests.support.revoke_failing_authentication_adapter import (
    RevokeFailingAuthenticationAdapter,
)

pytestmark = [allure.feature("users")]

RECENT_LOGIN_STORY = "API_DESIGN §2.4"
LOGGING_STORY = "RULES §8"

LOGIN_EMAIL = "rahim@example.com"
NEW_PASSWORD = SecretStr("an-invented-new-password-391")
RAW_ACCESS_TOKEN = SecretStr("invented-access-token")
SERVICE_LOGGER_NAME = "app.features.users.service"

# The limit and the times around it, written out here.
FIVE_MINUTES = timedelta(minutes=5)
ONE_MINUTE = timedelta(minutes=1)
ONE_SECOND = timedelta(seconds=1)


def _build_access_token(
    user_id: UUID, authentications: list[tuple[str, datetime]]
) -> VerifiedAccessToken:
    # A checked token with exactly these `amr` entries, filled in the way the
    # verifier fills it (core/security.py). The tests give at most one
    # `password` entry: the verifier's rule for several is not proven here.
    password_times = [
        authenticated_at
        for method, authenticated_at in authentications
        if method == "password"
    ]
    return VerifiedAccessToken(
        user_id=user_id,
        session_id=uuid4(),
        mfa_level=MfaLevel.SINGLE_FACTOR,
        authentication_methods=tuple(
            AuthenticationMethod(method=method, authenticated_at=authenticated_at)
            for method, authenticated_at in authentications
        ),
        session_started_at=min(
            authenticated_at for _, authenticated_at in authentications
        ),
        password_authenticated_at=password_times[0] if password_times else None,
        expires_at=NOW + timedelta(hours=1),
    )


async def _create_login(authentication_adapter: FakeAuthenticationAdapter) -> UUID:
    # A user in the fake, so `set_user_password` finds it (fake.py 243–246).
    return await authentication_adapter.create_unconfirmed_user(
        LOGIN_EMAIL, LOGIN_PASSWORD
    )


async def _change_password(
    authentication_adapter: FakeAuthenticationAdapter,
    access_token: VerifiedAccessToken,
    leaked_password_checker: FakeLeakedPasswordChecker | None = None,
) -> None:
    if leaked_password_checker is None:
        leaked_password_checker = FakeLeakedPasswordChecker()
    await change_password(
        access_token,
        RAW_ACCESS_TOKEN,
        NEW_PASSWORD,
        authentication_adapter=authentication_adapter,
        leaked_password_checker=leaked_password_checker,
        clock=ManualClock(NOW),
    )


def _stored_password(
    authentication_adapter: FakeAuthenticationAdapter, user_id: UUID
) -> str:
    return authentication_adapter.users[user_id].password.get_secret_value()


# --- Recent login: `password` entry -----------------------------------------


async def test_change_password_sets_password_and_revokes_others_when_recent() -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: the password was typed one minute ago.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("password", NOW - ONE_MINUTE)])

    # Act
    await _change_password(authentication_adapter, access_token)

    # Assert: the new password is set, and only the other sessions end.
    assert _stored_password(authentication_adapter, user_id) == (
        NEW_PASSWORD.get_secret_value()
    )
    assert authentication_adapter.revoked_sessions == [
        (RAW_ACCESS_TOKEN.get_secret_value(), SessionRevocationScope.OTHER_SESSIONS)
    ]


async def test_change_password_passes_when_password_login_is_just_under_limit() -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: one second younger than 5 minutes.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(
        user_id, [("password", NOW - (FIVE_MINUTES - ONE_SECOND))]
    )

    # Act
    await _change_password(authentication_adapter, access_token)

    # Assert
    assert _stored_password(authentication_adapter, user_id) == (
        NEW_PASSWORD.get_secret_value()
    )


@pytest.mark.parametrize(
    "login_age",
    [FIVE_MINUTES, FIVE_MINUTES + ONE_SECOND],
    ids=["exactly_five_minutes", "older_than_five_minutes"],
)
async def test_change_password_raises_when_password_login_is_five_minutes_old(
    login_age: timedelta,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("password", NOW - login_age)])

    # Act / Assert: nothing is set and no session ends.
    with pytest.raises(RecentLoginRequiredError):
        await _change_password(authentication_adapter, access_token)
    assert _stored_password(authentication_adapter, user_id) == (
        LOGIN_PASSWORD.get_secret_value()
    )
    assert authentication_adapter.revoked_sessions == []


async def test_change_password_raises_when_no_password_or_otp_entry() -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: a fresh `totp` step alone is no recent login.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("totp", NOW - ONE_MINUTE)])

    # Act / Assert
    with pytest.raises(RecentLoginRequiredError):
        await _change_password(authentication_adapter, access_token)
    assert authentication_adapter.revoked_sessions == []


# --- Recent login: `otp` entry of the reset link (T-391 hand test) ----------


async def test_change_password_passes_when_otp_login_is_recent() -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: the reset link was opened one minute ago; no `password` entry.
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("otp", NOW - ONE_MINUTE)])

    # Act
    await _change_password(authentication_adapter, access_token)

    # Assert
    assert _stored_password(authentication_adapter, user_id) == (
        NEW_PASSWORD.get_secret_value()
    )
    assert authentication_adapter.revoked_sessions == [
        (RAW_ACCESS_TOKEN.get_secret_value(), SessionRevocationScope.OTHER_SESSIONS)
    ]


@pytest.mark.parametrize(
    "login_age",
    [FIVE_MINUTES, FIVE_MINUTES + ONE_SECOND],
    ids=["exactly_five_minutes", "older_than_five_minutes"],
)
async def test_change_password_raises_when_otp_login_is_five_minutes_old(
    login_age: timedelta,
) -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("otp", NOW - login_age)])

    # Act / Assert
    with pytest.raises(RecentLoginRequiredError):
        await _change_password(authentication_adapter, access_token)
    assert authentication_adapter.revoked_sessions == []


# --- Password checks and adapter errors --------------------------------------


async def test_change_password_raises_and_sets_nothing_when_password_is_leaked() -> (
    None
):
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("password", NOW - ONE_MINUTE)])
    leaked_password_checker = FakeLeakedPasswordChecker(
        {NEW_PASSWORD.get_secret_value()}
    )

    # Act / Assert: Supabase Auth never sees the leaked password.
    with pytest.raises(PasswordRejectedError):
        await _change_password(
            authentication_adapter, access_token, leaked_password_checker
        )
    assert _stored_password(authentication_adapter, user_id) == (
        LOGIN_PASSWORD.get_secret_value()
    )
    assert authentication_adapter.revoked_sessions == []


async def test_change_password_raises_when_authentication_rejects_password() -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    authentication_adapter.rejected_passwords.add(NEW_PASSWORD.get_secret_value())
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("password", NOW - ONE_MINUTE)])

    # Act / Assert
    with pytest.raises(PasswordRejectedError):
        await _change_password(authentication_adapter, access_token)
    assert authentication_adapter.revoked_sessions == []


async def test_change_password_raises_invalid_token_when_auth_user_is_missing() -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: the fake has no user with the token's user id.
    authentication_adapter = FakeAuthenticationAdapter()
    access_token = _build_access_token(uuid4(), [("password", NOW - ONE_MINUTE)])

    # Act / Assert
    with pytest.raises(InvalidTokenError):
        await _change_password(authentication_adapter, access_token)
    assert authentication_adapter.revoked_sessions == []


async def test_change_password_raises_and_revokes_nothing_when_set_is_unavailable() -> (
    None
):
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("password", NOW - ONE_MINUTE)])
    authentication_adapter.is_unavailable = True

    # Act / Assert
    with pytest.raises(PasswordChangeServiceUnavailableError):
        await _change_password(authentication_adapter, access_token)
    assert authentication_adapter.revoked_sessions == []


async def test_change_password_raises_when_revoking_other_sessions_fails() -> None:
    allure.dynamic.story(RECENT_LOGIN_STORY)

    # Arrange: setting works, ending the sessions fails.
    authentication_adapter = RevokeFailingAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("password", NOW - ONE_MINUTE)])

    # Act / Assert: the password is set first; a retry is safe.
    with pytest.raises(PasswordChangeServiceUnavailableError):
        await _change_password(authentication_adapter, access_token)
    assert _stored_password(authentication_adapter, user_id) == (
        NEW_PASSWORD.get_secret_value()
    )


# --- Log lines (RULES §8) ----------------------------------------------------


def _read_service_records(
    caplog: pytest.LogCaptureFixture,
) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == SERVICE_LOGGER_NAME]


def _read_record_texts(record: logging.LogRecord) -> list[str]:
    return [str(value) for value in vars(record).values()]


async def test_change_password_logs_error_type_only_when_revoking_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    authentication_adapter = RevokeFailingAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter)
    access_token = _build_access_token(user_id, [("password", NOW - ONE_MINUTE)])

    # Act: only the loggers of the app.
    with (
        caplog.at_level(logging.INFO, logger="app"),
        pytest.raises(PasswordChangeServiceUnavailableError),
    ):
        await _change_password(authentication_adapter, access_token)

    # Assert: one WARNING line with the error type only.
    service_records = _read_service_records(caplog)
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.WARNING
    assert service_records[0].getMessage() == (
        "The other sessions could not be ended (AuthenticationServiceUnavailableError)"
    )
    record_texts = _read_record_texts(service_records[0])
    assert not any(str(user_id) in record_text for record_text in record_texts)
    assert not any(
        RAW_ACCESS_TOKEN.get_secret_value() in record_text
        for record_text in record_texts
    )


@pytest.mark.parametrize(
    (
        "authentications",
        "leaked_passwords",
        "user_exists",
        "expected_error",
        "expected_reason",
    ),
    [
        (
            [("password", NOW - FIVE_MINUTES)],
            set(),
            True,
            RecentLoginRequiredError,
            "recent_login_missing",
        ),
        (
            [("password", NOW - ONE_MINUTE)],
            {NEW_PASSWORD.get_secret_value()},
            True,
            PasswordRejectedError,
            "password_is_leaked",
        ),
        (
            [("password", NOW - ONE_MINUTE)],
            set(),
            False,
            InvalidTokenError,
            "authentication_user_not_found",
        ),
    ],
    ids=["recent_login_missing", "password_is_leaked", "user_not_found"],
)
async def test_change_password_logs_reason_without_ids_when_refused(
    caplog: pytest.LogCaptureFixture,
    authentications: list[tuple[str, datetime]],
    leaked_passwords: set[str],
    user_exists: bool,
    expected_error: type[Exception],
    expected_reason: str,
) -> None:
    allure.dynamic.story(LOGGING_STORY)

    # Arrange
    authentication_adapter = FakeAuthenticationAdapter()
    user_id = await _create_login(authentication_adapter) if user_exists else uuid4()
    access_token = _build_access_token(user_id, authentications)

    # Act
    with (
        caplog.at_level(logging.INFO, logger="app"),
        pytest.raises(expected_error),
    ):
        await _change_password(
            authentication_adapter,
            access_token,
            FakeLeakedPasswordChecker(leaked_passwords),
        )

    # Assert: one INFO line with the reason; no id, token or password.
    service_records = _read_service_records(caplog)
    assert len(service_records) == 1
    assert service_records[0].levelno == logging.INFO
    assert service_records[0].getMessage() == "A new password was refused."
    assert vars(service_records[0]).get("refusal_reason") == expected_reason
    record_texts = _read_record_texts(service_records[0])
    for forbidden_text in (
        str(user_id),
        RAW_ACCESS_TOKEN.get_secret_value(),
        NEW_PASSWORD.get_secret_value(),
    ):
        assert not any(forbidden_text in record_text for record_text in record_texts)
