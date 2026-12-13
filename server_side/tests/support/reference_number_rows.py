"""Reference number rows for tests, with a value that decrypts."""

from uuid import UUID, uuid4

from app.core.encryption import (
    EncryptionKeys,
    decrypt_text_column_value,
    encrypt_text_column_value,
)
from app.features.users.models import UserAuthorityReferenceNumber
from tests.factories.user_authority_reference_numbers import (
    build_user_authority_reference_number,
)

# Written out here, not read from the app, so a wrong name in the app fails
# the tests.
REFERENCE_NUMBERS_TABLE_NAME = "user_authority_reference_numbers"
REFERENCE_NUMBER_COLUMN_NAME = "reference_number_encrypted"


def build_reference_number_with_encrypted_value(
    user_id: UUID,
    authority_id: UUID,
    reference_number: str,
    encryption_keys: EncryptionKeys,
    **column_values: object,
) -> UserAuthorityReferenceNumber:
    """Build an unsaved reference number whose value decrypts with the row id.

    Args:
        user_id: The account that owns the number. The row must exist.
        authority_id: The authority of the number. The row must exist.
        reference_number: The plain number to encrypt.
        encryption_keys: The keys of the app under test.
        **column_values: Other columns to set instead of the invented values;
            not `id` or `reference_number_encrypted`, which this helper sets.

    Returns:
        The reference number. Add it to a session to save it.
    """
    reference_number_id = uuid4()
    return build_user_authority_reference_number(
        user_id,
        authority_id,
        id=reference_number_id,
        reference_number_encrypted=encrypt_text_column_value(
            reference_number,
            REFERENCE_NUMBERS_TABLE_NAME,
            REFERENCE_NUMBER_COLUMN_NAME,
            reference_number_id,
            encryption_keys,
        ),
        **column_values,
    )


def decrypt_stored_reference_number(
    reference_number_row: UserAuthorityReferenceNumber, encryption_keys: EncryptionKeys
) -> str:
    """Decrypt a stored number with the written-out table and column names.

    Args:
        reference_number_row: The row as loaded from the database.
        encryption_keys: The keys of the app under test.

    Returns:
        The plain number.
    """
    return decrypt_text_column_value(
        reference_number_row.reference_number_encrypted,
        REFERENCE_NUMBERS_TABLE_NAME,
        REFERENCE_NUMBER_COLUMN_NAME,
        reference_number_row.id,
        encryption_keys,
    )
