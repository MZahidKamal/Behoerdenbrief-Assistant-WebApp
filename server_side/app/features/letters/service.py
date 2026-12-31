"""Business rules of the `letters` feature (ARCHITECTURE §7.1, API_DESIGN §4.5)."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import partial
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import commit_and_run_after_commit_callbacks, run_after_commit
from app.core.date_and_time import Clock, get_berlin_calendar_day
from app.core.download_tokens import (
    FILE_NAME_ENDINGS,
    DownloadDisposition,
    DownloadTokenResponse,
    DownloadTokenStore,
    FileDownload,
    create_download_token,
)
from app.core.encryption import EncryptionKeys
from app.core.file_storage import (
    build_personal_file_path,
    store_encrypted_file_at_path,
)
from app.core.pagination import PaginationParameters
from app.core.upload_places import UploadAlreadyRunningError
from app.core.uploaded_file_checks import CheckedFile, check_uploaded_files
from app.features.authorities import service as authorities_service
from app.features.authorities.service import AuthoritySummary
from app.features.cases import service as cases_service
from app.features.file_deletion import service as file_deletion_service
from app.features.letters import header_repository, repository
from app.features.letters.constants import (
    ERROR_CODES_AFTER_MALWARE_SCAN,
    LETTER_STORAGE_TIMEOUT_SECONDS,
    PROCESS_LETTER_TASK_NAME,
    RETRYABLE_LETTER_ERROR_CODES,
    STEPS_AFTER_MALWARE_SCAN,
    LetterKind,
    LetterPageContentType,
    LetterProcessingStatus,
)
from app.features.letters.exceptions import (
    InvalidLetterStateError,
    LetterKeyInUseError,
    LetterNotFoundError,
    LetterStorageUnavailableError,
    PageCannotBeShownError,
)
from app.features.letters.models import Letter
from app.features.letters.repository import NewLetterPage
from app.features.notifications import service as notifications_service
from app.features.replies import service as replies_service
from app.features.replies.service import LatestReplyVersion
from app.features.transactions import service as transactions_service
from app.features.users import data_export_service
from app.features.users import service as users_service
from app.integrations.storage.base import (
    StorageAdapter,
    StorageAdapterError,
    StorageBucket,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class LetterDeadline:
    """The deadline of a letter: from the AI, from the user, and the valid one."""

    extracted_deadline: date | None
    user_deadline: date | None
    effective_deadline: date | None


@dataclass(frozen=True, kw_only=True)
class LetterPageSummary:
    """One page of a letter, without its place in the storage."""

    id: UUID
    page_number: int
    content_type: str


@dataclass(frozen=True, kw_only=True)
class LetterDetails:
    """One letter as its owner sees it (API_DESIGN §4.5)."""

    id: UUID
    authority: AuthoritySummary | None
    transaction_number: str
    processing_status: str
    processing_step: str | None
    error_code: str | None
    is_retryable: bool
    authority_recognition_confidence: str | None
    authority_changed_by_user_at: datetime | None
    letter_kind: str
    letter_date: date | None
    is_header_confirmed: bool
    deadline: LetterDeadline
    pages: tuple[LetterPageSummary, ...]
    created_at: datetime


@dataclass(frozen=True, kw_only=True)
class LetterListItem:
    """One letter in the history of its owner (API_DESIGN §4.5)."""

    id: UUID
    authority: AuthoritySummary | None
    transaction_number: str
    processing_status: str
    effective_deadline: date | None
    reply_needed: bool | None
    latest_version_number: int | None
    is_sent: bool
    created_at: datetime


async def find_letter_of_upload(
    database_session: AsyncSession, *, user_id: UUID, upload_key: UUID
) -> LetterDetails | None:
    """Find the letter that an earlier request with this key has made.

    Args:
        database_session: The session of the current request.
        user_id: The user who uploads. The key of another user is unknown.
        upload_key: The key of the upload.

    Returns:
        The letter with all its files. `None` when the upload may go on: there
        is no letter with this key, or the server died during its upload.

    Raises:
        LetterKeyInUseError: The key belongs to a letter from a case.
        UploadAlreadyRunningError: The earlier upload can still be running, for
            example in another server process.
    """
    letter_and_age = await repository.find_letter_with_upload_key(
        database_session, user_id, upload_key
    )
    if letter_and_age is None:
        return None
    letter, is_older_than_longest_upload = letter_and_age
    # A letter from a case has no files, so it would look like a dead upload.
    if letter.letter_kind != LetterKind.UPLOADED:
        raise LetterKeyInUseError
    if letter.files_stored_at is not None:
        return await _build_letter_details(database_session, letter)
    if is_older_than_longest_upload:
        return None
    raise UploadAlreadyRunningError


async def upload_letter(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    upload_key: UUID,
    file_contents: Sequence[bytes],
    clock: Clock,
    storage_adapter: StorageAdapter,
    encryption_keys: EncryptionKeys,
    task_sender: BackgroundTaskSender,
) -> LetterDetails:
    """Check and save a new letter and start the work on it (PRD U-01, B-07).

    The rows are saved before the files. So every stored file has a row that
    names it, and no database lock waits for the storage.

    A key gives only one letter. When another request was faster with the same
    key, this one saves nothing and stores nothing.

    Args:
        database_session: The session of the request, with no open transaction.
        user_id: The user who uploads.
        upload_key: The key of the upload.
        file_contents: The files in the order of the upload.
        clock: Gives the time that decides the month of the limit.
        storage_adapter: Stores the encrypted files.
        encryption_keys: The keys for the files.
        task_sender: Sends the task for the background work.

    Returns:
        The new letter, whose work waits in the queue, or the letter that
        another request with this key has made.

    Raises:
        UploadedFileError: A file is not allowed.
        LetterKeyInUseError: The key belongs to a letter from a case.
        UploadAlreadyRunningError: Another request with this key still runs.
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
        AccountReadOnlyError: The plan of the user has ended meanwhile.
        TransactionLimitReachedError: The monthly limit is used up.
        LetterStorageUnavailableError: The files could not be stored. Nothing
            of the letter is left, and it does not count.
        LetterNotFoundError: The user deleted the letter during the upload, or
            a new upload has taken over its key.
    """
    # Reading a PDF keeps the processor busy, so it runs in a thread.
    checked_files = await asyncio.to_thread(check_uploaded_files, file_contents)

    saved_rows = await _save_letter_rows(
        database_session,
        user_id,
        upload_key,
        checked_files,
        file_key_version=encryption_keys.current_version,
        now=clock.now(),
    )
    if saved_rows is None:
        # Another request saved this key while the body arrived.
        existing_letter = await find_letter_of_upload(
            database_session, user_id=user_id, upload_key=upload_key
        )
        if existing_letter is None:
            # It failed or was deleted just now. The client can try again.
            raise UploadAlreadyRunningError
        return existing_letter
    letter_id, storage_paths = saved_rows

    # From here on the letter exists. When the files do not arrive, for any
    # reason, it must disappear again.
    are_files_stored = False
    try:
        async with asyncio.timeout(LETTER_STORAGE_TIMEOUT_SECONDS):
            for file_content, storage_path in zip(
                file_contents, storage_paths, strict=True
            ):
                await store_encrypted_file_at_path(
                    file_content,
                    StorageBucket.LETTERS,
                    storage_path,
                    storage_adapter=storage_adapter,
                    encryption_keys=encryption_keys,
                )
        are_files_stored = True
    except (StorageAdapterError, TimeoutError) as error:
        raise LetterStorageUnavailableError from error
    finally:
        if not are_files_stored:
            await _remove_failed_upload(
                database_session, storage_adapter, letter_id, storage_paths
            )

    # The user could have deleted the letter while the files were stored. The
    # deletion did not know the later files, so they are deleted here. A letter
    # that lost its key goes away too, because a new upload makes the letter.
    letter = await repository.set_files_stored(database_session, letter_id, upload_key)
    if letter is None:
        await _remove_failed_upload(
            database_session, storage_adapter, letter_id, storage_paths
        )
        raise LetterNotFoundError

    # When the queue is down, the letter stays `queued` and the answer is the
    # same; a planned job sends the task again (MEMORY D-057, D-274).
    run_after_commit(
        database_session,
        partial(task_sender.send_task, PROCESS_LETTER_TASK_NAME, letter_id),
    )
    return await _build_letter_details(database_session, letter)


async def list_letters(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    pagination: PaginationParameters,
    upload_key: UUID | None = None,
) -> tuple[list[LetterListItem], int]:
    """List the letters of a user, the newest first (API_DESIGN §4.5).

    The number of queries is the same for every page size.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        pagination: Which page the client wants.
        upload_key: Only the letter that came with this key and has all its
            files. `None` lists all letters.

    Returns:
        The letters of this page, and the number of all these letters.
    """
    total_items = await repository.count_letters_of_user(
        database_session, user_id, upload_key
    )
    if pagination.is_beyond_last_page(total_items):
        return [], total_items

    letters = await repository.list_letters_of_user(
        database_session,
        user_id,
        upload_key,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    transaction_numbers = await transactions_service.get_transaction_numbers(
        database_session, [letter.id for letter in letters]
    )
    authorities = await authorities_service.get_authority_summaries(
        database_session, _collect_authority_ids(letters)
    )
    latest_versions = await replies_service.get_latest_versions(
        database_session, [letter.id for letter in letters]
    )
    items = [
        _build_letter_list_item(
            letter,
            _find_authority(letter, authorities),
            transaction_numbers[letter.id],
            latest_versions.get(letter.id),
        )
        for letter in letters
        # A letter that was deleted between two queries has no number any more.
        if letter.id in transaction_numbers
    ]
    return items, total_items


def _build_letter_list_item(
    letter: Letter,
    authority: AuthoritySummary | None,
    transaction_number: str,
    latest_version: LatestReplyVersion | None,
) -> LetterListItem:
    # A letter with no reply, or with only a draft, has no latest version.
    return LetterListItem(
        id=letter.id,
        authority=authority,
        transaction_number=transaction_number,
        processing_status=letter.processing_status,
        effective_deadline=_get_effective_deadline(letter),
        reply_needed=letter.reply_needed,
        latest_version_number=latest_version.version_number if latest_version else None,
        is_sent=latest_version.is_sent if latest_version else False,
        created_at=letter.created_at,
    )


async def get_letter(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> LetterDetails:
    """Read one letter of a user (API_DESIGN §4.5).

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        letter_id: The letter.

    Returns:
        The letter.

    Raises:
        LetterNotFoundError: This user has no letter with this id. The answer
            does not say whether another user has one (API_DESIGN §2.3).
    """
    letter = await repository.find_letter_of_user(database_session, letter_id, user_id)
    if letter is None:
        raise LetterNotFoundError
    return await _build_letter_details(database_session, letter)


async def is_letter_ready(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> bool:
    """Tell whether the work on one letter of a user is finished.

    It loads only the status, so a page can ask often.

    Args:
        database_session: The session of the caller.
        user_id: The user who asks.
        letter_id: The letter.

    Returns:
        `True` for a letter with the status `ready`.

    Raises:
        LetterNotFoundError: This user has no letter with this id. The answer
            does not say whether another user has one (API_DESIGN §2.3).
    """
    processing_status = await repository.find_processing_status_of_user(
        database_session, letter_id, user_id
    )
    if processing_status is None:
        raise LetterNotFoundError
    return processing_status == LetterProcessingStatus.READY


async def lock_ready_letter(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> None:
    """Lock a ready letter of a user until the caller's transaction ends.

    Everything that starts or saves work on the reply of a letter calls it
    first. So two requests check the states and the limit one after the other,
    and a letter is never deleted in the middle. Keep the transaction short:
    never call a model while the letter is locked.

    Args:
        database_session: The session that also saves the change.
        user_id: The user who must own the letter.
        letter_id: The letter.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
    """
    processing_status = await repository.lock_letter_of_user(
        database_session, letter_id, user_id
    )
    if processing_status is None:
        raise LetterNotFoundError
    if processing_status != LetterProcessingStatus.READY:
        raise InvalidLetterStateError(processing_status)


async def has_letter_text(
    database_session: AsyncSession, *, user_id: UUID, letter_id: UUID
) -> bool:
    """Tell whether a letter has a text that an AI step can read.

    A letter that the user has composed is always ready, but it never has a text
    of its own.

    Args:
        database_session: The session of the caller.
        user_id: The user who must own the letter.
        letter_id: The letter.

    Returns:
        False also for a letter of another user.
    """
    return await repository.has_letter_text(database_session, letter_id, user_id)


async def update_letter(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    is_deadline_sent: bool,
    user_deadline: date | None,
    clock: Clock,
) -> LetterDetails:
    """Change the deadline of the user in one letter (PRD E-07).

    The date of the AI is never changed. So the user can always go back to it.
    The reminders follow the valid deadline in the same transaction (PRD N-03).

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        letter_id: The letter.
        is_deadline_sent: `False` when the request does not name the deadline.
            Then nothing changes, because `None` alone means "remove it".
        user_deadline: The new date, or `None` to remove it.
        clock: Gives the current time.

    Returns:
        The letter after the change.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        InvalidLetterStateError: The letter is not ready.
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
    """
    if not is_deadline_sent:
        return await get_letter(database_session, user_id=user_id, letter_id=letter_id)

    # The user comes before the letter in the lock order (MEMORY D-228). So the
    # reminder days cannot change until the new deadline is saved.
    settings = await users_service.lock_notification_settings(
        database_session, user_id, is_shared=True
    )
    is_changed = await repository.set_user_deadline_of_ready_letter(
        database_session,
        letter_id=letter_id,
        user_id=user_id,
        user_deadline=user_deadline,
    )

    # This read also finds out why the change was refused.
    letter = await get_letter(database_session, user_id=user_id, letter_id=letter_id)
    if not is_changed:
        raise InvalidLetterStateError(letter.processing_status)

    # The time is read after the lock, because the wait can go past midnight.
    await notifications_service.update_reminders(
        database_session,
        user_id=user_id,
        deadlines={letter_id: letter.deadline.effective_deadline},
        days_before_deadline=settings.reminder_days_before_deadline,
        today=get_berlin_calendar_day(clock.now()),
    )
    return letter


async def update_reminders_of_user(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    days_before_deadline: Sequence[int],
    clock: Clock,
) -> None:
    """Bring the reminders of all letters into the state of new reminder days.

    Only letters with a deadline after today count (PRD N-03). The number of
    statements is the same for one letter and for a thousand.

    Args:
        database_session: The session of the current request. It holds the lock
            of `users.service.lock_notification_settings` with
            `is_shared=False`, so no deadline changes at the same time.
        user_id: The user who asks.
        days_before_deadline: The new setting of the user.
        clock: Gives the current time.
    """
    today = get_berlin_calendar_day(clock.now())
    deadlines = await repository.list_locked_deadlines_after(
        database_session, user_id, today
    )
    await notifications_service.update_reminders(
        database_session,
        user_id=user_id,
        deadlines=deadlines,
        days_before_deadline=days_before_deadline,
        today=today,
    )


async def delete_letter(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    storage_adapter: StorageAdapter,
    task_sender: BackgroundTaskSender,
    clock: Clock,
) -> None:
    """Delete one letter with everything that belongs to it (PRD H-04).

    It works in every state of the letter. Work that is still running finds no
    letter any more and saves nothing. The record of the transaction stays, so
    the letter still counts for its month. A case that no uploaded letter
    supports any more is deleted too; a composed letter only loses its link.

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        letter_id: The letter.
        storage_adapter: Deletes the files of the data exports.
        task_sender: Sends the task that deletes the files of the letter.
        clock: Gives the end time of the data exports.

    Raises:
        LetterNotFoundError: This user has no letter with this id.
        InvalidTokenError: The account is gone since the check of the token.
        AccountDeletedError: The account was deleted since then.
    """
    # The lock order is user, letter, cases, exports (MEMORY D-228).
    await users_service.keep_account_open(database_session, user_id)
    letter_ids = await repository.lock_letters_for_deletion(
        database_session, user_id, letter_id
    )
    if not letter_ids:
        raise LetterNotFoundError
    await _delete_locked_letters(database_session, user_id, letter_ids)

    file_deletion_service.send_deletion_after_commit(database_session, task_sender)
    # A data export has a copy of the letter.
    await data_export_service.end_all_exports_of_user(
        database_session,
        user_id=user_id,
        storage_adapter=storage_adapter,
        clock=clock,
    )


async def delete_all_letters_of_user(
    database_session: AsyncSession, user_id: UUID
) -> None:
    """Delete all letters of an account that is being deleted (PRD H-05).

    The caller sends the task for the files and ends the data exports.

    Args:
        database_session: The session that holds the lock on the account, so no
            upload can add a letter.
        user_id: The account.
    """
    letter_ids = await repository.lock_letters_for_deletion(database_session, user_id)
    if letter_ids:
        await _delete_locked_letters(database_session, user_id, letter_ids)


async def _delete_locked_letters(
    database_session: AsyncSession, user_id: UUID, letter_ids: Sequence[UUID]
) -> None:
    # The places of the files are saved in the same transaction. Afterwards no
    # other row knows them.
    await file_deletion_service.add_pending_files(
        database_session,
        letter_paths=await repository.list_page_paths(database_session, letter_ids),
        reply_paths=await replies_service.list_pdf_paths_of_letters(
            database_session, letter_ids
        ),
    )
    # The database deletes the case links with the letters. So the lock of the
    # cases comes before the deletion (MEMORY D-228).
    await cases_service.lock_cases_of_user(database_session, user_id)
    await repository.delete_letters(database_session, letter_ids)
    await cases_service.delete_cases_without_uploaded_letter(database_session, user_id)


def is_letter_scanned(
    processing_status: str, processing_step: str | None, error_code: str | None
) -> bool:
    """Tell whether all pages of a letter have passed the malware scan.

    This is the only place with this rule (SECURITY §8). A state that is not
    named here counts as not scanned. When the background work changes the
    moment of the scan, this function must change with it.

    Args:
        processing_status: The state of the letter.
        processing_step: The last step of the work. It counts only while the
            work runs, because a failed letter keeps its last step.
        error_code: Why the work failed, or `None`.

    Returns:
        `True` only when the state proves the scan.
    """
    if processing_status == LetterProcessingStatus.READY:
        return True
    if processing_status == LetterProcessingStatus.PROCESSING:
        return processing_step in STEPS_AFTER_MALWARE_SCAN
    if processing_status == LetterProcessingStatus.FAILED:
        return error_code in ERROR_CODES_AFTER_MALWARE_SCAN
    return False


async def create_page_download_token(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    letter_page_id: UUID,
    download_token_store: DownloadTokenStore,
    clock: Clock,
) -> DownloadTokenResponse:
    """Create a one-time token to view one original page (API_DESIGN §4.5).

    Args:
        database_session: The session of the current request.
        user_id: The user who asks.
        letter_id: The letter.
        letter_page_id: The page of this letter.
        download_token_store: Stores the token.
        clock: Gives the end time of the token.

    Returns:
        The path of the download and its end time.

    Raises:
        LetterNotFoundError: This user has no such page in this letter.
        InvalidLetterStateError: The page is not scanned for malware yet, or
            the scan found something.
        PageCannotBeShownError: The page is a HEIC image.
    """
    letter_with_page = await repository.find_letter_with_page_of_user(
        database_session,
        letter_page_id=letter_page_id,
        letter_id=letter_id,
        user_id=user_id,
    )
    if letter_with_page is None:
        raise LetterNotFoundError
    letter, letter_page = letter_with_page

    if not is_letter_scanned(
        letter.processing_status, letter.processing_step, letter.error_code
    ):
        raise InvalidLetterStateError(letter.processing_status)
    if letter_page.content_type == LetterPageContentType.HEIC:
        raise PageCannotBeShownError

    # The user owns the page and it is scanned. Only now a token may exist,
    # because whoever has it gets the file (SECURITY §7).
    file_name_ending = FILE_NAME_ENDINGS[letter_page.content_type]
    file_download = FileDownload(
        bucket=StorageBucket.LETTERS,
        storage_path=letter_page.storage_path,
        content_type=letter_page.content_type,
        file_name=f"letter_page_{letter_page.page_number}.{file_name_ending}",
        disposition=DownloadDisposition.INLINE,
    )
    return await create_download_token(
        file_download, download_token_store=download_token_store, clock=clock
    )


async def _save_letter_rows(
    database_session: AsyncSession,
    user_id: UUID,
    upload_key: UUID,
    checked_files: Sequence[CheckedFile],
    *,
    file_key_version: int,
    now: datetime,
) -> tuple[UUID, list[str]] | None:
    # One short transaction: it locks the key and then the limit of the user
    # until its end, so nothing slow may happen here (MEMORY D-224).
    # The body took a while. An account that was deleted meanwhile gets no letter.
    await users_service.keep_account_open(database_session, user_id)
    await repository.release_key_of_dead_upload(database_session, user_id, upload_key)
    letter_id = await repository.add_uploaded_letter(
        database_session, user_id, upload_key
    )
    if letter_id is None:
        return None

    # Only after the key: a repeated request must get its letter, also when
    # that letter was the last one of the month.
    await transactions_service.check_total_monthly_limit(database_session, user_id, now)
    await transactions_service.start_uploaded_letter_transaction(
        database_session, user_id=user_id, letter_id=letter_id, now=now
    )
    new_pages = [
        NewLetterPage(
            storage_path=build_personal_file_path(
                StorageBucket.LETTERS, user_id=user_id, letter_id=letter_id
            ),
            file_key_version=file_key_version,
            content_type=LetterPageContentType(checked_file.file_type),
        )
        for checked_file in checked_files
    ]
    await repository.add_letter_pages(database_session, letter_id, new_pages)
    await commit_and_run_after_commit_callbacks(database_session)
    return letter_id, [new_page.storage_path for new_page in new_pages]


async def _remove_failed_upload(
    database_session: AsyncSession,
    storage_adapter: StorageAdapter,
    letter_id: UUID,
    storage_paths: Sequence[str],
) -> None:
    # The files go first. While one of them can still exist, the rows must
    # stay, because only they know its path.
    are_files_deleted = await _delete_files(storage_adapter, letter_id, storage_paths)
    try:
        if are_files_deleted:
            # The transaction stays as `failed`, so the upload does not count.
            await transactions_service.fail_transaction_of_letter(
                database_session, letter_id
            )
            await repository.delete_letter(database_session, letter_id)
            # The storage can still finish an upload that had raised an error.
            # So the job deletes the files once more after an hour (MEMORY K-112).
            await file_deletion_service.add_pending_files(
                database_session, letter_paths=storage_paths
            )
        else:
            # When the user has deleted the letter meanwhile, the deletion has
            # already written these paths down, and this changes nothing.
            # The next try of the user must not find this broken letter.
            await repository.release_upload_key(database_session, letter_id)
        await commit_and_run_after_commit_callbacks(database_session)
    except SQLAlchemyError, OSError:
        await database_session.rollback()
        _log_failed_clean_up(letter_id)


async def _delete_files(
    storage_adapter: StorageAdapter, letter_id: UUID, storage_paths: Sequence[str]
) -> bool:
    # All paths, also the ones that were never reached. The storage may have
    # kept a file although the upload raised an error.
    try:
        await storage_adapter.delete_files(StorageBucket.LETTERS, storage_paths)
    except StorageAdapterError:
        _log_failed_clean_up(letter_id)
        return False
    return True


def _log_failed_clean_up(letter_id: UUID) -> None:
    # Only the id: a traceback could show more than that (SECURITY §15).
    logger.error(
        "A failed letter upload could not be cleaned up",
        extra={"letter_id": str(letter_id)},
    )


async def _build_letter_details(
    database_session: AsyncSession, letter: Letter
) -> LetterDetails:
    transaction_numbers = await transactions_service.get_transaction_numbers(
        database_session, [letter.id]
    )
    # A letter that was deleted between two queries has no number any more.
    if letter.id not in transaction_numbers:
        raise LetterNotFoundError
    authorities = await authorities_service.get_authority_summaries(
        database_session, _collect_authority_ids([letter])
    )
    letter_pages = await repository.list_letter_pages(database_session, letter.id)

    is_processing = letter.processing_status == LetterProcessingStatus.PROCESSING
    return LetterDetails(
        id=letter.id,
        authority=_find_authority(letter, authorities),
        transaction_number=transaction_numbers[letter.id],
        processing_status=letter.processing_status,
        # A failed letter can still have its last step (MEMORY D-222).
        processing_step=letter.processing_step if is_processing else None,
        error_code=letter.error_code,
        # The database has an error code exactly for a failed letter.
        is_retryable=letter.error_code in RETRYABLE_LETTER_ERROR_CODES,
        authority_recognition_confidence=letter.authority_recognition_confidence,
        authority_changed_by_user_at=letter.authority_changed_by_user_at,
        letter_kind=letter.letter_kind,
        letter_date=letter.letter_date,
        is_header_confirmed=await header_repository.has_confirmed_header(
            database_session, letter.id
        ),
        deadline=LetterDeadline(
            extracted_deadline=letter.extracted_deadline,
            user_deadline=letter.user_deadline,
            effective_deadline=_get_effective_deadline(letter),
        ),
        pages=tuple(
            LetterPageSummary(
                id=letter_page.id,
                page_number=letter_page.page_number,
                content_type=letter_page.content_type,
            )
            for letter_page in letter_pages
        ),
        created_at=letter.created_at,
    )


def _get_effective_deadline(letter: Letter) -> date | None:
    # The date of the user counts before the one of the AI (PRD E-07).
    return letter.user_deadline or letter.extracted_deadline


def _collect_authority_ids(letters: Sequence[Letter]) -> set[UUID]:
    return {
        letter.authority_id for letter in letters if letter.authority_id is not None
    }


def _find_authority(
    letter: Letter, authorities: dict[UUID, AuthoritySummary]
) -> AuthoritySummary | None:
    return None if letter.authority_id is None else authorities[letter.authority_id]
