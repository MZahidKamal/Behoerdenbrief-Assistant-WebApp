"""Admin routes of the `knowledge` feature (API_DESIGN §5.3, §5.4).

The app includes this router with the prefix `/api/v1/admin` (API_DESIGN §5).
Every route needs an admin with the second factor.
"""

from collections import Counter
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Request, UploadFile, status
from fastapi.exceptions import RequestValidationError

from app.core.background_task_sender import BackgroundTaskSender
from app.core.dependencies import (
    AdminUser,
    DatabaseSession,
    get_background_task_sender,
    get_storage_adapter,
)
from app.core.exceptions import FieldErrorCode
from app.core.pagination import (
    PaginatedResponse,
    PaginationParameters,
    get_pagination_parameters,
)
from app.core.uploaded_file_checks import MAX_UPLOADED_FILE_BYTES
from app.features.admin import repository as admin_repository
from app.features.knowledge import application_settings_service, service
from app.features.knowledge.constants import IndexingStatus
from app.features.knowledge.schemas import (
    ApplicationSettingsResponse,
    ApplicationSettingsUpdateRequest,
    KnowledgeSourceCreateRequest,
    KnowledgeSourcePdfCreateRequest,
    KnowledgeSourcePdfReplaceRequest,
    KnowledgeSourceResponse,
    KnowledgeSourceUpdateRequest,
)
from app.integrations.storage.base import StorageAdapter

router = APIRouter(tags=["admin"])

# Only this form type can carry a file. Without it, the API documentation
# would name the type of a form without files.
_FORM_WITH_FILE_MEDIA_TYPE: Final = "multipart/form-data"


async def refuse_repeated_form_fields(request: Request, admin_user: AdminUser) -> None:
    """Refuse a form that has the same field more than once.

    FastAPI would silently take the last value. With two files, the admin
    would not know which one was saved. The access check runs first, so a
    stranger learns nothing about the form.

    Args:
        request: The current request. FastAPI has already read its form, so
            nothing is read a second time.
        admin_user: Only here so that the access check runs first.

    Raises:
        RequestValidationError: A field was sent more than once
            (`422 validation_failed` with the pointer of each such field).
    """
    form = await request.form()
    field_counts = Counter(field_name for field_name, _ in form.multi_items())
    field_errors = [
        {
            "type": FieldErrorCode.INVALID_FORMAT,
            "loc": ("body", field_name),
            "msg": "The field was sent more than once.",
        }
        for field_name, field_count in field_counts.items()
        if field_count > 1
    ]
    if field_errors:
        raise RequestValidationError(field_errors)


async def _read_file_up_to_the_limit(uploaded_file: UploadFile) -> bytes:
    # One byte more than allowed is enough for the check to see that the file
    # is too large. The rest never gets into the memory.
    return await uploaded_file.read(MAX_UPLOADED_FILE_BYTES + 1)


@router.get("/knowledge-sources", operation_id="list_knowledge_sources")
async def list_knowledge_sources(
    admin_user: AdminUser,
    database_session: DatabaseSession,
    pagination: Annotated[PaginationParameters, Depends(get_pagination_parameters)],
    authority_id: UUID | None = None,
    indexing_status: IndexingStatus | None = None,
) -> PaginatedResponse[KnowledgeSourceResponse]:
    """List knowledge sources, the newest first (API_DESIGN §5.3).

    Access: Admin. `text_content` is always `null` here; the route for one
    source returns it. An unknown authority gives an empty list. This view
    writes no audit entry (API_DESIGN §5).

    Args:
        admin_user: The admin account and its checked token; only the access
            check needs it.
        database_session: The session of the request.
        pagination: The page that the admin wants.
        authority_id: Only sources of this authority.
        indexing_status: Only sources with this status.

    Returns:
        One page of the sources.
    """
    source_page = await service.list_sources(
        database_session,
        authority_id=authority_id,
        indexing_status=indexing_status,
        pagination=pagination,
    )
    return PaginatedResponse[KnowledgeSourceResponse].create(
        items=[
            KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)
            for admin_source in source_page.knowledge_sources
        ],
        total_items=source_page.total_items,
        pagination=pagination,
    )


