"""Routes of the `letters` feature (API_DESIGN §4.5).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status
from pydantic import SecretBytes

from app.core.background_task_sender import BackgroundTaskSender
from app.core.date_and_time import Clock
from app.core.dependencies import (
    ChatRateLimit,
    CurrentUser,
    DatabaseSession,
    PlanUser,
    get_background_task_sender,
    get_case_reference_hash_key,
    get_clock,
    get_download_token_store,
    get_encryption_keys,
    get_letter_usage_limit,
    get_storage_adapter,
)
from app.core.download_tokens import DownloadTokenResponse, DownloadTokenStore
from app.core.encryption import EncryptionKeys
from app.core.exceptions import describe_problem_answer
from app.core.letter_usage_limit import LetterUsageLimit
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.core.uploaded_file_checks import MAX_UPLOADED_FILES
from app.features.letters import composed_letter_service, header_service, service
from app.features.letters.constants import (
    LETTER_PAGES_FIELD_NAME,
    UPLOAD_KEY_HEADER_NAME,
)
from app.features.letters.dependencies import ReadLetterUpload
from app.features.letters.header_schemas import (
    LetterHeaderResponse,
    LetterHeaderVersionCreateRequest,
    LetterHeaderVersionResponse,
)
from app.features.letters.letter_response_schemas import LetterResponse
from app.features.letters.letter_response_service import build_letter_response
from app.features.letters.schemas import (
    ComposedLetterCreateRequest,
    LetterListItemResponse,
    LetterUpdateRequest,
)
from app.features.replies import explanation_chat_question_service
from app.features.replies.schemas import ReplyChatMessageCreateRequest
from app.integrations.storage.base import StorageAdapter

router = APIRouter(tags=["letters"])

# The route reads its form itself, after the access checks. FastAPI knows
# nothing about this form, so the API documentation gets it from here.
_UPLOAD_FORM_DESCRIPTION: Final[dict[str, Any]] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "title": "LetterUploadForm",
                    "type": "object",
                    "properties": {
                        LETTER_PAGES_FIELD_NAME: {
                            "title": "Pages",
                            "type": "array",
                            "items": {
                                "type": "string",
                                "format": "binary",
                                "contentMediaType": "application/octet-stream",
                            },
                            "minItems": 1,
                            "maxItems": MAX_UPLOADED_FILES,
                        }
                    },
                    "required": [LETTER_PAGES_FIELD_NAME],
                    "additionalProperties": False,
                }
            }
        },
    }
}


@router.post(
    "/letters",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="upload_letter",
    openapi_extra=_UPLOAD_FORM_DESCRIPTION,
    responses={
        400: describe_problem_answer(
            "The form is broken or cut off, or the body did not arrive within "
            "2 minutes (`request_timeout`)."
        ),
        413: describe_problem_answer(
            "A file is larger than 10 MB, or the whole request than 30 MB.",
            has_file_position=True,
        ),
        415: describe_problem_answer(
            "A file is not a JPEG, PNG, HEIC or PDF.", has_file_position=True
        ),
        422: describe_problem_answer(
            "The form is wrong, there are too many pages, or a PDF is not allowed.",
            has_file_position=True,
        ),
    },
)
async def upload_letter(
    plan_user: PlanUser,
    letter_upload: ReadLetterUpload,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    storage_adapter: Annotated[StorageAdapter, Depends(get_storage_adapter)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> LetterResponse:
    """Upload the pages of a new letter (API_DESIGN §4.5).

    Access: Plan user, with the upload rate limit. The form has only the field
    `pages` with 1 to 10 files in page order. Each upload creates a new letter,
    which counts for the monthly limit. Its work runs in the background, so the
    answer has the status `queued`. An error about one file names its position,
    counted from 0. When the files cannot be stored, there is no letter and
    nothing counts (`503 service_unavailable`).

    The header `Idempotency-Key` makes the upload safe to send twice. A second
    request with the same key gets the letter of the first one: nothing new is
    saved, and nothing counts again. While the first one still runs, the answer
    is `429 rate_limited`.

    A user has only one upload at a time (`429 rate_limited`). When too many
    users upload at once, the request waits up to 10 seconds, and then the
    answer is `503 service_unavailable`. Both have a `Retry-After` header.

    Args:
        plan_user: The user who uploads.
        letter_upload: The key and the files, read after the access checks, or
            the letter that the key already has.
        database_session: The session of the request.
        clock: Gives the time of the upload.
        storage_adapter: Stores the encrypted files.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the files and the letter chat.
        task_sender: Sends the background task.

    Returns:
        The new letter, or the one that the same key made before.
    """
    letter = letter_upload.earlier_letter
    if letter is None:
        letter = await service.upload_letter(
            database_session,
            user_id=plan_user.user.id,
            upload_key=letter_upload.upload_key,
            file_contents=letter_upload.file_contents,
            clock=clock,
            storage_adapter=storage_adapter,
            encryption_keys=encryption_keys,
            task_sender=task_sender,
        )
    # The letter of an earlier upload can be ready, and then it has its chat.
    return await build_letter_response(
        database_session,
        letter,
        user_id=plan_user.user.id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.post(
    "/letters/composed",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_composed_letter",
    responses={
        404: describe_problem_answer("The user has no case with this id."),
        409: describe_problem_answer(
            "The authority of the case is not active any more, or the key belongs "
            "to an upload."
        ),
    },
)
async def create_composed_letter(
    plan_user: PlanUser,
    composed_letter_create_request: ComposedLetterCreateRequest,
    request_key: Annotated[
        UUID,
        Header(
            alias=UPLOAD_KEY_HEADER_NAME,
            description="A random UUID for this new letter. A second request with "
            "the same key gets the letter of the first one.",
        ),
    ],
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> LetterResponse:
    """Start a letter to the authority of a case (API_DESIGN §4.5).

    Access: Plan user. The letter has no pages and is `ready` at once. Its header
    has the current contact and numbers of the case and is confirmed. The letter
    counts for the monthly limit like an uploaded one, in total or for the
    authority (`403 transaction_limit_reached`). It never changes the case.

    The header `Idempotency-Key` makes the request safe to send twice. A second
    request with the same key gets the letter of the first one: nothing new is
    saved, and nothing counts again. One key works for an upload or for a letter
    from a case, never for both (`409 invalid_state`).

    Args:
        plan_user: The user who writes the letter.
        composed_letter_create_request: The case.
        request_key: The key of the request.
        database_session: The session of the request.
        clock: Gives the time that decides the month of the limit.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the case and the header.

    Returns:
        The new letter, or the one that the same key made before.
    """
    user_id = plan_user.user.id
    letter = await composed_letter_service.create_composed_letter(
        database_session,
        user_id=user_id,
        case_id=composed_letter_create_request.case_id,
        request_key=request_key,
        encryption_keys=encryption_keys,
        clock=clock,
    )
    return await build_letter_response(
        database_session,
        letter,
        user_id=user_id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.get("/letters", operation_id="list_letters")
async def list_letters(
    current_user: CurrentUser,
    pagination: Annotated[PaginationParameters, Depends(get_pagination_parameters)],
    database_session: DatabaseSession,
    upload_key: Annotated[
        UUID | None,
        Query(description="Only the letter of this upload, with all its files."),
    ] = None,
) -> PaginatedResponse[LetterListItemResponse]:
    """Show the letter history, the newest letter first (API_DESIGN §4.5).

    Access: User, also with a read-only account. The list has only the letters
    of this user, in every status.

    With `upload_key` it has only the letter that came with this
    `Idempotency-Key` and has all its files. So the frontend can look whether
    an upload arrived after it has lost the connection.

    Args:
        current_user: The user who asks.
        pagination: The page number and the page size.
        database_session: The session of the request.
        upload_key: The key of one upload, or nothing for all letters.

    Returns:
        One page of the letters.
    """
    letters, total_items = await service.list_letters(
        database_session,
        user_id=current_user.user.id,
        pagination=pagination,
        upload_key=upload_key,
    )
    items = [
        LetterListItemResponse.model_validate(letter, from_attributes=True)
        for letter in letters
    ]
    return PaginatedResponse[LetterListItemResponse].create(
        items, total_items, pagination
    )


@router.get(
    "/letters/{letter_id}",
    operation_id="get_letter",
    responses={404: describe_problem_answer("The user has no letter with this id.")},
)
async def get_letter(
    letter_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> LetterResponse:
    """Show one letter of the user (API_DESIGN §4.5).

    Access: User, also with a read-only account. The frontend asks again while
    the status is `queued` or `processing`, or while an answer in
    `explanation_chat` is open. A letter of another user, a deleted letter and
    an unknown id give the same `404 not_found`.

    Args:
        letter_id: The letter.
        current_user: The user who asks.
        database_session: The session of the request.
        clock: Gives the time for the limit of the plan.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the letter chat.

    Returns:
        The letter.
    """
    user_id = current_user.user.id
    letter = await service.get_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    return await build_letter_response(
        database_session,
        letter,
        user_id=user_id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.patch(
    "/letters/{letter_id}",
    operation_id="update_letter",
    responses={
        404: describe_problem_answer("The user has no letter with this id."),
        409: describe_problem_answer("The letter is not ready."),
    },
)
async def update_letter(
    letter_id: UUID,
    letter_update_request: LetterUpdateRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> LetterResponse:
    """Correct the deadline of a letter (API_DESIGN §4.5).

    Access: User, also with a read-only account. A date sets the deadline of
    the user, `null` removes it, and an empty body changes nothing. The date of
    the AI always stays. A letter that is not ready gives `409 invalid_state`.
    The reminders of the letter follow the valid deadline at once.

    Args:
        letter_id: The letter.
        letter_update_request: The changes.
        current_user: The user who asks.
        database_session: The session of the request.
        clock: Gives the day of today for the reminders.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the letter chat.

    Returns:
        The letter after the change.
    """
    user_id = current_user.user.id
    letter = await service.update_letter(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        is_deadline_sent="user_deadline" in letter_update_request.model_fields_set,
        user_deadline=letter_update_request.user_deadline,
        clock=clock,
    )
    return await build_letter_response(
        database_session,
        letter,
        user_id=user_id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.delete(
    "/letters/{letter_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    operation_id="delete_letter",
    responses={404: describe_problem_answer("The user has no letter with this id.")},
)
async def delete_letter(
    letter_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    storage_adapter: Annotated[StorageAdapter, Depends(get_storage_adapter)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> None:
    """Delete a letter with everything that belongs to it (API_DESIGN §4.5).

    Access: User, also with a read-only account. It works in every status and
    cannot be undone. The transaction stays, so the letter still counts for its
    month. All data exports of the user end, because they have a copy of the
    letter. A letter of another user, a letter that is deleted already and an
    unknown id give the same `404 not_found`.

    Args:
        letter_id: The letter.
        current_user: The user who asks.
        database_session: The session of the request.
        storage_adapter: Deletes the files of the data exports.
        task_sender: Sends the task that deletes the files of the letter.
        clock: Gives the end time of the data exports.
    """
    await service.delete_letter(
        database_session,
        user_id=current_user.user.id,
        letter_id=letter_id,
        storage_adapter=storage_adapter,
        task_sender=task_sender,
        clock=clock,
    )


@router.get(
    "/letters/{letter_id}/header",
    operation_id="get_letter_header",
    responses={
        404: describe_problem_answer("The user has no letter with this id."),
        409: describe_problem_answer("The letter is not ready, or it has no header."),
    },
)
async def get_letter_header(
    letter_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
) -> LetterHeaderResponse:
    """Show the header of a letter with all its versions (API_DESIGN §4.5).

    Access: User, also with a read-only account. `current` is the newest
    confirmed version, or version 1 while nothing is confirmed.

    Args:
        letter_id: The letter.
        current_user: The user who asks.
        database_session: The session of the request.
        encryption_keys: The keys for the headers.

    Returns:
        The current version and all versions, the newest first.
    """
    versions = await header_service.list_header_versions(
        database_session,
        user_id=current_user.user.id,
        letter_id=letter_id,
        encryption_keys=encryption_keys,
    )
    items = [
        LetterHeaderVersionResponse.model_validate(version, from_attributes=True)
        for version in versions
    ]
    # Only version 1 can be unconfirmed, so the newest version is the current one.
    return LetterHeaderResponse(current=items[0], items=items)


@router.post(
    "/letters/{letter_id}/header/confirmation",
    operation_id="confirm_letter_header",
    responses={
        404: describe_problem_answer("The user has no letter with this id."),
        409: describe_problem_answer(
            "A version is confirmed already (`header_already_confirmed`), the letter "
            "is not ready, or it has no header."
        ),
    },
)
async def confirm_letter_header(
    letter_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    case_reference_hash_key: Annotated[
        SecretBytes, Depends(get_case_reference_hash_key)
    ],
) -> LetterHeaderVersionResponse:
    """Confirm the header that the AI found (API_DESIGN §4.5).

    Access: User, also with a read-only account. It works once. After a
    correction there is a confirmed version, so it gives
    `409 header_already_confirmed`. The confirmed header updates the cases.

    Args:
        letter_id: The letter.
        current_user: The user who asks.
        database_session: The session of the request.
        clock: Gives the time of the confirmation.
        encryption_keys: The keys for the header and the cases.
        case_reference_hash_key: The key that finds a case by its number.

    Returns:
        The confirmed version.
    """
    version = await header_service.confirm_header(
        database_session,
        user_id=current_user.user.id,
        letter_id=letter_id,
        encryption_keys=encryption_keys,
        case_reference_hash_key=case_reference_hash_key,
        clock=clock,
    )
    return LetterHeaderVersionResponse.model_validate(version, from_attributes=True)


@router.post(
    "/letters/{letter_id}/header/versions",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_letter_header_version",
    responses={
        404: describe_problem_answer("The user has no letter with this id."),
        409: describe_problem_answer(
            "The letter has 100 versions (`header_version_limit_reached`), it is not "
            "ready, or it has no header."
        ),
    },
)
async def create_letter_header_version(
    letter_id: UUID,
    request_body: LetterHeaderVersionCreateRequest,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    case_reference_hash_key: Annotated[
        SecretBytes, Depends(get_case_reference_hash_key)
    ],
) -> LetterHeaderVersionResponse:
    """Save a corrected header as a new version (API_DESIGN §4.5).

    Access: User, also with a read-only account. The new version is confirmed at
    once, also before the first confirmation. Every field is required, and
    `null` means "not known". The deadlines are copied from the version before;
    a sent `deadlines` gives `422 validation_failed`. The new header updates the
    cases.

    Args:
        letter_id: The letter.
        request_body: The whole corrected header.
        current_user: The user who asks.
        database_session: The session of the request.
        clock: Gives the time of the confirmation.
        encryption_keys: The keys for the header and the cases.
        case_reference_hash_key: The key that finds a case by its number.

    Returns:
        The new version.
    """
    version = await header_service.create_header_version(
        database_session,
        user_id=current_user.user.id,
        letter_id=letter_id,
        header_request=request_body.header,
        encryption_keys=encryption_keys,
        case_reference_hash_key=case_reference_hash_key,
        clock=clock,
    )
    return LetterHeaderVersionResponse.model_validate(version, from_attributes=True)


@router.post(
    "/letters/{letter_id}/pages/{letter_page_id}/download-token",
    operation_id="create_letter_page_download_token",
    responses={
        404: describe_problem_answer("The user has no such page in this letter."),
        409: describe_problem_answer(
            "The page is not scanned for malware, or browsers cannot show it."
        ),
    },
)
async def create_letter_page_download_token(
    letter_id: UUID,
    letter_page_id: UUID,
    current_user: CurrentUser,
    database_session: DatabaseSession,
    download_token_store: Annotated[
        DownloadTokenStore, Depends(get_download_token_store)
    ],
    clock: Annotated[Clock, Depends(get_clock)],
) -> DownloadTokenResponse:
    """Create a one-time link to view an original page (API_DESIGN §1.8, §4.5).

    Access: User, also with a read-only account. The browser shows the file and
    does not save it. A page of another letter, a page of another user and an
    unknown id give the same `404 not_found`. A page that was not scanned for
    malware, or that is a HEIC image, gives `409 invalid_state`.

    Args:
        letter_id: The letter.
        letter_page_id: The page of this letter.
        current_user: The user who asks.
        database_session: The session of the request.
        download_token_store: Stores the token.
        clock: Gives the end time of the token.

    Returns:
        The path of the download and its end time.
    """
    return await service.create_page_download_token(
        database_session,
        user_id=current_user.user.id,
        letter_id=letter_id,
        letter_page_id=letter_page_id,
        download_token_store=download_token_store,
        clock=clock,
    )


@router.post(
    "/letters/{letter_id}/explanation/chat-messages",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="send_explanation_chat_message",
    dependencies=[ChatRateLimit],
    responses={
        403: describe_problem_answer(
            "The letter has all questions of the plan "
            "(`chat_message_limit_reached`), it has used all its AI work "
            "(`letter_usage_limit_reached`), or the account is read-only."
        ),
        404: describe_problem_answer("The user has no letter with this id."),
        409: describe_problem_answer(
            "The letter is not ready, it was made from a case, or the previous "
            "answer is not finished."
        ),
    },
)
async def send_explanation_chat_message(
    letter_id: UUID,
    request_body: ReplyChatMessageCreateRequest,
    plan_user: PlanUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> LetterResponse:
    """Send a question to the letter chat (API_DESIGN §4.5).

    Access: Plan user, with the chat rate limit. The question is saved with an
    empty answer that is `queued`; the background work writes it. Ask for the
    letter until the answer in `explanation_chat` is `ready` or `failed`.

    This chat explains the letter and never changes the reply. So it does not
    depend on the state of the reply, and an open answer in the reply chat does
    not stop it. The text has the same rules as in the reply chat. The questions
    of both chats of a letter count together. A refused question is not saved
    and not counted.

    Args:
        letter_id: The letter.
        request_body: The question.
        plan_user: The user who asks, with a current plan.
        database_session: The session of the request.
        clock: Gives the time for the limit of the plan.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the texts.
        task_sender: Starts the background work after the commit.

    Returns:
        The letter with the new question and its waiting answer.
    """
    user_id = plan_user.user.id
    now = clock.now()
    await explanation_chat_question_service.send_explanation_chat_question(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        question_text=request_body.message_text,
        now=now,
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
        task_sender=task_sender,
    )
    letter = await service.get_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    return await build_letter_response(
        database_session,
        letter,
        user_id=user_id,
        now=now,
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )


@router.post(
    "/letters/{letter_id}/explanation/chat-messages/{chat_message_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="retry_explanation_chat_message",
    dependencies=[ChatRateLimit],
    responses={
        403: describe_problem_answer(
            "The letter has used all its AI work (`letter_usage_limit_reached`), or "
            "the account is read-only."
        ),
        404: describe_problem_answer(
            "The user has no such message in the letter chat of this letter."
        ),
        409: describe_problem_answer(
            "This is not a failed answer at the end of the chat, the letter is not "
            "ready, or it was made from a case."
        ),
    },
)
async def retry_explanation_chat_message(
    letter_id: UUID,
    chat_message_id: UUID,
    plan_user: PlanUser,
    database_session: DatabaseSession,
    clock: Annotated[Clock, Depends(get_clock)],
    letter_usage_limit: Annotated[LetterUsageLimit, Depends(get_letter_usage_limit)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> LetterResponse:
    """Try a failed answer of the letter chat again (API_DESIGN §4.5).

    Access: Plan user, with the chat rate limit. Only the last message of the
    chat can be tried again, and only when it is a `failed` answer. A retry is
    no new question: it is not counted, and it is possible at the limit of the
    plan. It is refused when the letter has used all its AI work.

    Args:
        letter_id: The letter.
        chat_message_id: The failed answer.
        plan_user: The user who asks, with a current plan.
        database_session: The session of the request.
        clock: Gives the time for the limit of the plan.
        letter_usage_limit: How much AI work one letter may use.
        encryption_keys: The keys for the texts.
        task_sender: Starts the background work after the commit.

    Returns:
        The letter; the answer is `queued` again.
    """
    user_id = plan_user.user.id
    await explanation_chat_question_service.retry_explanation_chat_answer(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        chat_message_id=chat_message_id,
        letter_usage_limit=letter_usage_limit,
        task_sender=task_sender,
    )
    letter = await service.get_letter(
        database_session, user_id=user_id, letter_id=letter_id
    )
    return await build_letter_response(
        database_session,
        letter,
        user_id=user_id,
        now=clock.now(),
        letter_usage_limit=letter_usage_limit,
        encryption_keys=encryption_keys,
    )
