"""Dependencies of the `letters` routes (RULES §4.1)."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request

from app.core.database import commit_and_run_after_commit_callbacks
from app.core.dependencies import (
    DatabaseSession,
    PlanUser,
    UploadRateLimit,
    get_upload_places,
)
from app.core.upload_places import UploadPlaces
from app.core.uploaded_file_checks import MAX_UPLOADED_FILES
from app.core.uploaded_form import read_uploaded_files
from app.features.letters import service
from app.features.letters.constants import (
    LETTER_BODY_TIMEOUT_SECONDS,
    LETTER_PAGES_FIELD_NAME,
    UPLOAD_KEY_HEADER_NAME,
)
from app.features.letters.service import LetterDetails


@dataclass(frozen=True, kw_only=True)
class LetterUpload:
    """What an upload request brings after its checks.

    Attributes:
        upload_key: The random key of the upload. It is never logged.
        file_contents: The bytes of each file, in the order of the form.
        earlier_letter: The letter that an earlier request with this key has
            made. Then there are no files, and nothing new may be saved.
    """

    upload_key: UUID
    file_contents: Sequence[bytes] = ()
    earlier_letter: LetterDetails | None = None


async def read_letter_upload(
    request: Request,
    plan_user: PlanUser,
    _upload_rate_limit: Annotated[None, UploadRateLimit],
    upload_key: Annotated[
        UUID,
        Header(
            alias=UPLOAD_KEY_HEADER_NAME,
            description="A random UUID for this list of files. A second request "
            "with the same key gets the letter of the first one.",
        ),
    ],
    database_session: DatabaseSession,
    upload_places: Annotated[UploadPlaces, Depends(get_upload_places)],
) -> AsyncIterator[LetterUpload]:
    """Read the files of a letter upload, but only after all access checks.

    The two checks are parameters, so FastAPI runs them first. A refused
    request, also one without a good key, sends its answer before one byte of
    the body is read.

    The upload has one of the few upload places from the first byte until the
    route has stored the files or has failed. So the memory stays limited.

    Args:
        request: The request; nothing has read its body yet.
        plan_user: The user who uploads. The access check runs first.
        _upload_rate_limit: Only here so that the rate limit runs first.
        upload_key: The random key of the upload.
        database_session: The session of the access checks.
        upload_places: The places for uploads at the same time.

    Yields:
        The files, or the letter that this key already has.

    Raises:
        LetterKeyInUseError: The key belongs to a letter from a case.
        UploadAlreadyRunningError: The user has another upload, or the one with
            this key still runs.
        NoFreeUploadPlaceError: All places stayed taken.
        RequestValidationError: The form has no file or another field.
        TooManyPagesError: The form has more than 10 files.
        MalformedFormError: The form is broken or cut off.
        UploadTimeoutError: The body did not arrive in time.
    """
    user_id = plan_user.user.id
    earlier_letter = await service.find_letter_of_upload(
        database_session, user_id=user_id, upload_key=upload_key
    )

    # The transaction of the access checks ends here. So a request that waits
    # for a place, or for a slow client, holds no database connection and no
    # lock on its user row.
    await commit_and_run_after_commit_callbacks(database_session)
    if earlier_letter is not None:
        yield LetterUpload(upload_key=upload_key, earlier_letter=earlier_letter)
        return

    async with upload_places.hold_place(user_id):
        file_contents = await read_uploaded_files(
            request,
            field_name=LETTER_PAGES_FIELD_NAME,
            maximum_file_count=MAX_UPLOADED_FILES,
            maximum_seconds=LETTER_BODY_TIMEOUT_SECONDS,
        )
        yield LetterUpload(upload_key=upload_key, file_contents=file_contents)


# With the scope "function" the place is free before the answer is sent. With
# the default scope, a client that reads its answer slowly would keep it.
ReadLetterUpload = Annotated[
    LetterUpload, Depends(read_letter_upload, scope="function")
]
