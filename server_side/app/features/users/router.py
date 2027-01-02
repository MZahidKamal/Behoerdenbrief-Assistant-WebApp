"""Routes of the `users` feature (API_DESIGN §4.2, §4.3).

Each route calls one service function (RULES §4.1).
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import SecretBytes
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.background_task_sender import BackgroundTaskSender
from app.core.date_and_time import Clock, get_berlin_calendar_day
from app.core.dependencies import (
    AuthenticationRateLimit,
    CurrentUser,
    DatabaseSession,
    get_authentication_adapter,
    get_background_task_sender,
    get_clock,
    get_database_session_factory,
    get_download_token_store,
    get_encryption_keys,
    get_identity_data_retention,
    get_identity_hash_key,
    get_leaked_password_checker,
    get_rate_limit_groups,
    get_rate_limit_hash_key,
    get_rate_limiter,
    get_storage_adapter,
)
from app.core.download_tokens import DownloadTokenResponse, DownloadTokenStore
from app.core.encryption import EncryptionKeys
from app.core.exceptions import FieldErrorCode, describe_problem_answer
from app.core.identity_data_retention import IdentityDataRetention
from app.core.rate_limit import RateLimiter
from app.core.rate_limit_groups import RateLimitGroups
from app.features.billing import service as billing_service
from app.features.users import (
    account_deletion_service,
    data_export_service,
    notification_settings_service,
    repository,
    service,
)
from app.features.users.repository import UserAddress, UserIdentity
from app.features.users.schemas import (
    AccountDeletionRequest,
    DataExportDownloadRequest,
    DataExportListResponse,
    DataExportResponse,
    NotificationSettingsChangeRequest,
    NotificationSettingsResponse,
    OwnAccountChangeRequest,
    OwnAccountResponse,
    PasswordChangeRequest,
    PasswordResetRequest,
    RegistrationRequest,
    RegistrationResponse,
    RegistrationVerificationRequest,
    RegistrationVerificationResponse,
    VerificationCodeResendRequest,
    get_latest_allowed_date_of_birth,
)
from app.integrations.authentication.base import AuthenticationAdapter
from app.integrations.leaked_passwords.base import LeakedPasswordChecker
from app.integrations.storage.base import StorageAdapter

router = APIRouter(tags=["users"])


@router.post(
    "/registrations",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_registration",
    # Runs before the body errors are raised, so every attempt counts, also
    # an invalid one (SECURITY §11).
    dependencies=[AuthenticationRateLimit],
)
async def create_registration(
    registration_request: RegistrationRequest,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    authentication_adapter: Annotated[
        AuthenticationAdapter, Depends(get_authentication_adapter)
    ],
    leaked_password_checker: Annotated[
        LeakedPasswordChecker, Depends(get_leaked_password_checker)
    ],
    identity_hash_key: Annotated[SecretBytes, Depends(get_identity_hash_key)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> RegistrationResponse:
    """Register a new person (API_DESIGN §4.2, ARCHITECTURE §7.8).

    Args:
        registration_request: The checked body.
        database_session: The session of this request; it commits at the end.
        clock: Gives "today" for the age check and the consent time.
        authentication_adapter: Creates the login in Supabase Auth.
        leaked_password_checker: Checks the password against leaked lists.
        identity_hash_key: The key for the identity hash.
        encryption_keys: The keys for the encrypted columns.

    Returns:
        Always `{"next_step": "enter_verification_code"}`.

    Raises:
        RequestValidationError: The person is not 18 yet, or the date of
            birth is not in the past (`422`, field error
            `minimum_age_not_met`).
    """
    _require_minimum_age(registration_request.date_of_birth, clock)

    # The real caller passes the repository module (MEMORY D-186).
    await service.register_user(
        database_session,
        registration_request.email,
        registration_request.password,
        UserIdentity(
            first_name=registration_request.first_name,
            last_name=registration_request.last_name,
            date_of_birth=registration_request.date_of_birth,
        ),
        users_repository=repository,
        authentication_adapter=authentication_adapter,
        leaked_password_checker=leaked_password_checker,
        identity_hash_key=identity_hash_key,
        encryption_keys=encryption_keys,
        clock=clock,
    )
    return RegistrationResponse(next_step="enter_verification_code")


@router.post(
    "/registrations/verify",
    status_code=status.HTTP_200_OK,
    operation_id="verify_registration",
    # Runs before the body errors are raised, so every attempt counts, also
    # an invalid one. This limit slows down guessing of codes (SECURITY §11).
    dependencies=[AuthenticationRateLimit],
)
async def verify_registration_code(
    registration_verification_request: RegistrationVerificationRequest,
    database_session: DatabaseSession,
    authentication_adapter: Annotated[
        AuthenticationAdapter, Depends(get_authentication_adapter)
    ],
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
    rate_limit_hash_key: Annotated[bytes, Depends(get_rate_limit_hash_key)],
) -> RegistrationVerificationResponse:
    """Confirm the email of a new account with the signup code (API_DESIGN §4.2).

    Args:
        registration_verification_request: The checked body.
        database_session: The session of this request; it commits at the end,
            or rolls back on any error.
        authentication_adapter: Checks the code with Supabase Auth.
        rate_limiter: Counts the code checks per email.
        rate_limit_groups: The group `verification_code_email` is in it.
        rate_limit_hash_key: Turns the email into the counter identifier.

    Returns:
        Always `{"account_status": "verified"}`.
    """
    # The real caller passes the repository module (MEMORY D-186).
    await service.verify_registration(
        database_session,
        registration_verification_request.email,
        registration_verification_request.code,
        users_repository=repository,
        authentication_adapter=authentication_adapter,
        rate_limiter=rate_limiter,
        verification_code_rate_limit=rate_limit_groups.verification_code_email,
        rate_limit_hash_key=rate_limit_hash_key,
    )
    return RegistrationVerificationResponse(account_status="verified")


@router.post(
    "/registrations/verification-code",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="resend_registration_verification_code",
    # Runs before the body errors are raised, so every attempt counts, also
    # an invalid one (SECURITY §11).
    dependencies=[AuthenticationRateLimit],
    # The answer has no body (API_DESIGN §4.2).
    response_class=Response,
)
async def resend_registration_code(
    verification_code_resend_request: VerificationCodeResendRequest,
    database_session: DatabaseSession,
    authentication_adapter: Annotated[
        AuthenticationAdapter, Depends(get_authentication_adapter)
    ],
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
    rate_limit_hash_key: Annotated[bytes, Depends(get_rate_limit_hash_key)],
) -> Response:
    """Send a new signup code to an account that waits for it (API_DESIGN §4.2).

    The answer is the same `202` whether or not a code was sent, so it never
    shows whether an account exists (MEMORY D-192).

    Args:
        verification_code_resend_request: The checked body.
        database_session: The session of this request; nothing is written.
        authentication_adapter: Asks Supabase Auth for a new code.
        rate_limiter: Counts the resend requests per email.
        rate_limit_groups: The group `verification_code_resend_email` is in it.
        rate_limit_hash_key: Turns the email into the counter identifier.

    Returns:
        Always an empty `202` answer.
    """
    # The real caller passes the repository module (MEMORY D-186).
    await service.resend_registration_verification_code(
        database_session,
        verification_code_resend_request.email,
        users_repository=repository,
        authentication_adapter=authentication_adapter,
        rate_limiter=rate_limiter,
        verification_code_resend_rate_limit=(
            rate_limit_groups.verification_code_resend_email
        ),
        rate_limit_hash_key=rate_limit_hash_key,
    )
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post(
    "/password-resets",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="request_password_reset",
    # Runs before the body errors are raised, so every attempt counts, also
    # an invalid one (SECURITY §11).
    dependencies=[AuthenticationRateLimit],
    # The answer has no body (API_DESIGN §4.2).
    response_class=Response,
)
async def request_password_reset_email(
    password_reset_request: PasswordResetRequest,
    database_session: DatabaseSession,
    authentication_adapter: Annotated[
        AuthenticationAdapter, Depends(get_authentication_adapter)
    ],
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
    rate_limit_hash_key: Annotated[bytes, Depends(get_rate_limit_hash_key)],
) -> Response:
    """Send a reset email to an account that can log in (API_DESIGN §4.2).

    The answer is the same `202` whether or not an email was sent, so it never
    shows whether an account exists (MEMORY D-193). This route sets no
    password: the new password is sent later to `POST /api/v1/me/password`
    (MEMORY D-170).

    Args:
        password_reset_request: The checked body.
        database_session: The session of this request; nothing is written.
        authentication_adapter: Asks Supabase Auth to send the reset email.
        rate_limiter: Counts the reset requests per email.
        rate_limit_groups: The group `password_reset_email` is in it.
        rate_limit_hash_key: Turns the email into the counter identifier.

    Returns:
        Always an empty `202` answer.
    """
    # The real caller passes the repository module (MEMORY D-186).
    await service.request_password_reset(
        database_session,
        password_reset_request.email,
        users_repository=repository,
        authentication_adapter=authentication_adapter,
        rate_limiter=rate_limiter,
        password_reset_rate_limit=rate_limit_groups.password_reset_email,
        rate_limit_hash_key=rate_limit_hash_key,
    )
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.get("/me", operation_id="get_own_account")
async def read_own_account(
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> OwnAccountResponse:
    """Return the own account with plain values (API_DESIGN §4.3).

    Access: User, so a `verified` account without a complete profile also
    gets its data.

    Args:
        current_user: The account and its checked token.
        database_session: The session of the request; the service reads the
            row again with it.
        clock: Gives the time for the read-only check.
        encryption_keys: Decrypt the identity data and the address.

    Returns:
        The account with plain values.
    """
    # The real caller passes the repository module (MEMORY D-186).
    own_account = await service.get_own_account(
        database_session,
        current_user.user.id,
        encryption_keys,
        clock.now(),
        users_repository=repository,
        is_account_read_only=billing_service.is_account_read_only,
    )
    return OwnAccountResponse.model_validate(own_account, from_attributes=True)


@router.patch("/me", operation_id="update_own_account")
async def change_own_account(
    own_account_change_request: OwnAccountChangeRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    identity_hash_key: Annotated[SecretBytes, Depends(get_identity_hash_key)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> OwnAccountResponse:
    """Change the own identity and address (API_DESIGN §4.3).

    Access: User. A changed identity runs the duplicate check again; the first
    address of a `verified` account completes the profile (DATA_MODEL §5).

    Args:
        own_account_change_request: The checked body.
        current_user: The account and its checked token.
        database_session: The session of this request; it commits at the end.
        clock: Gives "today" for the age check and the time of a completion.
        identity_hash_key: The key for the identity hash.
        encryption_keys: Decrypt the stored values and encrypt the new ones.

    Returns:
        The account after the change, like `GET /me`.

    Raises:
        RequestValidationError: The new date of birth is less than 18 years
            ago (`422`, field error `minimum_age_not_met`), or only part of
            the address was sent (`422`, field error `required`).
    """
    if own_account_change_request.date_of_birth is not None:
        _require_minimum_age(own_account_change_request.date_of_birth, clock)
    _require_complete_address(own_account_change_request)

    address: UserAddress | None = None
    if (
        own_account_change_request.address_line is not None
        and own_account_change_request.postal_code is not None
        and own_account_change_request.city is not None
    ):
        address = UserAddress(
            address_line=own_account_change_request.address_line,
            postal_code=own_account_change_request.postal_code,
            city=own_account_change_request.city,
        )

    # The real caller passes the repository module (MEMORY D-186).
    own_account = await service.change_own_account(
        database_session,
        current_user.user.id,
        service.OwnAccountChange(
            identity_change=service.OwnIdentityChange(
                first_name=own_account_change_request.first_name,
                last_name=own_account_change_request.last_name,
                date_of_birth=own_account_change_request.date_of_birth,
            ),
            address=address,
        ),
        encryption_keys,
        clock.now(),
        users_repository=repository,
        identity_hash_key=identity_hash_key,
        start_trial_if_eligible=billing_service.start_trial_if_eligible,
        is_account_read_only=billing_service.is_account_read_only,
    )
    return OwnAccountResponse.model_validate(own_account, from_attributes=True)


@router.patch("/me/notification-settings", operation_id="update_notification_settings")
async def change_own_notification_settings(
    settings_change_request: NotificationSettingsChangeRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
) -> NotificationSettingsResponse:
    """Change the reminder settings (API_DESIGN §4.3).

    Access: User, also with a read-only account. A missing field keeps its
    value, and an empty body changes nothing. The days are saved from the
    largest to the smallest. New days change the reminders of all letters with
    a deadline after today at once; the two switches change no reminder.

    Args:
        settings_change_request: The checked body.
        current_user: The account and its checked token.
        database_session: The session of this request; it commits at the end.
        clock: Gives the day of today for the reminders.

    Returns:
        All reminder settings after the change.
    """
    settings = await notification_settings_service.change_notification_settings(
        database_session,
        current_user.user.id,
        notification_settings_service.NotificationSettingsChange(
            reminder_email_enabled=settings_change_request.reminder_email_enabled,
            reminder_push_enabled=settings_change_request.reminder_push_enabled,
            reminder_days_before_deadline=(
                settings_change_request.reminder_days_before_deadline
            ),
        ),
        clock,
    )
    return NotificationSettingsResponse.model_validate(settings, from_attributes=True)


@router.post(
    "/me/password",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="change_password",
    # Runs before the body errors are raised, so every attempt counts, also
    # an invalid one (SECURITY §11).
    dependencies=[AuthenticationRateLimit],
    # The answer has no body (API_DESIGN §4.3).
    response_class=Response,
)
async def change_own_password(
    password_change_request: PasswordChangeRequest,
    current_user: CurrentUser,
    authentication_adapter: Annotated[
        AuthenticationAdapter, Depends(get_authentication_adapter)
    ],
    leaked_password_checker: Annotated[
        LeakedPasswordChecker, Depends(get_leaked_password_checker)
    ],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Set a new password and end the other sessions (API_DESIGN §4.3).

    It needs a login under 5 minutes old: the password typed again, or the
    reset link. Every new password goes through the backend, so the
    leaked-password check always runs (SECURITY §4.1, MEMORY D-170).

    Args:
        password_change_request: The checked body.
        current_user: The account and its checked token.
        authentication_adapter: Sets the password and ends the sessions.
        leaked_password_checker: Checks the password against leaked lists.
        clock: Tells "now" for the recent login.

    Returns:
        An empty `204` answer.
    """
    await service.change_password(
        current_user.access_token,
        current_user.raw_access_token,
        password_change_request.password,
        authentication_adapter=authentication_adapter,
        leaked_password_checker=leaked_password_checker,
        clock=clock,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_own_account",
    # Every attempt counts, also an invalid one (SECURITY §11).
    dependencies=[AuthenticationRateLimit],
    response_class=Response,
)
async def delete_own_account(
    # The confirmation has done its work once the body is checked.
    _account_deletion_request: AccountDeletionRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    session_factory: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_database_session_factory)
    ],
    authentication_adapter: Annotated[
        AuthenticationAdapter, Depends(get_authentication_adapter)
    ],
    storage_adapter: Annotated[StorageAdapter, Depends(get_storage_adapter)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
    identity_data_retention: Annotated[
        IdentityDataRetention, Depends(get_identity_data_retention)
    ],
    clock: Annotated[Clock, Depends(get_clock)],
) -> None:
    """Delete the own account with all letters (API_DESIGN §4.3).

    Access: User, also with a read-only account and with an incomplete profile.
    It needs a password login under 5 minutes old and the fixed text in the
    body. All letters, their files, the address and the data exports go away,
    and every session ends. A paid subscription ends at once, and the rest of
    the paid month is not given back; a job does this after the answer. The
    transactions and the invoices stay. The email, the name and the date of
    birth stay for a limited time (SECURITY §16.4). An admin account gives
    `403 forbidden`.

    Args:
        _account_deletion_request: The checked body.
        current_user: The account and its checked token.
        database_session: The session of the request.
        session_factory: Gives the session that saves the disabled login.
        authentication_adapter: Ends the sessions and disables the login.
        storage_adapter: Deletes the files of the data exports.
        task_sender: Sends the two tasks that delete the files of the letters and
            end the payments.
        identity_data_retention: How long the identity data stays.
        clock: Gives the moment of the deletion.
    """
    await account_deletion_service.delete_account(
        database_session,
        access_token=current_user.access_token,
        raw_access_token=current_user.raw_access_token,
        session_factory=session_factory,
        authentication_adapter=authentication_adapter,
        storage_adapter=storage_adapter,
        task_sender=task_sender,
        identity_data_retention=identity_data_retention,
        clock=clock,
    )


