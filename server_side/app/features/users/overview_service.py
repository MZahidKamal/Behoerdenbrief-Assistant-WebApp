"""The account data of all users for the admin panel (PRD AD-08, AD-13)."""

from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys
from app.core.pagination import PaginationParameters
from app.features.admin.constants import AdminAuditActionType
from app.features.admin.service import AdminAuditRepository, record_admin_action
from app.features.users import overview_repository
from app.features.users.models import User
from app.features.users.overview_repository import ListedUser


async def view_users(
    database_session: AsyncSession,
    *,
    admin_audit_repository: AdminAuditRepository,
    admin_user_id: UUID,
    search_text: str | None,
    pagination: PaginationParameters,
    encryption_keys: EncryptionKeys,
) -> tuple[Sequence[ListedUser], int]:
    """Return one page of the accounts, and log the view.

    The audit entry is written first, also for an empty page. When it cannot
    be saved, the admin gets an error and no data (PRD AD-13).

    Args:
        database_session: The session of the current request.
        admin_audit_repository: Writes the audit entry.
        admin_user_id: The admin who looks at the list.
        search_text: The checked text in small letters; `None` for all.
        pagination: The page that the admin wants.
        encryption_keys: The keys that decrypt the names.

    Returns:
        The accounts of the page, the newest first, and the number of all
        accounts that fit the search.
    """
    # The entry never holds the search text or the id of a shown user: both
    # are personal data (DATA_MODEL §3.10).
    await record_admin_action(
        database_session,
        admin_audit_repository=admin_audit_repository,
        admin_user_id=admin_user_id,
        action_type=AdminAuditActionType.VIEW,
        target_model=User,
    )
    total_items = await overview_repository.count_users(database_session, search_text)
    if pagination.is_beyond_last_page(total_items):
        return [], total_items
    users = await overview_repository.list_users(
        database_session,
        search_text,
        encryption_keys,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return users, total_items


async def get_customer_numbers(
    database_session: AsyncSession, user_ids: Collection[UUID]
) -> dict[UUID, str]:
    """Return the customer numbers of several accounts, with one query for all.

    Args:
        database_session: The session of the current request.
        user_ids: The accounts. An empty collection asks nothing.

    Returns:
        The customer number by user id, also of a deleted or purged account.
    """
    if not user_ids:
        return {}
    return await overview_repository.list_customer_numbers(database_session, user_ids)
