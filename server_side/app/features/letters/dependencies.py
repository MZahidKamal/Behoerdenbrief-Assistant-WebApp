"""Dependencies of the `letters` routes (RULES §4.1)."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request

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
from app.features.letters.constants import (
    LETTER_BODY_TIMEOUT_SECONDS,
    LETTER_PAGES_FIELD_NAME,
)


async def read_letter_files(
    request: Request,
    plan_user: PlanUser,
    _upload_rate_limit: Annotated[None, UploadRateLimit],
    database_session: DatabaseSession,
    upload_places: Annotated[UploadPlaces, Depends(get_upload_places)],
) -> AsyncIterator[list[bytes]]:
    """Read the files of a letter upload, but only after all access checks.

    The two checks are parameters, so FastAPI runs them first. A refused
    request sends its answer before one byte of the body is read.

    The upload has one of the few upload places from the first byte until the
    route has stored the files or has failed. So the memory stays limited.

    Args:
        request: The request; nothing has read its body yet.
        plan_user: The user who uploads. The access check runs first.
        _upload_rate_limit: Only here so that the rate limit runs first.
        database_session: The session of the access checks.
        upload_places: The places for uploads at the same time.

    Yields:
        The bytes of each file, in the order of the form.

    Raises:
        UploadAlreadyRunningError: The user has another upload.
        NoFreeUploadPlaceError: All places stayed taken.
        RequestValidationError: The form has no file or another field.
        TooManyPagesError: The form has more than 10 files.
        MalformedFormError: The form is broken or cut off.
        UploadTimeoutError: The body did not arrive in time.
    """
    user_id = plan_user.user.id

    # The transaction of the access checks ends here. So a request that waits
    # for a place, or for a slow client, holds no database connection and no
    # lock on its user row.
    await commit_and_run_after_commit_callbacks(database_session)
    async with upload_places.hold_place(user_id):
        yield await read_uploaded_files(
            request,
            field_name=LETTER_PAGES_FIELD_NAME,
            maximum_file_count=MAX_UPLOADED_FILES,
            maximum_seconds=LETTER_BODY_TIMEOUT_SECONDS,
        )


# With the scope "function" the place is free before the answer is sent. With
# the default scope, a client that reads its answer slowly would keep it.
UploadedLetterFiles = Annotated[
    list[bytes], Depends(read_letter_files, scope="function")
]
