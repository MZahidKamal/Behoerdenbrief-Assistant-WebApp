"""Business rules of the knowledge sources, for admins (API_DESIGN §5.3).

The counts for the `authorities` feature are in `source_count_service.py`. That
module may not import another feature, and this one does (MEMORY D-218).

The storage is not part of the database transaction. A new file is stored
before its row is written, and an old file is deleted after the commit. So a
row never misses its file (MEMORY D-220).
"""

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background_task_sender import BackgroundTaskSender
from app.core.database import run_after_commit
from app.core.file_storage import store_public_source_file
from app.core.pagination import PaginationParameters
from app.core.uploaded_file_checks import (
    TooManyPagesError,
    UnsupportedFileTypeError,
    UploadedFileType,
    check_uploaded_files,
)
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.service import (
    AdminAuditRepository,
    FieldChange,
    record_admin_action,
)
from app.features.authorities.service import require_authority_by_id
from app.features.knowledge import repository
from app.features.knowledge.constants import (
    INDEX_KNOWLEDGE_SOURCE_TASK_NAME,
    MAX_KNOWLEDGE_SOURCE_PDF_PAGES,
    IndexingStatus,
    KnowledgeSourceType,
)
from app.features.knowledge.exceptions import (
    BrokenApplicationSettingError,
    FieldNotAllowedForSourceTypeError,
    KnowledgeSourceFileTypeError,
    KnowledgeSourceIsProcessingError,
    KnowledgeSourceNotFoundError,
    KnowledgeSourcePdfTooLongError,
    KnowledgeSourceStorageUnavailableError,
    KnowledgeSourceUrlExistsError,
)
from app.features.knowledge.models import KnowledgeSource
from app.features.knowledge.searchable_source_service import (
    calculate_searchable_until,
    get_web_page_age_limit,
)
from app.integrations.storage.base import (
    StorageAdapter,
    StorageBucket,
    StorageUnavailableError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class AdminKnowledgeSource:
    """One knowledge source in the admin view (API_DESIGN §5.3).

    It has no storage path: the place of a file is internal.

    Attributes:
        text_content: The text of a text source. Only `get_source` fills it,
            because it can have 200,000 characters.
        chunk_count: How many pieces of this source are saved.
        page_count: The pages of all PDFs in the last good run; `None` when
            no PDF was read.
        empty_page_count: How many of these pages have no text.
        skipped_document_count: The linked PDFs of a web page that this run
            did not read; `None` for the other types.
        searchable_until: Until when the search uses the chunks of a web page;
            `None` for other types, without chunks, and when the saved
            re-crawl interval is broken.
    """

    id: UUID
    authority_id: UUID
    source_type: str
    title: str
    source_url: str | None
    text_content: str | None
    indexing_status: str
    error_code: str | None
    chunk_count: int
    page_count: int | None
    empty_page_count: int | None
    skipped_document_count: int | None
    last_indexed_at: datetime | None
    next_crawl_at: datetime | None
    searchable_until: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class AdminKnowledgeSourcePage:
    """One page of the sources and the number of all matching sources."""

    knowledge_sources: list[AdminKnowledgeSource]
    total_items: int


async def _get_age_limit_for_admin(database_session: AsyncSession) -> timedelta | None:
    # A broken interval must not take the sources away from the admin. The
    # settings route still answers with an error, so the problem is seen there.
    try:
        return await get_web_page_age_limit(database_session)
    except BrokenApplicationSettingError:
        logger.error(
            "The saved re-crawl interval is broken, so the admin cannot see "
            "until when the search uses a web page"
        )
        return None


async def _build_admin_sources(
    database_session: AsyncSession, knowledge_sources: Sequence[KnowledgeSource]
) -> list[AdminKnowledgeSource]:
    # One query counts the chunks of all sources together. The number of
    # queries must not grow with the number of sources (API_DESIGN §5.3).
    chunk_counts = await repository.count_chunks_by_source(
        database_session,
        [knowledge_source.id for knowledge_source in knowledge_sources],
    )
    # Read once for all sources, for the same reason.
    age_limit = await _get_age_limit_for_admin(database_session)
    return [
        AdminKnowledgeSource(
            id=knowledge_source.id,
            authority_id=knowledge_source.authority_id,
            source_type=knowledge_source.source_type,
            title=knowledge_source.title,
            source_url=knowledge_source.source_url,
            text_content=None,
            indexing_status=knowledge_source.indexing_status,
            error_code=knowledge_source.error_code,
            chunk_count=chunk_counts.get(knowledge_source.id, 0),
            page_count=knowledge_source.page_count,
            empty_page_count=knowledge_source.empty_page_count,
            skipped_document_count=knowledge_source.skipped_document_count,
            last_indexed_at=knowledge_source.last_indexed_at,
            next_crawl_at=knowledge_source.next_crawl_at,
            searchable_until=calculate_searchable_until(
                source_type=knowledge_source.source_type,
                chunk_count=chunk_counts.get(knowledge_source.id, 0),
                last_indexed_at=knowledge_source.last_indexed_at,
                age_limit=age_limit,
            ),
            created_at=knowledge_source.created_at,
            updated_at=knowledge_source.updated_at,
        )
        for knowledge_source in knowledge_sources
    ]


async def list_sources(
    database_session: AsyncSession,
    *,
    authority_id: UUID | None,
    indexing_status: IndexingStatus | None,
    pagination: PaginationParameters,
) -> AdminKnowledgeSourcePage:
    """Return one page of the sources, the newest first (PRD AD-04).

    Args:
        database_session: The session of the current request.
        authority_id: Only sources of this authority; `None` for all. An
            unknown authority has no sources, so the page is empty.
        indexing_status: Only sources with this status; `None` for all.
        pagination: The page that the admin wants.

    Returns:
        The page, without the texts.
    """
    total_items = await repository.count_sources(
        database_session, authority_id=authority_id, indexing_status=indexing_status
    )
    if pagination.is_beyond_last_page(total_items):
        return AdminKnowledgeSourcePage(knowledge_sources=[], total_items=total_items)
    knowledge_sources = await repository.list_sources(
        database_session,
        authority_id=authority_id,
        indexing_status=indexing_status,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return AdminKnowledgeSourcePage(
        knowledge_sources=await _build_admin_sources(
            database_session, knowledge_sources
        ),
        total_items=total_items,
    )


async def get_source(
    database_session: AsyncSession, knowledge_source_id: UUID
) -> AdminKnowledgeSource:
    """Return one source with its text (PRD AD-04).

    Args:
        database_session: The session of the current request.
        knowledge_source_id: The id of the source.

    Returns:
        The source in the admin view.

    Raises:
        KnowledgeSourceNotFoundError: No source has this id.
    """
    knowledge_source = await repository.get_source_by_id(
        database_session, knowledge_source_id
    )
    if knowledge_source is None:
        raise KnowledgeSourceNotFoundError
    [admin_source] = await _build_admin_sources(database_session, [knowledge_source])
    return replace(admin_source, text_content=knowledge_source.text_content)


def _require_fitting_contents(
    source_type: str, *, source_url: str | None, text_content: str | None
) -> None:
    # Only a web page has an address, and only a text source has a text.
    if source_url is not None and source_type != KnowledgeSourceType.URL:
        raise FieldNotAllowedForSourceTypeError
    if text_content is not None and source_type != KnowledgeSourceType.TEXT:
        raise FieldNotAllowedForSourceTypeError


def _describe_text_for_audit_log(text_content: str) -> dict[str, object]:
    # A text can have 200,000 characters, so the log never gets a copy. Length
    # and hash still prove which text it was (DATA_MODEL §3.10).
    return {
        "character_count": len(text_content),
        "sha256": hashlib.sha256(text_content.encode("utf-8")).hexdigest(),
    }


@dataclass(frozen=True, kw_only=True)
class NewKnowledgeSource:
    """The checked values of a new source (API_DESIGN §5.3).

    Exactly the content of its type is set. A PDF has a storage path, and that
    path never leaves the service.
    """

    authority_id: UUID
    source_type: KnowledgeSourceType
    title: str
    source_url: str | None = None
    text_content: str | None = None
    storage_path: str | None = None


def _start_indexing_after_commit(
    database_session: AsyncSession,
    task_sender: BackgroundTaskSender,
    knowledge_source_id: UUID,
) -> None:
    # Before the commit, the worker would not see the row. When the queue is
    # down, the answer stays the same and the source stays `pending`. The job
    # for stuck work sends the task later (ARCHITECTURE §7.3).
    run_after_commit(
        database_session,
        partial(
            task_sender.send_task, INDEX_KNOWLEDGE_SOURCE_TASK_NAME, knowledge_source_id
        ),
    )


async def _save_and_log_new_source(
    database_session: AsyncSession,
    *,
    task_sender: BackgroundTaskSender,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    new_source: NewKnowledgeSource,
    logged_content: Mapping[str, object],
) -> AdminKnowledgeSource:
    knowledge_source = await repository.create_source(
        database_session,
        authority_id=new_source.authority_id,
        source_type=new_source.source_type,
        title=new_source.title,
        source_url=new_source.source_url,
        text_content=new_source.text_content,
        storage_path=new_source.storage_path,
    )
    if knowledge_source is None:
        raise KnowledgeSourceUrlExistsError

    # `knowledge_sources` holds only public information, so its values may be
    # logged (DATA_MODEL §3.10).
    new_values: dict[str, object] = {
        "authority_id": str(knowledge_source.authority_id),
        "source_type": knowledge_source.source_type,
        "title": knowledge_source.title,
        **logged_content,
    }
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.CREATE,
        target_model=KnowledgeSource,
        target_id=knowledge_source.id,
        field_changes={
            field_name: FieldChange(old_value=None, new_value=new_value)
            for field_name, new_value in new_values.items()
        },
    )
    _start_indexing_after_commit(database_session, task_sender, knowledge_source.id)
    [admin_source] = await _build_admin_sources(database_session, [knowledge_source])
    return admin_source


async def create_source(
    database_session: AsyncSession,
    *,
    task_sender: BackgroundTaskSender,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    new_source: NewKnowledgeSource,
) -> AdminKnowledgeSource:
    """Save a new source and its audit entry together (PRD AD-02, AD-13).

    The source is `pending`. After the commit, the worker gets the task that
    indexes it.

    Args:
        database_session: The session of the current request.
        task_sender: Sends the task after the commit.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        new_source: The checked values.

    Returns:
        The new source in the admin view, without its text.

    Raises:
        FieldNotAllowedForSourceTypeError: A content does not fit the type.
        AuthorityNotFoundError: No authority has this id.
        KnowledgeSourceUrlExistsError: The authority has this address already.
    """
    _require_fitting_contents(
        new_source.source_type,
        source_url=new_source.source_url,
        text_content=new_source.text_content,
    )
    await require_authority_by_id(database_session, new_source.authority_id)
    logged_content: dict[str, object] = {}
    if new_source.source_url is not None:
        logged_content["source_url"] = new_source.source_url
    if new_source.text_content is not None:
        logged_content["text_content"] = _describe_text_for_audit_log(
            new_source.text_content
        )
    return await _save_and_log_new_source(
        database_session,
        task_sender=task_sender,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        new_source=new_source,
        logged_content=logged_content,
    )


def _check_and_describe_pdf(file_content: bytes) -> dict[str, object]:
    # Reads the whole file, so the caller runs it in a thread. The result is
    # for the audit entry: size and hash prove which file it was, and the log
    # never gets its content (DATA_MODEL §3.10).
    try:
        check_uploaded_files(
            [file_content],
            maximum_page_count=MAX_KNOWLEDGE_SOURCE_PDF_PAGES,
            allowed_file_types={UploadedFileType.PDF},
        )
    except UnsupportedFileTypeError as error:
        raise KnowledgeSourceFileTypeError from error
    except TooManyPagesError as error:
        raise KnowledgeSourcePdfTooLongError from error
    return {
        "byte_count": len(file_content),
        "sha256": hashlib.sha256(file_content).hexdigest(),
    }


async def _store_pdf(
    storage_adapter: StorageAdapter, authority_id: UUID, file_content: bytes
) -> str:
    try:
        return await store_public_source_file(
            file_content,
            StorageBucket.SOURCES,
            authority_id=authority_id,
            storage_adapter=storage_adapter,
        )
    except StorageUnavailableError as error:
        raise KnowledgeSourceStorageUnavailableError from error


@asynccontextmanager
async def _delete_new_file_after_an_error(
    storage_adapter: StorageAdapter, storage_path: str
) -> AsyncIterator[None]:
    # The database takes its rows back after an error, but the storage does
    # not know about it. `BaseException` also covers a request that is stopped.
    # A commit that fails comes later, so that file stays without a row until
    # the hourly job `delete_unused_source_files` finds it (MEMORY D-220).
    try:
        yield
    except BaseException:
        try:
            await storage_adapter.delete_files(StorageBucket.SOURCES, [storage_path])
        except Exception as delete_error:
            # Only the error type, never the path. The first error is the
            # important one, so it goes on below.
            logger.warning(
                "A new file without a knowledge source could not be deleted (%s)",
                type(delete_error).__name__,
            )
        raise


def _delete_file_after_commit(
    database_session: AsyncSession,
    storage_adapter: StorageAdapter,
    storage_path: str | None,
) -> None:
    # Before the commit, a rollback would leave a row without its file. When
    # the delete fails, one ERROR line is written and the file stays until the
    # hourly job `delete_unused_source_files` finds it.
    if storage_path is not None:
        run_after_commit(
            database_session,
            partial(
                storage_adapter.delete_files, StorageBucket.SOURCES, [storage_path]
            ),
        )


async def create_pdf_source(
    database_session: AsyncSession,
    *,
    storage_adapter: StorageAdapter,
    task_sender: BackgroundTaskSender,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    authority_id: UUID,
    title: str,
    file_content: bytes,
) -> AdminKnowledgeSource:
    """Store a PDF and save its source and its audit entry (PRD AD-02, AD-13).

    The source is `pending`. After the commit, the worker gets the task that
    indexes it. No malware scan runs here: only the worker reaches the scanner,
    and it scans the file before it reads its text (SECURITY §8).

    Args:
        database_session: The session of the current request.
        storage_adapter: Stores the file, without encryption, because it is a
            public official document.
        task_sender: Sends the task after the commit.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        authority_id: The authority that owns the source.
        title: The title, already checked and trimmed.
        file_content: The bytes of the file, not checked yet.

    Returns:
        The new source in the admin view, without the path of its file.

    Raises:
        FileTooLargeError: The file is larger than 10 MB.
        KnowledgeSourceFileTypeError: The file is no PDF.
        InvalidPdfError: The PDF is encrypted, damaged or not allowed.
        KnowledgeSourcePdfTooLongError: The PDF has more than 500 pages.
        AuthorityNotFoundError: No authority has this id.
        KnowledgeSourceStorageUnavailableError: The storage is down.
    """
    file_description = await asyncio.to_thread(_check_and_describe_pdf, file_content)
    await require_authority_by_id(database_session, authority_id)
    storage_path = await _store_pdf(storage_adapter, authority_id, file_content)
    async with _delete_new_file_after_an_error(storage_adapter, storage_path):
        return await _save_and_log_new_source(
            database_session,
            task_sender=task_sender,
            admin_audit_repository=admin_audit_repository,
            admin_user_id=admin_user_id,
            new_source=NewKnowledgeSource(
                authority_id=authority_id,
                source_type=KnowledgeSourceType.PDF,
                title=title,
                storage_path=storage_path,
            ),
            logged_content={"file": file_description},
        )


def _require_replaceable_pdf_source(
    knowledge_source: KnowledgeSource | None,
) -> KnowledgeSource:
    if knowledge_source is None:
        raise KnowledgeSourceNotFoundError
    if knowledge_source.source_type != KnowledgeSourceType.PDF:
        raise FieldNotAllowedForSourceTypeError
    if knowledge_source.indexing_status == IndexingStatus.PROCESSING:
        raise KnowledgeSourceIsProcessingError
    return knowledge_source


async def replace_pdf_file(
    database_session: AsyncSession,
    *,
    storage_adapter: StorageAdapter,
    task_sender: BackgroundTaskSender,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    knowledge_source_id: UUID,
    file_content: bytes,
) -> AdminKnowledgeSource:
    """Give a PDF source a new file and index it again (PRD AD-05, AD-13).

    It is always a real change, also with the same bytes: the chunks are
    deleted and the source is `pending` again. After the commit, the worker
    gets the task that indexes it, and the old file is deleted.

    Args:
        database_session: The session of the current request.
        storage_adapter: Stores the new file and deletes the old one.
        task_sender: Sends the task after the commit.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        knowledge_source_id: The id of the source.
        file_content: The bytes of the new file, not checked yet.

    Returns:
        The source in the admin view, without the path of its file.

    Raises:
        FileTooLargeError: The file is larger than 10 MB.
        KnowledgeSourceFileTypeError: The file is no PDF.
        InvalidPdfError: The PDF is encrypted, damaged or not allowed.
        KnowledgeSourcePdfTooLongError: The PDF has more than 500 pages.
        KnowledgeSourceNotFoundError: No source has this id.
        FieldNotAllowedForSourceTypeError: The source is no PDF source.
        KnowledgeSourceIsProcessingError: The worker reads the source now.
        KnowledgeSourceStorageUnavailableError: The storage is down.
    """
    file_description = await asyncio.to_thread(_check_and_describe_pdf, file_content)

    # The first look has no lock, because an upload can take a minute and
    # nobody may wait so long for the row.
    knowledge_source = _require_replaceable_pdf_source(
        await repository.get_source_by_id(database_session, knowledge_source_id)
    )
    new_storage_path = await _store_pdf(
        storage_adapter, knowledge_source.authority_id, file_content
    )
    async with _delete_new_file_after_an_error(storage_adapter, new_storage_path):
        # Meanwhile, the source can be deleted, started by the worker, or have
        # another new file. So everything is read and checked again.
        locked_source = _require_replaceable_pdf_source(
            await repository.get_source_by_id_for_update(
                database_session, knowledge_source_id
            )
        )
        old_storage_path = locked_source.storage_path
        await repository.update_source_and_restart_indexing(
            database_session,
            knowledge_source=locked_source,
            changed_values={"storage_path": new_storage_path},
        )
        await repository.delete_chunks_of_source(database_session, knowledge_source_id)
        await record_admin_action(
            database_session,
            admin_audit_repository=admin_audit_repository,
            admin_user_id=admin_user_id,
            action_type=AdminAuditActionType.UPDATE,
            target_model=KnowledgeSource,
            target_id=knowledge_source_id,
            # The size and the hash of the old file are in the entry before.
            field_changes={
                "file": FieldChange(old_value=None, new_value=file_description)
            },
        )
        _start_indexing_after_commit(database_session, task_sender, knowledge_source_id)
        _delete_file_after_commit(database_session, storage_adapter, old_storage_path)
        [admin_source] = await _build_admin_sources(database_session, [locked_source])
        return admin_source


@dataclass(frozen=True, kw_only=True)
class KnowledgeSourceChange:
    """The sent values of a change; `None` means not sent (API_DESIGN §5.3)."""

    title: str | None = None
    source_url: str | None = None
    text_content: str | None = None


def _collect_changed_values(
    knowledge_source: KnowledgeSource, source_change: KnowledgeSourceChange
) -> dict[str, str]:
    # Keep only the sent values that differ from the stored values.
    sent_values = {
        "title": source_change.title,
        "source_url": source_change.source_url,
        "text_content": source_change.text_content,
    }
    return {
        field_name: new_value
        for field_name, new_value in sent_values.items()
        if new_value is not None and new_value != getattr(knowledge_source, field_name)
    }


def _describe_changes_for_audit_log(
    knowledge_source: KnowledgeSource, changed_values: Mapping[str, str]
) -> dict[str, FieldChange]:
    # Call it before the change is saved, because it reads the old values.
    field_changes = {}
    for field_name, new_value in changed_values.items():
        old_value = getattr(knowledge_source, field_name)
        if field_name == "text_content":
            field_changes[field_name] = FieldChange(
                old_value=_describe_text_for_audit_log(old_value),
                new_value=_describe_text_for_audit_log(new_value),
            )
        else:
            field_changes[field_name] = FieldChange(
                old_value=old_value, new_value=new_value
            )
    return field_changes


async def change_source(
    database_session: AsyncSession,
    *,
    task_sender: BackgroundTaskSender,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    knowledge_source_id: UUID,
    source_change: KnowledgeSourceChange,
) -> AdminKnowledgeSource:
    """Change a source, delete its chunks and log it together (PRD AD-05, AD-13).

    After every real change, also of the title alone, the source is `pending`
    again. After the commit, the worker gets the task that indexes it. When no
    value changes, nothing is written, logged or sent.

    Args:
        database_session: The session of the current request.
        task_sender: Sends the task after the commit.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        knowledge_source_id: The id of the source.
        source_change: The sent values, already checked.

    Returns:
        The source in the admin view, without its text.

    Raises:
        KnowledgeSourceNotFoundError: No source has this id.
        FieldNotAllowedForSourceTypeError: A content does not fit the type.
        KnowledgeSourceIsProcessingError: The worker reads the source now.
        KnowledgeSourceUrlExistsError: The authority has the new address
            already.
    """
    knowledge_source = await repository.get_source_by_id_for_update(
        database_session, knowledge_source_id
    )
    if knowledge_source is None:
        raise KnowledgeSourceNotFoundError
    _require_fitting_contents(
        knowledge_source.source_type,
        source_url=source_change.source_url,
        text_content=source_change.text_content,
    )
    if knowledge_source.indexing_status == IndexingStatus.PROCESSING:
        raise KnowledgeSourceIsProcessingError
    changed_values = _collect_changed_values(knowledge_source, source_change)
    if changed_values:
        field_changes = _describe_changes_for_audit_log(
            knowledge_source, changed_values
        )
        updated_source = await repository.update_source_and_restart_indexing(
            database_session,
            knowledge_source=knowledge_source,
            changed_values=changed_values,
        )
        if updated_source is None:
            raise KnowledgeSourceUrlExistsError
        await repository.delete_chunks_of_source(database_session, knowledge_source_id)
        await record_admin_action(
            database_session,
            admin_audit_repository=admin_audit_repository,
            admin_user_id=admin_user_id,
            action_type=AdminAuditActionType.UPDATE,
            target_model=KnowledgeSource,
            target_id=knowledge_source_id,
            field_changes=field_changes,
        )
        _start_indexing_after_commit(database_session, task_sender, knowledge_source_id)
    [admin_source] = await _build_admin_sources(database_session, [knowledge_source])
    return admin_source


async def reindex_source(
    database_session: AsyncSession,
    *,
    task_sender: BackgroundTaskSender,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    knowledge_source_id: UUID,
) -> AdminKnowledgeSource:
    """Index a source again now and log it (PRD AD-05, AD-13).

    The chunks and the hash stay, so unchanged content costs nothing. A source
    that waits already stays as it is, and only its task is sent again.

    Args:
        database_session: The session of the current request.
        task_sender: Sends the task after the commit.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        knowledge_source_id: The id of the source.

    Returns:
        The source in the admin view, without its text.

    Raises:
        KnowledgeSourceNotFoundError: No source has this id.
        KnowledgeSourceIsProcessingError: The worker reads the source now.
    """
    knowledge_source = await repository.get_source_by_id_for_update(
        database_session, knowledge_source_id
    )
    if knowledge_source is None:
        raise KnowledgeSourceNotFoundError
    if knowledge_source.indexing_status == IndexingStatus.PROCESSING:
        raise KnowledgeSourceIsProcessingError
    old_status = knowledge_source.indexing_status
    if old_status != IndexingStatus.PENDING:
        await repository.restart_indexing(database_session, knowledge_source)
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.UPDATE,
        target_model=KnowledgeSource,
        target_id=knowledge_source_id,
        field_changes={
            "indexing_status": FieldChange(
                old_value=old_status, new_value=IndexingStatus.PENDING
            )
        },
    )
    _start_indexing_after_commit(database_session, task_sender, knowledge_source_id)
    [admin_source] = await _build_admin_sources(database_session, [knowledge_source])
    return admin_source


