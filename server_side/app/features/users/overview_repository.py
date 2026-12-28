"""Database queries of the users overview for admins (T-327).

The queries name single columns and never load a whole `User`. So the address,
the date of birth and the identity hash do not even leave the database
(SECURITY §3).
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys, decrypt_text_column_value
from app.features.users.models import User


@dataclass(frozen=True, kw_only=True)
class ListedUser:
    """The account data of one user that an admin may see.

    Attributes:
        id: The account.
        customer_number: The number that the user sees too.
        email: The email address; `None` for a purged account.
        first_name: The first name; `None` for a purged account.
        last_name: The last name; `None` for a purged account.
        account_status: The state of the account.
        created_at: When the account was created.
    """

    id: UUID
    customer_number: str
    # `repr=False`: a log line or an error text never shows them.
    email: str | None = field(repr=False)
    first_name: str | None = field(repr=False)
    last_name: str | None = field(repr=False)
    account_status: str
    created_at: datetime


async def count_users(database_session: AsyncSession, search_text: str | None) -> int:
    """Count the accounts that fit the search.

    Args:
        database_session: The session to read with.
        search_text: The checked text in small letters; `None` for all.

    Returns:
        The number of accounts, in any status.
    """
    result = await database_session.execute(
        select(func.count()).select_from(User).where(*_build_search(search_text))
    )
    return result.scalar_one()


async def list_users(
    database_session: AsyncSession,
    search_text: str | None,
    encryption_keys: EncryptionKeys,
    *,
    offset: int,
    limit: int,
) -> list[ListedUser]:
    """Read one page of the accounts, the newest first.

    Only the names of this page are decrypted.

    Args:
        database_session: The session to read with.
        search_text: The checked text in small letters; `None` for all.
        encryption_keys: The keys that decrypt the names.
        offset: How many accounts to skip.
        limit: How many accounts to read at most.

    Returns:
        The accounts of the page.
    """
    rows = await database_session.execute(
        select(
            User.id,
            User.customer_number,
            User.email,
            User.first_name_encrypted,
            User.last_name_encrypted,
            User.account_status,
            User.created_at,
        )
        .where(*_build_search(search_text))
        # The id decides between equal times, so no row is twice or missing on
        # two pages.
        .order_by(User.created_at.desc(), User.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return [
        ListedUser(
            id=row.id,
            customer_number=row.customer_number,
            email=row.email,
            first_name=_decrypt_name(
                row.first_name_encrypted,
                User.first_name_encrypted.key,
                row.id,
                encryption_keys,
            ),
            last_name=_decrypt_name(
                row.last_name_encrypted,
                User.last_name_encrypted.key,
                row.id,
                encryption_keys,
            ),
            account_status=row.account_status,
            created_at=row.created_at,
        )
        for row in rows
    ]


async def list_customer_numbers(
    database_session: AsyncSession, user_ids: Collection[UUID]
) -> dict[UUID, str]:
    """Read the customer numbers of several accounts with one query.

    Args:
        database_session: The session to read with.
        user_ids: The accounts.

    Returns:
        The customer number by user id.
    """
    rows = await database_session.execute(
        select(User.id, User.customer_number).where(User.id.in_(user_ids))
    )
    return {user_id: customer_number for user_id, customer_number in rows}


def _build_search(search_text: str | None) -> list[ColumnElement[bool]]:
    if search_text is None:
        return []
    # `autoescape`: `%` and `_` are normal characters here, not wildcards.
    return [
        or_(
            # A customer number has a large C, and an email only small letters.
            User.customer_number.startswith(search_text.upper(), autoescape=True),
            User.email.startswith(search_text, autoescape=True),
        )
    ]


def _decrypt_name(
    encrypted_name: bytes | None,
    column_name: str,
    user_id: UUID,
    encryption_keys: EncryptionKeys,
) -> str | None:
    # A purged account has no names left (DATA_MODEL §5).
    if encrypted_name is None:
        return None
    return decrypt_text_column_value(
        encrypted_name, User.__tablename__, column_name, user_id, encryption_keys
    )
