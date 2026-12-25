"""Dependencies of the `letters` routes (RULES §4.1)."""

from typing import Annotated

from fastapi import Depends, Request

from app.core.database import commit_and_run_after_commit_callbacks
from app.core.dependencies import DatabaseSession, PlanUser, UploadRateLimit
from app.core.uploaded_file_checks import MAX_UPLOADED_FILES
from app.core.uploaded_form import read_uploaded_files
from app.features.letters.constants import LETTER_PAGES_FIELD_NAME


async def read_letter_files(
    request: Request,
    plan_user: PlanUser,
    _upload_rate_limit: Annotated[None, UploadRateLimit],
    database_session: DatabaseSession,
) -> list[bytes]:
    """Read the files of a letter upload, but only after all access checks.

    The two checks are parameters, so FastAPI runs them first. A refused
    request sends its answer before one byte of the body is read.

    Args:
        request: The request; nothing has read its body yet.
        plan_user: Only here so that the access check runs first.
        _upload_rate_limit: Only here so that the rate limit runs first.
        database_session: The session of the access checks.

    Returns:
        The bytes of each file, in the order of the form.

    Raises:
        RequestValidationError: The form has no file or another field.
        TooManyPagesError: The form has more than 10 files.
        MalformedFormError: The form is broken or cut off.
    """
    # A slow client can need minutes for 30 MB. The transaction of the access
    # checks ends here, so such a client holds no database connection and no
    # lock on its user row.
    await commit_and_run_after_commit_callbacks(database_session)
    return await read_uploaded_files(
        request,
        field_name=LETTER_PAGES_FIELD_NAME,
        maximum_file_count=MAX_UPLOADED_FILES,
    )


UploadedLetterFiles = Annotated[list[bytes], Depends(read_letter_files)]
