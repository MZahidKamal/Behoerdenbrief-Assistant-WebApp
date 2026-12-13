"""Test accounts with real encrypted identity and address values.

The repository tests and the `GET /me` API tests share them, so the keys, the
invented people and the encryption rule are in one place only (MEMORY D-178,
D-197).
"""

from datetime import date
from uuid import UUID, uuid4

from app.core.encryption import EncryptionKeys, encrypt_text_column_value
from app.features.users.models import User
from app.features.users.repository import UserAddress, UserIdentity
from tests.factories.users import build_user

# Written out on purpose: the tests check the exact table and column names
# that the repository puts into the associated data (MEMORY D-122).
USERS_TABLE_NAME = "users"

# Invented key (RULES §10.2).
FIRST_TEST_KEY = bytes(range(32))
TEST_ENCRYPTION_KEYS = EncryptionKeys(
    keys_by_version={1: FIRST_TEST_KEY}, current_version=1
)

# Invented person and address (RULES §10.2, SECURITY §16a).
FIRST_IDENTITY = UserIdentity(
    first_name="Rahim", last_name="Uddin", date_of_birth=date(1990, 5, 17)
)
FIRST_ADDRESS = UserAddress(
    address_line="Musterstraße 1", postal_code="10115", city="Berlin"
)


def _encrypt_for_column(
    plaintext: str, column_name: str, user_id: UUID, encryption_keys: EncryptionKeys
) -> bytes:
    # Encrypt as the repository must, with the names written out here.
    return encrypt_text_column_value(
        plaintext, USERS_TABLE_NAME, column_name, user_id, encryption_keys
    )


def build_user_with_encrypted_values(
    identity: UserIdentity,
    address: UserAddress | None,
    encryption_keys: EncryptionKeys = TEST_ENCRYPTION_KEYS,
) -> User:
    """Build an unsaved `User` whose identity and address are really encrypted.

    It does not use `create_user`, so a mutation in `create_user` cannot break
    the tests that read the row.

    Args:
        identity: The plain first name, last name and date of birth.
        address: The plain address, or `None` for no address.
        encryption_keys: The keys that encrypt the values.

    Returns:
        The user. Add it to a session to save it.
    """
    user_id = uuid4()
    column_values: dict[str, object] = {
        "id": user_id,
        "first_name_encrypted": _encrypt_for_column(
            identity.first_name, "first_name_encrypted", user_id, encryption_keys
        ),
        "last_name_encrypted": _encrypt_for_column(
            identity.last_name, "last_name_encrypted", user_id, encryption_keys
        ),
        "date_of_birth_encrypted": _encrypt_for_column(
            identity.date_of_birth.isoformat(),
            "date_of_birth_encrypted",
            user_id,
            encryption_keys,
        ),
    }
    if address is not None:
        column_values |= {
            "address_line_encrypted": _encrypt_for_column(
                address.address_line, "address_line_encrypted", user_id, encryption_keys
            ),
            "postal_code_encrypted": _encrypt_for_column(
                address.postal_code, "postal_code_encrypted", user_id, encryption_keys
            ),
            "city_encrypted": _encrypt_for_column(
                address.city, "city_encrypted", user_id, encryption_keys
            ),
        }
    return build_user(**column_values)