async def delete_source(
    database_session: AsyncSession,
    *,
    storage_adapter: StorageAdapter,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    knowledge_source_id: UUID,
) -> None:
    """Delete a source with its chunks and log it together (PRD AD-05, AD-13).

    It works in every status. A worker that reads the source at this moment
    finds no row any more when it wants to save (TASKS T-184, T-185). The file
    of a PDF source is deleted after the commit.

    Args:
        database_session: The session of the current request.
        storage_adapter: Deletes the file of a PDF source.
        admin_audit_repository: The audit write: the module
            `app.features.admin.repository` or a fake.
        admin_user_id: The id of the admin who acts.
        knowledge_source_id: The id of the source.

    Raises:
        KnowledgeSourceNotFoundError: No source has this id.
    """
    knowledge_source = await repository.get_source_by_id_for_update(
        database_session, knowledge_source_id
    )
    if knowledge_source is None:
        raise KnowledgeSourceNotFoundError
    # The row is gone afterwards, so the entry must say what it was.
    old_values = {
        "authority_id": str(knowledge_source.authority_id),
        "source_type": knowledge_source.source_type,
        "title": knowledge_source.title,
        "source_url": knowledge_source.source_url,
    }
    # The path is lost with the row, and it is never logged.
    storage_path = knowledge_source.storage_path
    await repository.delete_source(database_session, knowledge_source_id)
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.DELETE,
        target_model=KnowledgeSource,
        target_id=knowledge_source_id,
        field_changes={
            field_name: FieldChange(old_value=old_value, new_value=None)
            for field_name, old_value in old_values.items()
        },
    )
    _delete_file_after_commit(database_session, storage_adapter, storage_path)
