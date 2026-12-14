"""A fake of the reference number reads and writes, for service unit tests."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys
from app.features.users.repository import DecryptedReferenceNumber

FAKE_REFERENCE_NUMBER_UPDATED_AT = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
FAKE_REFERENCE_NUMBER_CHANGED_AT = datetime(2026, 1, 16, 10, 0, tzinfo=UTC)


class FakeReferenceNumberRepository:
    """Keeps numbers in memory, with the unique pair of user and authority.

    It matches `ReferenceNumberRepository` of the users service.
    """

    def __init__(self) -> None:
        self.stored_reference_numbers: list[tuple[UUID, DecryptedReferenceNumber]] = []
        self.create_call_count = 0
        self.update_call_count = 0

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

    async def get_decrypted_reference_number_by_id(
        self,
        database_session: AsyncSession,
        *,
        reference_number_id: UUID,
        user_id: UUID,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedReferenceNumber | None:
        """Return the stored number with this id of this user, or `None`."""
        position = self._find_reference_number_position(user_id, reference_number_id)
        if position is None:
            return None
        return self.stored_reference_numbers[position][1]

    async def update_reference_number(
        self,
        database_session: AsyncSession,
        *,
        reference_number_id: UUID,
        user_id: UUID,
        reference_label: str | None,
        reference_number: str | None,
        encryption_keys: EncryptionKeys,
    ) -> DecryptedReferenceNumber | None:
        """Replace the sent values of a stored number, or return `None`."""
        self.update_call_count += 1
        position = self._find_reference_number_position(user_id, reference_number_id)
        if position is None:
            return None
        stored_reference_number = self.stored_reference_numbers[position][1]
        changed_reference_number = DecryptedReferenceNumber(
            id=stored_reference_number.id,
            authority_id=stored_reference_number.authority_id,
            reference_label=(
                stored_reference_number.reference_label
                if reference_label is None
                else reference_label
            ),
            reference_number=(
                stored_reference_number.reference_number
                if reference_number is None
                else reference_number
            ),
            updated_at=FAKE_REFERENCE_NUMBER_CHANGED_AT,
        )
        self.stored_reference_numbers[position] = (user_id, changed_reference_number)
        return changed_reference_number

    async def delete_reference_number(
        self,
        database_session: AsyncSession,
        *,
        reference_number_id: UUID,
        user_id: UUID,
    ) -> bool:
        """Remove a stored number, or return `False` when there is none."""
        position = self._find_reference_number_position(user_id, reference_number_id)
        if position is None:
            return False
        del self.stored_reference_numbers[position]
        return True

    def _find_reference_number_position(
        self, user_id: UUID, reference_number_id: UUID
    ) -> int | None:
        for position, (owner_user_id, stored_reference_number) in enumerate(
            self.stored_reference_numbers
        ):
            if (
                owner_user_id == user_id
                and stored_reference_number.id == reference_number_id
            ):
                return position
        return None
