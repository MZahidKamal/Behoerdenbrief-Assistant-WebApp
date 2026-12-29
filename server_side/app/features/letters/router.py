"""Routes of the `letters` feature (API_DESIGN §4.5).

The app includes this router with the prefix `/api/v1`.
"""

from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.background_task_sender import BackgroundTaskSender
from app.core.date_and_time import Clock
from app.core.dependencies import (
    CurrentUser,
    DatabaseSession,
    PlanUser,
    get_background_task_sender,
    get_clock,
    get_download_token_store,
    get_encryption_keys,
    get_storage_adapter,
)
from app.core.download_tokens import DownloadTokenResponse, DownloadTokenStore
from app.core.encryption import EncryptionKeys
from app.core.exceptions import describe_problem_answer
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.core.uploaded_file_checks import MAX_UPLOADED_FILES
from app.features.letters import service
from app.features.letters.constants import LETTER_PAGES_FIELD_NAME
from app.features.letters.dependencies import ReadLetterUpload
from app.features.letters.schemas import (
    LetterListItemResponse,
    LetterResponse,
    LetterUpdateRequest,
)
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
        encryption_keys: The keys for the files.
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
    return LetterResponse.model_validate(letter, from_attributes=True)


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
    letter_id: UUID, current_user: CurrentUser, database_session: DatabaseSession
) -> LetterResponse:
    """Show one letter of the user (API_DESIGN §4.5).

    Access: User, also with a read-only account. The frontend asks again while
    the status is `queued` or `processing`. A letter of another user, a deleted
    letter and an unknown id give the same `404 not_found`.

    Args:
        letter_id: The letter.
        current_user: The user who asks.
        database_session: The session of the request.

    Returns:
        The letter.
    """
    letter = await service.get_letter(
        database_session, user_id=current_user.user.id, letter_id=letter_id
    )
    return LetterResponse.model_validate(letter, from_attributes=True)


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

    Returns:
        The letter after the change.
    """
    letter = await service.update_letter(
        database_session,
        user_id=current_user.user.id,
        letter_id=letter_id,
        is_deadline_sent="user_deadline" in letter_update_request.model_fields_set,
        user_deadline=letter_update_request.user_deadline,
        clock=clock,
    )
    return LetterResponse.model_validate(letter, from_attributes=True)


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
