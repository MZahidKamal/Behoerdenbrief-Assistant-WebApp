"""The logic of the `downloads` feature: one token gives one file, once."""

import logging

from app.core.date_and_time import Clock
from app.core.download_tokens import (
    DownloadTokenStore,
    FileDownload,
    take_file_download,
)
from app.core.encryption import EncryptionKeys
from app.core.file_storage import read_encrypted_file
from app.features.downloads.exceptions import (
    DownloadStorageUnavailableError,
    DownloadTokenInvalidError,
)
from app.integrations.storage.base import (
    StorageAdapter,
    StorageFileNotFoundError,
    StorageUnavailableError,
)

logger = logging.getLogger(__name__)


async def read_file_for_download_token(
    download_token: str,
    *,
    download_token_store: DownloadTokenStore,
    storage_adapter: StorageAdapter,
    encryption_keys: EncryptionKeys,
    clock: Clock,
) -> tuple[FileDownload, bytes]:
    """Use up a download token and read its file.

    The token is taken first. So it is used up also when the storage fails
    after that, and two requests can never both get the file.

    A file that cannot be decrypted and a request that the storage refuses are
    mistakes on our side. They are not caught here, so the answer is
    `500 internal_error`, and the log has a line.

    Args:
        download_token: The token from the path. It can be any text.
        download_token_store: Holds the values of the tokens.
        storage_adapter: Reads the encrypted file.
        encryption_keys: The keys for the file.
        clock: Gives the time now, for the end time of the token.

    Returns:
        What the token stands for, and the decrypted bytes of the file.

    Raises:
        DownloadTokenInvalidError: The token is not valid, or its file does
            not exist any more.
        DownloadTokenStoreUnavailableError: The token store cannot be reached.
        DownloadStorageUnavailableError: The file storage cannot be reached.
    """
    file_download = await take_file_download(
        download_token, download_token_store=download_token_store, clock=clock
    )
    if file_download is None:
        raise DownloadTokenInvalidError
    try:
        file_content = await read_encrypted_file(
            file_download.bucket,
            file_download.storage_path,
            storage_adapter=storage_adapter,
            encryption_keys=encryption_keys,
        )
    except StorageFileNotFoundError as error:
        # The path holds the ids of the user and the letter, so only the
        # bucket is in the log line.
        logger.info(
            "The file of a download token does not exist.",
            extra={"bucket_name": file_download.bucket.value},
        )
        raise DownloadTokenInvalidError from error
    except StorageUnavailableError as error:
        raise DownloadStorageUnavailableError from error
    return file_download, file_content