@router.get(
    "/knowledge-sources/{knowledge_source_id}",
    operation_id="get_knowledge_source_by_id",
)
async def get_knowledge_source_by_id(
    knowledge_source_id: UUID,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> KnowledgeSourceResponse:
    """Return one knowledge source with its text (API_DESIGN §5.3).

    Access: Admin. The frontend asks this route again and again while the
    source is `pending` or `processing` (API_DESIGN §1.7). It writes no audit
    entry. An unknown id gives `404 not_found`.

    Args:
        knowledge_source_id: The id of the source.
        admin_user: The admin account and its checked token; only the access
            check needs it.
        database_session: The session of the request.

    Returns:
        The source.
    """
    admin_source = await service.get_source(database_session, knowledge_source_id)
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.post(
    "/knowledge-sources",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="create_knowledge_source",
)
async def create_knowledge_source(
    source_create_request: KnowledgeSourceCreateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> KnowledgeSourceResponse:
    """Add a text or URL source to an authority (API_DESIGN §5.3).

    Access: Admin. The authority may be inactive. The new source is `pending`,
    and the answer does not repeat the text. The source and its audit entry are
    saved in the same database transaction (PRD AD-13), and the worker indexes
    it after that. An unknown authority gives `422 authority_not_found`, a
    content of another type gives `422 field_not_allowed_for_source_type`, and
    an address that the authority has already gives
    `409 knowledge_source_url_exists`.

    Args:
        source_create_request: The checked values, with the address in its
            fixed form.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        task_sender: Sends the task that indexes the source.

    Returns:
        The new source.
    """
    admin_source = await service.create_source(
        database_session,
        task_sender=task_sender,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        new_source=service.NewKnowledgeSource(
            authority_id=source_create_request.authority_id,
            source_type=source_create_request.source_type,
            title=source_create_request.title,
            source_url=source_create_request.source_url,
            text_content=source_create_request.text_content,
        ),
    )
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.patch(
    "/knowledge-sources/{knowledge_source_id}",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="update_knowledge_source",
)
async def update_knowledge_source(
    knowledge_source_id: UUID,
    source_update_request: KnowledgeSourceUpdateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> KnowledgeSourceResponse:
    """Change a knowledge source and index it again (API_DESIGN §5.3).

    Access: Admin. Only the sent fields change. After a real change, the old
    chunks are gone and the source is `pending` again. The same values write
    nothing and start nothing. The change and its audit entry are saved in the
    same database transaction (PRD AD-13). An unknown id gives `404 not_found`,
    a source that is `processing` gives `409 invalid_state`, a content of
    another type gives `422 field_not_allowed_for_source_type`, and an address
    that the authority has already gives `409 knowledge_source_url_exists`.

    Args:
        knowledge_source_id: The id of the source.
        source_update_request: The checked values, with the address in its
            fixed form.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        task_sender: Sends the task that indexes the source.

    Returns:
        The source after the change, without its text.
    """
    admin_source = await service.change_source(
        database_session,
        task_sender=task_sender,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        knowledge_source_id=knowledge_source_id,
        source_change=service.KnowledgeSourceChange(
            title=source_update_request.title,
            source_url=source_update_request.source_url,
            text_content=source_update_request.text_content,
        ),
    )
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.post(
    "/knowledge-sources/pdf-uploads",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="upload_knowledge_source_pdf",
    dependencies=[Depends(refuse_repeated_form_fields)],
)
async def upload_knowledge_source_pdf(
    pdf_create_request: Annotated[
        KnowledgeSourcePdfCreateRequest, Form(media_type=_FORM_WITH_FILE_MEDIA_TYPE)
    ],
    admin_user: AdminUser,
    database_session: DatabaseSession,
    storage_adapter: Annotated[StorageAdapter, Depends(get_storage_adapter)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> KnowledgeSourceResponse:
    """Add a PDF source to an authority (API_DESIGN §5.3).

    Access: Admin. The authority may be inactive. The new source is `pending`.
    The source and its audit entry are saved in the same database transaction
    (PRD AD-13), and the worker scans and indexes the file after that. A file
    over 10 MB gives `413 file_too_large`, a file that is no PDF gives
    `415 unsupported_file_type`, a PDF that is encrypted, damaged or has parts
    that are not allowed gives `422 invalid_pdf`, and more than 500 pages give
    `422 knowledge_source_pdf_too_long`. An unknown authority gives
    `422 authority_not_found`. When the storage is down, nothing is saved
    (`503 service_unavailable`).

    Args:
        pdf_create_request: The checked text fields and the file.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        storage_adapter: Stores the file.
        task_sender: Sends the task that indexes the source.

    Returns:
        The new source.
    """
    admin_source = await service.create_pdf_source(
        database_session,
        storage_adapter=storage_adapter,
        task_sender=task_sender,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        authority_id=pdf_create_request.authority_id,
        title=pdf_create_request.title,
        file_content=await _read_file_up_to_the_limit(pdf_create_request.file),
    )
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.post(
    "/knowledge-sources/{knowledge_source_id}/pdf-file",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="replace_knowledge_source_pdf",
    dependencies=[Depends(refuse_repeated_form_fields)],
)
async def replace_knowledge_source_pdf(
    knowledge_source_id: UUID,
    pdf_replace_request: Annotated[
        KnowledgeSourcePdfReplaceRequest, Form(media_type=_FORM_WITH_FILE_MEDIA_TYPE)
    ],
    admin_user: AdminUser,
    database_session: DatabaseSession,
    storage_adapter: Annotated[StorageAdapter, Depends(get_storage_adapter)],
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> KnowledgeSourceResponse:
    """Replace the PDF of a source and index it again (API_DESIGN §5.3).

    Access: Admin. It is always a real change, also with the same file: the old
    chunks are gone and the source is `pending` again. The change and its audit
    entry are saved in the same database transaction (PRD AD-13); the old file
    is deleted after it. The file has the same checks and errors as a new one.
    An unknown id gives `404 not_found`, a text or URL source gives
    `422 field_not_allowed_for_source_type`, and a source that is `processing`
    gives `409 invalid_state`. When the storage is down, nothing is saved
    (`503 service_unavailable`).

    Args:
        knowledge_source_id: The id of the source.
        pdf_replace_request: The form with the new file.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        storage_adapter: Stores the new file and deletes the old one.
        task_sender: Sends the task that indexes the source.

    Returns:
        The source after the change.
    """
    admin_source = await service.replace_pdf_file(
        database_session,
        storage_adapter=storage_adapter,
        task_sender=task_sender,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        knowledge_source_id=knowledge_source_id,
        file_content=await _read_file_up_to_the_limit(pdf_replace_request.file),
    )
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.post(
    "/knowledge-sources/{knowledge_source_id}/reindex",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="reindex_knowledge_source",
)
async def reindex_knowledge_source(
    knowledge_source_id: UUID,
    admin_user: AdminUser,
    database_session: DatabaseSession,
    task_sender: Annotated[BackgroundTaskSender, Depends(get_background_task_sender)],
) -> KnowledgeSourceResponse:
    """Index a knowledge source again now (API_DESIGN §5.3).

    Access: Admin. The source is `pending` again. Its chunks stay until the
    worker has read it, and unchanged content is not embedded again. A source
    that is `pending` already stays as it is, and its task is sent again. The
    change and its audit entry are saved in the same database transaction
    (PRD AD-13). An unknown id gives `404 not_found`, and a source that is
    `processing` gives `409 invalid_state`.

    Args:
        knowledge_source_id: The id of the source.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        task_sender: Sends the task that indexes the source.

    Returns:
        The source, without its text.
    """
    admin_source = await service.reindex_source(
        database_session,
        task_sender=task_sender,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        knowledge_source_id=knowledge_source_id,
    )
    return KnowledgeSourceResponse.model_validate(admin_source, from_attributes=True)


@router.delete(
    "/knowledge-sources/{knowledge_source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_knowledge_source",
)
async def delete_knowledge_source(
    knowledge_source_id: UUID,
    admin_user: AdminUser,
    database_session: DatabaseSession,
    storage_adapter: Annotated[StorageAdapter, Depends(get_storage_adapter)],
) -> None:
    """Delete a knowledge source with its chunks (API_DESIGN §5.3).

    Access: Admin. It works in every status and cannot be undone. The token
    usages of the source stay. The source is deleted and logged in the same
    database transaction (PRD AD-13); the file of a PDF source is deleted after
    it. An unknown id gives `404 not_found`.

    Args:
        knowledge_source_id: The id of the source.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.
        storage_adapter: Deletes the file of a PDF source.
    """
    await service.delete_source(
        database_session,
        storage_adapter=storage_adapter,
        admin_audit_repository=admin_repository,
        admin_user_id=admin_user.user.id,
        knowledge_source_id=knowledge_source_id,
    )


@router.get("/settings", operation_id="get_application_settings")
async def get_application_settings(
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> ApplicationSettingsResponse:
    """Return the global settings (API_DESIGN §5.4).

    Access: Admin. Without a saved value, the re-crawl interval is 30 days.

    Args:
        admin_user: The admin account; the check needs it, the answer does not.
        database_session: The session of the request.

    Returns:
        The settings.
    """
    return ApplicationSettingsResponse(
        recrawl_interval_days=(
            await application_settings_service.get_recrawl_interval_days(
                database_session
            )
        )
    )


@router.patch("/settings", operation_id="update_application_settings")
async def update_application_settings(
    settings_update_request: ApplicationSettingsUpdateRequest,
    admin_user: AdminUser,
    database_session: DatabaseSession,
) -> ApplicationSettingsResponse:
    """Change the global settings (API_DESIGN §5.4).

    Access: Admin. A new interval applies when the next crawl of a web page is
    planned. The change and its audit entry are saved in the same database
    transaction (PRD AD-13). The same value and an empty body write nothing.

    Args:
        settings_update_request: The checked values.
        admin_user: The admin account; its id goes into the audit entry.
        database_session: The session of the request.

    Returns:
        The settings after the change.
    """
    return ApplicationSettingsResponse(
        recrawl_interval_days=(
            await application_settings_service.change_recrawl_interval_days(
                database_session,
                admin_audit_repository=admin_repository,
                admin_user_id=admin_user.user.id,
                new_interval_days=settings_update_request.recrawl_interval_days,
            )
        )
    )