@router.post(
    "/me/data-exports",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="create_data_export",
)
async def create_data_export(
    current_user: CurrentUser,
    database_session: DatabaseSession,
    rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    rate_limit_groups: Annotated[RateLimitGroups, Depends(get_rate_limit_groups)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> DataExportResponse:
    """Start an export of all data of the user (API_DESIGN §4.3).

    Access: User, also with a read-only account. The work runs in the
    background, so the answer has the status `queued`. While an export waits or
    is being built, the answer is this one, and no second one starts. Only a
    really new export counts for the limit of 3 per day.

    Args:
        current_user: The user who asks.
        database_session: The session of the request.
        rate_limiter: Counts the new exports.
        rate_limit_groups: The export limit is in it.
        task_sender: Sends the background task.

    Returns:
        The new export, or the open one.
    """
    data_export = await data_export_service.start_data_export(
        database_session,
        user_id=current_user.user.id,
        rate_limiter=rate_limiter,
        rate_limit_groups=rate_limit_groups,
        task_sender=task_sender,
    )
    return DataExportResponse.model_validate(data_export, from_attributes=True)


@router.get("/me/data-exports", operation_id="list_data_exports")
async def list_data_exports(
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
) -> DataExportListResponse:
    """List the data exports of the user, the newest first (API_DESIGN §4.3).

    Access: User, also with a read-only account. The frontend asks again while
    an export is `queued` or `processing`. Only a ready export has parts. The
    list has at most 30 exports.

    Args:
        current_user: The user who asks.
        database_session: The session of the request.
        clock: Decides whether an export is over.

    Returns:
        The exports.
    """
    data_exports = await data_export_service.list_data_exports(
        database_session, user_id=current_user.user.id, clock=clock
    )
    return DataExportListResponse(
        items=[
            DataExportResponse.model_validate(data_export, from_attributes=True)
            for data_export in data_exports
        ]
    )


@router.post(
    "/me/data-exports/{data_export_id}/download-token",
    operation_id="create_data_export_download_token",
    responses={
        404: describe_problem_answer("The user has no such export or no such part."),
        409: describe_problem_answer("The export is not ready."),
        410: describe_problem_answer("The time of the export is over."),
    },
)
async def create_data_export_download_token(
    data_export_id: UUID,
    download_request: DataExportDownloadRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    download_token_store: Annotated[
        DownloadTokenStore, Depends(get_download_token_store)
    ],
    clock: Annotated[Clock, Depends(get_clock)],
) -> DownloadTokenResponse:
    """Create a one-time link to one ZIP file (API_DESIGN §1.8, §4.3).

    Access: User, also with a read-only account. The link is for one part, and
    the browser saves the file. An export of another user, an unknown id and an
    unknown part give the same `404 not_found`. An export that is not finished
    gives `409 invalid_state`, and one that is over `410 data_export_expired`.

    Args:
        data_export_id: The export.
        download_request: The number of the part.
        current_user: The user who asks.
        database_session: The session of the request.
        download_token_store: Stores the token.
        clock: Decides whether the export is over.

    Returns:
        The path of the download and its end time.
    """
    return await data_export_service.create_data_export_download_token(
        database_session,
        user_id=current_user.user.id,
        data_export_id=data_export_id,
        part_number=download_request.part_number,
        download_token_store=download_token_store,
        clock=clock,
    )


def _require_minimum_age(date_of_birth: date, clock: Clock) -> None:
    # Field validation, not a business rule (RULES §4.1): the age limit of
    # API_DESIGN §1.12 needs "today" in Berlin from the app clock, which a
    # schema cannot get (MEMORY D-189). A date in the future is also after
    # the limit, so it gets the same field error.
    today = get_berlin_calendar_day(clock.now())
    if date_of_birth > get_latest_allowed_date_of_birth(today):
        raise RequestValidationError(
            [
                {
                    "type": FieldErrorCode.MINIMUM_AGE_NOT_MET,
                    "loc": ("body", "date_of_birth"),
                    "msg": "The person must be at least 18 years old.",
                }
            ]
        )


def _require_complete_address(
    own_account_change_request: OwnAccountChangeRequest,
) -> None:
    # Field validation, not a business rule (RULES §4.1): the three address
    # fields come together, and each missing one needs its own `loc`, which
    # a model validator cannot give (API_DESIGN §4.3, MEMORY D-189).
    sent_address_values = {
        "address_line": own_account_change_request.address_line,
        "postal_code": own_account_change_request.postal_code,
        "city": own_account_change_request.city,
    }
    missing_field_names = [
        field_name for field_name, value in sent_address_values.items() if value is None
    ]
    if 0 < len(missing_field_names) < len(sent_address_values):
        raise RequestValidationError(
            [
                {
                    "type": FieldErrorCode.REQUIRED,
                    "loc": ("body", field_name),
                    "msg": "The address needs all three fields.",
                }
                for field_name in missing_field_names
            ]
        )
