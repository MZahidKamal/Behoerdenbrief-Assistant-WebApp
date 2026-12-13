"""A fake of the reference number reads and writes, for service unit tests."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys
from app.features.users.repository import DecryptedReferenceNumber

FAKE_REFERENCE_NUMBER_UPDATED_AT = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)


class FakeReferenceNumberRepository:
    """Keeps numbers in memory, with the unique pair of user and authority.

    It matches `ReferenceNumberRepository` of the users service.
    """

    def __init__(self) -> None:
        self.stored_reference_numbers: list[tuple[UUID, DecryptedReferenceNumber]] = []
        self.create_call_count = 0

    async def list_decrypted_reference_numbers_by_user_id(
        self,
        database_session: AsyncSession,
        user_id: UUID,
        encryption_keys: EncryptionKeys,
    ) -> list[DecryptedReferenceNumber]:
        """Return the stored numbers of one user, in stored order."""
        return [
            stored_reference_number
            for owner_user_id, stored_reference_number in self.stored_reference_numbers
            if owner_user_id == user_id
        ]

    async def create_reference_number(
        self,
        database_session: AsyncSession,
        *,
        user_id: UUID,
        authority_id: UUID,
        reference_label: str,
        reference_number: str,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedReferenceNumber | None:
        """Store a new number, or return `None` when the pair is taken."""
        self.create_call_count += 1
        if any(
            owner_user_id == user_id
            and stored_reference_number.authority_id == authority_id
            for owner_user_id, stored_reference_number in self.stored_reference_numbers
        ):
            return None
        created_reference_number = DecryptedReferenceNumber(
            id=uuid4(),
            authority_id=authority_id,
            reference_label=reference_label,
            reference_number=reference_number,
            updated_at=FAKE_REFERENCE_NUMBER_UPDATED_AT,
        )
        self.stored_reference_numbers.append((user_id, created_reference_number))
        return created_reference_number
