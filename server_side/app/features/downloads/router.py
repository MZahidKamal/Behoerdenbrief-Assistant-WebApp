"""The download route (API_DESIGN §4.7, SECURITY §7)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.date_and_time import Clock
from app.core.dependencies import (
    get_clock,
    get_download_token_store,
    get_encryption_keys,
    get_storage_adapter,
)
from app.core.download_tokens import FILE_NAME_ENDINGS, DownloadTokenStore
from app.core.encryption import EncryptionKeys
from app.core.exceptions import describe_problem_answer
from app.features.downloads import service
from app.integrations.storage.base import StorageAdapter

router = APIRouter(tags=["downloads"])


@router.get(
    "/downloads/{download_token}",
    operation_id="download_file",
    response_class=Response,
    responses={
        200: {
            "description": "The whole file.",
            "content": {
                content_type: {"schema": {"type": "string", "format": "binary"}}
                for content_type in FILE_NAME_ENDINGS
            },
        },
        404: describe_problem_answer(
            "`download_token_invalid`: the token is unknown, expired or used, or "
            "its file does not exist any more."
        ),
        # Any text is accepted as a token, so there is no `422`. This entry
        # also stops FastAPI from documenting one.
        "4XX": describe_problem_answer("Another refusal, such as `rate_limited`."),
        500: describe_problem_answer("`internal_error`: the file cannot be read."),
        503: describe_problem_answer(
            "`service_unavailable`: the token store or the file storage is down."
        ),
    },
)
async def download_file(
    download_token: str,
    download_token_store: Annotated[
        DownloadTokenStore, Depends(get_download_token_store)
    ],
    storage_adapter: Annotated[StorageAdapter, Depends(get_storage_adapter)],
    encryption_keys: Annotated[EncryptionKeys, Depends(get_encryption_keys)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Response:
    """Give out one file for a one-time download token (API_DESIGN §4.7).

    Access: Public. The token is the permission: it works once, for 15
    minutes, for one file. The whole file comes in one answer, also when a
    `Range` header asks for a part, because a second request would find a used
    token.

    Args:
        download_token: The token from the `download_url`.
        download_token_store: Holds the values of the tokens.
        storage_adapter: Reads the encrypted file.
        encryption_keys: The keys for the file.
        clock: Gives the time now.

    Returns:
        The decrypted file, to show (`inline`) or to save (`attachment`).
    """
    file_download, file_content = await service.read_file_for_download_token(
        download_token,
        download_token_store=download_token_store,
        storage_adapter=storage_adapter,
        encryption_keys=encryption_keys,
        clock=clock,
    )

    # The file name has only safe characters: `FileDownload` checks it, so it
    # cannot change this header (MEMORY D-215).
    return Response(
        file_content,
        media_type=file_download.content_type,
        headers={
            "Content-Disposition": (
                f'{file_download.disposition}; filename="{file_download.file_name}"'
            ),
            "Accept-Ranges": "none",
        },
    )
