"""Routes of the `users` feature (API_DESIGN §4.2, §4.3).

Each route calls one service function (RULES §4.1).
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import SecretBytes

from app.core.date_and_time import Clock, get_berlin_calendar_day
from app.core.dependencies import (
    AuthenticationRateLimit,
    CurrentUser,
    DatabaseSession,
    get_authentication_adapter,
    get_clock,
    get_encryption_keys,
    get_identity_hash_key,
    get_leaked_password_checker,
    get_rate_limit_groups,
    get_rate_limit_hash_key,
    get_rate_limiter,
)
from app.core.encryption import EncryptionKeys
from app.core.exceptions import FieldErrorCode
from app.core.rate_limit import RateLimiter
from app.core.rate_limit_groups import RateLimitGroups
from app.features.authorities import service as authorities_service
from app.features.billing import service as billing_service
from app.features.users import repository, service
from app.features.users.repository import UserAddress, UserIdentity
from app.features.users.schemas import (
    OwnAccountChangeRequest,
    OwnAccountResponse,
    PasswordChangeRequest,
    PasswordResetRequest,
    ReferenceNumberChangeRequest,
    ReferenceNumberCreationRequest,
    ReferenceNumberListResponse,
    ReferenceNumberResponse,
    RegistrationRequest,
    RegistrationResponse,
    RegistrationVerificationRequest,
    RegistrationVerificationResponse,
    VerificationCodeResendRequest,
    get_latest_allowed_date_of_birth,
)
from app.integrations.authentication.base import AuthenticationAdapter
from app.integrations.leaked_passwords.base import LeakedPasswordChecker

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
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> OwnAccountResponse:
    """Return the own account with plain values (API_DESIGN §4.3).

    Access: User, so a `verified` account without a complete profile also
    gets its data. `is_read_only` comes with T-206 (MEMORY D-197).

    Args:
        current_user: The account and its checked token.
        database_session: The session of the request; the service reads the
            row again with it.
        encryption_keys: Decrypt the identity data and the address.

    Returns:
        The account with plain values.
    """
    # The real caller passes the repository module (MEMORY D-186).
    own_account = await service.get_own_account(
        database_session,
        current_user.user.id,
        encryption_keys,
        users_repository=repository,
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
    )
    return OwnAccountResponse.model_validate(own_account, from_attributes=True)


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


@router.get("/me/reference-numbers", operation_id="list_own_reference_numbers")
async def read_own_reference_numbers(
    current_user: CurrentUser,
    database_session: DatabaseSession,
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> ReferenceNumberListResponse:
    """List the own reference numbers (API_DESIGN §4.3).

    Access: User. Numbers of inactive authorities are listed too. The order is
    the authority name without case, then the authority id (MEMORY D-201).

    Args:
        current_user: The account and its checked token.
        database_session: The session of the request.
        encryption_keys: Decrypt the numbers.

    Returns:
        The numbers with plain values.
    """
    # The real caller passes the modules (MEMORY D-186).
    own_reference_numbers = await service.list_own_reference_numbers(
        database_session,
        current_user.user.id,
        encryption_keys,
        reference_number_repository=repository,
        authority_directory=authorities_service,
    )
    return ReferenceNumberListResponse(
        items=[
            ReferenceNumberResponse.model_validate(
                own_reference_number, from_attributes=True
            )
            for own_reference_number in own_reference_numbers
        ]
    )


@router.post(
    "/me/reference-numbers",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_own_reference_number",
)
async def add_own_reference_number(
    reference_number_creation_request: ReferenceNumberCreationRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> ReferenceNumberResponse:
    """Add a reference number for one authority (API_DESIGN §4.3).

    Access: User. A user has at most one number per authority; a second one
    gets `409 reference_number_exists`. An unknown or inactive authority gets
    `422 authority_not_found`.

    Args:
        reference_number_creation_request: The checked and trimmed body.
        current_user: The account and its checked token.
        database_session: The session of the request.
        encryption_keys: Encrypt the number.

    Returns:
        The new number with plain values.
    """
    # The real caller passes the modules (MEMORY D-186).
    own_reference_number = await service.create_own_reference_number(
        database_session,
        current_user.user.id,
        encryption_keys,
        authority_id=reference_number_creation_request.authority_id,
        reference_label=reference_number_creation_request.reference_label,
        reference_number=reference_number_creation_request.reference_number,
        reference_number_repository=repository,
        authority_directory=authorities_service,
    )
    return ReferenceNumberResponse.model_validate(
        own_reference_number, from_attributes=True
    )


@router.patch(
    "/me/reference-numbers/{reference_number_id}",
    operation_id="update_own_reference_number",
)
async def change_own_reference_number(
    reference_number_id: UUID,
    reference_number_change_request: ReferenceNumberChangeRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> ReferenceNumberResponse:
    """Change one own reference number (API_DESIGN §4.3).

    Access: User. A missing field keeps its value; an empty body changes
    nothing. Numbers of inactive authorities can be changed too. Another
    user's number, or an unknown id, gets `404 not_found` (API_DESIGN §2.3).

    Args:
        reference_number_id: The id of the number, from the path.
        reference_number_change_request: The checked and trimmed body.
        current_user: The account and its checked token.
        database_session: The session of the request.
        encryption_keys: Encrypt the new number and decrypt the stored one.

    Returns:
        The number after the change, with plain values.
    """
    # The real caller passes the modules (MEMORY D-186).
    own_reference_number = await service.change_own_reference_number(
        database_session,
        current_user.user.id,
        encryption_keys,
        reference_number_id=reference_number_id,
        reference_label=reference_number_change_request.reference_label,
        reference_number=reference_number_change_request.reference_number,
        reference_number_repository=repository,
        authority_directory=authorities_service,
    )
    return ReferenceNumberResponse.model_validate(
        own_reference_number, from_attributes=True
    )


@router.delete(
    "/me/reference-numbers/{reference_number_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_own_reference_number",
    # The answer has no body (API_DESIGN §4.3).
    response_class=Response,
)
async def remove_own_reference_number(
    reference_number_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
) -> Response:
    """Delete one own reference number (API_DESIGN §4.3).

    Access: User. Numbers of inactive authorities can be deleted too. Another
    user's number, or an unknown id, gets `404 not_found` (API_DESIGN §2.3).

    Args:
        reference_number_id: The id of the number, from the path.
        current_user: The account and its checked token.
        database_session: The session of the request.

    Returns:
        An empty `204` answer.
    """
    # The real caller passes the module (MEMORY D-186).
    await service.delete_own_reference_number(
        database_session,
        current_user.user.id,
        reference_number_id=reference_number_id,
        reference_number_repository=repository,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
