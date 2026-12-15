"""Seed data: insert the initial rows of `seed/initial_data.toml` (DATA_MODEL §12).

The seed inserts only rows that do not exist yet and never updates or deletes
a row, so changes made by admin are kept (MEMORY D-031). It writes no admin
audit entry: `admin_audit_logs.admin_user_id` needs an admin, and the seed
runs without one (DATA_MODEL §3.10).
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import repository as authorities_repository
from app.features.authorities.schemas import AuthorityCreateRequest


class InitialAuthority(AuthorityCreateRequest):
    """One launch authority of the seed file, with the rules of the admin API.

    An unknown key is refused, so a typo such as `alternative_name` cannot drop
    the other names without a message.
    """

    model_config = ConfigDict(extra="forbid")


class InitialData(BaseModel):
    """The content of the seed file.

    Attributes:
        authorities: The launch authorities (RAG §3.1).
    """

    model_config = ConfigDict(extra="forbid")

    authorities: list[InitialAuthority]


@dataclass(frozen=True)
class AuthoritySeedResult:
    """What the seed did with the authorities.

    Attributes:
        inserted_names: The names of the inserted authorities, in file order.
        skipped_names: The names that existed already, case ignored; their
            rows are left as they are.
    """

    inserted_names: tuple[str, ...]
    skipped_names: tuple[str, ...]


def load_initial_data(seed_file_path: Path) -> InitialData:
    """Read and check the seed file.

    Args:
        seed_file_path: The TOML file with the seed data.

    Returns:
        The checked seed data.

    Raises:
        OSError: The file cannot be read.
        tomllib.TOMLDecodeError: The file is not valid TOML.
        pydantic.ValidationError: A value breaks a rule, or a key is unknown.
    """
    with seed_file_path.open("rb") as seed_file:
        seed_content = tomllib.load(seed_file)
    return InitialData.model_validate(seed_content)


async def insert_missing_authorities(
    database_session: AsyncSession, authorities: Sequence[InitialAuthority]
) -> AuthoritySeedResult:
    """Insert each authority whose name does not exist yet, case ignored.

    An existing row is never changed. The caller commits.

    Args:
        database_session: The session to insert with.
        authorities: The authorities of the seed file.

    Returns:
        The inserted and the skipped names.
    """
    inserted_names: list[str] = []
    skipped_names: list[str] = []
    for authority in authorities:
        # The repository inserts in a savepoint and returns `None` when the
        # name exists already; the savepoint keeps the session usable.
        created_authority = await authorities_repository.create_authority(
            database_session,
            display_name=authority.display_name,
            description=authority.description,
            alternative_names=authority.alternative_names,
            is_active=authority.is_active,
        )
        if created_authority is None:
            skipped_names.append(authority.display_name)
        else:
            inserted_names.append(authority.display_name)
    return AuthoritySeedResult(
        inserted_names=tuple(inserted_names), skipped_names=tuple(skipped_names)
    )


async def seed_initial_data_into_database(
    database_session: AsyncSession, initial_data: InitialData
) -> int:
    """Insert the missing seed rows in one transaction and print what happened.

    Args:
        database_session: The session to insert with.
        initial_data: The checked seed data.

    Returns:
        0, the exit code for success.
    """
    seed_result = await insert_missing_authorities(
        database_session, initial_data.authorities
    )
    await database_session.commit()

    # Authority names are not personal data, so they may be printed.
    print(
        f"Authorities inserted ({len(seed_result.inserted_names)}): "
        f"{', '.join(seed_result.inserted_names) or '-'}"
    )
    print(
        f"Authorities kept as they are ({len(seed_result.skipped_names)}): "
        f"{', '.join(seed_result.skipped_names) or '-'}"
    )
    return 0
