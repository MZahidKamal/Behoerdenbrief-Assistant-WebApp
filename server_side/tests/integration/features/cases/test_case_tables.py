"""Integration tests: the four tables of the cases (T-410) on the TestDB.

The rows are written through the models with a real session, so the models and
the migration are checked together. A refused row must name its own constraint
or give the error code of a trigger, so a test can never pass because of
another error.

The migration tests are normal `def` functions, not `async def`, for the same
reason as in `test_alembic_migrations.py`: our `env.py` calls
`asyncio.run(...)`.
"""

import asyncio
from collections.abc import Callable
from typing import Final
from uuid import UUID, uuid4

import allure
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.features.authorities.models import Authority
from app.features.cases.constants import CaseReferenceKind
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.letters.models import Letter, LetterHeaderVersion
from app.features.users.models import User
from tests.factories.cases import (
    build_case_contact_version,
    build_case_reference_number,
    build_letter_case,
    build_user_authority_case,
)
from tests.factories.letters import build_letter, build_letter_header_version
from tests.support.allure_stories import story
from tests.support.case_rows import SavedCase, add_case_of_letter, add_new_case
from tests.support.database_cleanup import empty_application_tables
from tests.support.database_errors import get_sqlstate_of_statement
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_letter,
    add_new_user,
)
from tests.support.default_rights import (
    DATA_API_ROLE_NAMES,
    read_function_rights,
    read_table_rights,
)
from tests.support.migrations import (
    open_default_rights_at_revision,
    read_schema_snapshot,
)
from tests.support.table_catalog import (
    DENY_ALL_ROW_LEVEL_SECURITY,
    read_check_names,
    read_constraint_definition,
    read_index_definitions,
    read_row_level_security,
    read_trigger_definitions,
)
from tests.support.worker_runtime import use_own_session

pytestmark = [allure.feature("cases")]

TABLE_STORY = "DATA_MODEL §3.12"
RELATIONSHIP_STORY = "DATA_MODEL §4"
INDEX_STORY = "DATA_MODEL §7"
RIGHTS_STORY = "DATA_MODEL §8"
TRIGGER_STORY = "DATA_MODEL §9"

CASE_TABLE_NAMES: Final = (
    "user_authority_cases",
    "letter_cases",
    "case_reference_numbers",
    "case_contact_versions",
)
HISTORY_TABLE_NAMES: Final = ("case_reference_numbers", "case_contact_versions")
TRIGGER_FUNCTION_NAMES: Final = (
    "reject_case_reference_number_change",
    "reject_case_contact_version_change",
)

TRIGGER_ERROR_SQLSTATE: Final = "P0001"
FOREIGN_KEY_ERROR_SQLSTATE: Final = "23503"

# The migration just before `add_case_tables`.
PREVIOUS_MIGRATION_REVISION_ID: Final = "b3e8d15c7f42"

# A new value for each column of the history that no update may ever change.
FIXED_COLUMN_CHANGES: Final[dict[str, dict[str, object]]] = {
    "case_reference_numbers": {
        "id": text("gen_random_uuid()"),
        "case_id": text("gen_random_uuid()"),
        "source_letter_id": text("gen_random_uuid()"),
        "source_header_version_id": text("gen_random_uuid()"),
        "source_letter_date": text("source_letter_date + 1"),
        "reference_kind": "kundennummer",
        "reference_label": "Kundennummer",
        "created_at": text("created_at + interval '1 second'"),
    },
    "case_contact_versions": {
        "id": text("gen_random_uuid()"),
        "case_id": text("gen_random_uuid()"),
        "source_letter_id": text("gen_random_uuid()"),
        "source_header_version_id": text("gen_random_uuid()"),
        "source_letter_date": text("source_letter_date + 1"),
        "created_at": text("created_at + interval '1 second'"),
    },
}
ENCRYPTED_COLUMNS: Final[dict[str, tuple[str, ...]]] = {
    "case_reference_numbers": ("reference_value_encrypted",),
    "case_contact_versions": (
        "department_encrypted",
        "officer_name_encrypted",
        "phone_encrypted",
        "email_encrypted",
        "address_encrypted",
    ),
}
CONTACT_COLUMNS: Final = ENCRYPTED_COLUMNS["case_contact_versions"]


def _give_new_key(value: bytes) -> bytes:
    # The first byte is the version of the key. The length stays the same.
    return b"\x02" + value[1:]


def _change_content(value: bytes) -> bytes:
    # The same key and the same length, but another content.
    return value[:-1] + bytes([value[-1] ^ 1])


def _get_history_row(
    saved_case: SavedCase, table_name: str
) -> CaseReferenceNumber | CaseContactVersion:
    if table_name == "case_reference_numbers":
        return saved_case.reference_number
    return saved_case.contact_version


async def _update_history_row(
    session: AsyncSession, saved_case: SavedCase, table_name: str, **values: object
) -> str | None:
    # A plain UPDATE, because a session leaves out values that are equal.
    table = Base.metadata.tables[table_name]
    return await get_sqlstate_of_statement(
        session,
        update(table)
        .where(table.c.id == _get_history_row(saved_case, table_name).id)
        .values(values),
    )


async def _read_ids(session: AsyncSession, id_column: object) -> set[UUID]:
    return set((await session.scalars(select(id_column))).all())  # type: ignore[call-overload]  # Every caller gives a column.


async def _add_case_with_second_letter(
    session: AsyncSession,
) -> tuple[SavedCase, Letter, LetterHeaderVersion]:
    # The second letter is of the same user, but not linked to the case.
    saved_case = await add_new_case(session)
    user_id = saved_case.case.user_id
    letter = build_letter(user_id)
    await add_and_flush(session, letter)
    version = build_letter_header_version(letter.id, user_id)
    await add_and_flush(session, version)
    return saved_case, letter, version


# Values of single rows.


@story(TABLE_STORY)
async def test_case_with_its_history_saves_with_database_defaults(
    test_database_session: AsyncSession,
) -> None:
    """Every row is found again, with the start time of the transaction."""
    saved_case = await add_new_case(test_database_session)

    current_time = await test_database_session.scalar(select(text("now()")))
    assert saved_case.case.created_at == current_time
    assert saved_case.case.updated_at == current_time
    for row in (
        saved_case.link,
        saved_case.reference_number,
        saved_case.contact_version,
    ):
        assert row.created_at == current_time


@story(TABLE_STORY)
@pytest.mark.parametrize("table_name", HISTORY_TABLE_NAMES)
async def test_history_row_without_a_letter_date_can_be_saved(
    test_database_session: AsyncSession, table_name: str
) -> None:
    """The header of a letter can have no letter date."""
    saved_case = await add_new_case(test_database_session)
    history_row = _get_history_row(saved_case, table_name)

    row = (
        build_case_reference_number
        if table_name == "case_reference_numbers"
        else build_case_contact_version
    )(
        saved_case.case.id,
        history_row.source_letter_id,
        history_row.source_header_version_id,
        source_letter_date=None,
    )
    await add_and_flush(test_database_session, row)

    await test_database_session.refresh(row)
    assert row.source_letter_date is None


@story(TABLE_STORY)
@pytest.mark.parametrize(
    ("table_name", "column_name"),
    [
        ("user_authority_cases", "user_id"),
        ("user_authority_cases", "authority_id"),
        ("user_authority_cases", "case_reference_kind"),
        ("user_authority_cases", "case_reference_label"),
        ("user_authority_cases", "case_reference_value_encrypted"),
        ("user_authority_cases", "case_reference_lookup_hash"),
        ("letter_cases", "user_id"),
        ("case_reference_numbers", "case_id"),
        ("case_reference_numbers", "source_letter_id"),
        ("case_reference_numbers", "source_header_version_id"),
        ("case_reference_numbers", "reference_kind"),
        ("case_reference_numbers", "reference_label"),
        ("case_reference_numbers", "reference_value_encrypted"),
        ("case_contact_versions", "case_id"),
        ("case_contact_versions", "source_letter_id"),
        ("case_contact_versions", "source_header_version_id"),
    ],
)
async def test_insert_fails_when_a_required_value_is_missing(
    test_database_session: AsyncSession, table_name: str, column_name: str
) -> None:
    """The database refuses NULL, also when the service forgets a value."""
    saved_case, letter, _version = await _add_case_with_second_letter(
        test_database_session
    )
    case = saved_case.case
    source_ids = (
        case.id,
        saved_case.reference_number.source_letter_id,
        saved_case.reference_number.source_header_version_id,
    )
    build_row: dict[str, Callable[[], Base]] = {
        "user_authority_cases": lambda: build_user_authority_case(
            case.user_id, case.authority_id
        ),
        "letter_cases": lambda: build_letter_case(letter.id, case.id, case.user_id),
        "case_reference_numbers": lambda: build_case_reference_number(*source_ids),
        "case_contact_versions": lambda: build_case_contact_version(*source_ids),
    }
    row = build_row[table_name]()
    setattr(row, column_name, None)

    with pytest.raises(IntegrityError, match=f'null value in column "{column_name}"'):
        await add_and_flush(test_database_session, row)


@story("PRD C-01")
@pytest.mark.parametrize("kind", list(CaseReferenceKind))
async def test_every_kind_of_the_prd_can_be_saved(
    test_database_session: AsyncSession, kind: CaseReferenceKind
) -> None:
    """All four kinds make a case and stand in its history."""
    saved_case = await add_new_case(test_database_session)
    number = saved_case.reference_number

    await add_and_flush(
        test_database_session,
        build_user_authority_case(
            saved_case.case.user_id,
            saved_case.case.authority_id,
            case_reference_kind=kind,
        ),
    )
    await add_and_flush(
        test_database_session,
        build_case_reference_number(
            number.case_id,
            number.source_letter_id,
            number.source_header_version_id,
            reference_kind=kind,
        ),
    )

    for column in (
        UserAuthorityCase.case_reference_kind,
        CaseReferenceNumber.reference_kind,
    ):
        kinds = (await test_database_session.scalars(select(column))).all()
        assert set(kinds) == {CaseReferenceKind.AKTENZEICHEN, kind}


@story(TABLE_STORY)
@pytest.mark.parametrize(
    ("changed_values", "constraint_name"),
    [
        ({"case_reference_kind": "other"}, "case_reference_kind_allowed_values"),
        ({"case_reference_label": ""}, "case_reference_label_length"),
        ({"case_reference_label": "a" * 51}, "case_reference_label_length"),
        ({"case_reference_label": " Nummer"}, "case_reference_label_trimmed"),
        ({"case_reference_lookup_hash": "a" * 63}, "case_reference_lookup_hash_format"),
        ({"case_reference_lookup_hash": "a" * 65}, "case_reference_lookup_hash_format"),
        ({"case_reference_lookup_hash": "A" * 64}, "case_reference_lookup_hash_format"),
        ({"case_reference_lookup_hash": "g" * 64}, "case_reference_lookup_hash_format"),
    ],
    ids=[
        "kind_other",
        "empty_label",
        "long_label",
        "space_before_label",
        "short_hash",
        "long_hash",
        "hash_in_capitals",
        "hash_is_not_hexadecimal",
    ],
)
async def test_check_refuses_a_wrong_case(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    constraint_name: str,
) -> None:
    """Every rule of the case has its own name."""
    user = await add_new_user(test_database_session)
    authority = await add_new_authority(test_database_session)

    with pytest.raises(
        IntegrityError, match=f"ck_user_authority_cases_{constraint_name}"
    ):
        await add_and_flush(
            test_database_session,
            build_user_authority_case(user.id, authority.id, **changed_values),
        )


@story(TABLE_STORY)
@pytest.mark.parametrize(
    ("changed_values", "constraint_name"),
    [
        ({"reference_kind": "other"}, "reference_kind_allowed_values"),
        ({"reference_label": ""}, "reference_label_length"),
        ({"reference_label": "a" * 51}, "reference_label_length"),
        ({"reference_label": "Nummer "}, "reference_label_trimmed"),
    ],
    ids=["kind_other", "empty_label", "long_label", "space_after_label"],
)
async def test_check_refuses_a_wrong_reference_number(
    test_database_session: AsyncSession,
    changed_values: dict[str, object],
    constraint_name: str,
) -> None:
    """The kind `other` does not stand in the history either."""
    number = (await add_new_case(test_database_session)).reference_number

    with pytest.raises(
        IntegrityError, match=f"ck_case_reference_numbers_{constraint_name}"
    ):
        await add_and_flush(
            test_database_session,
            build_case_reference_number(
                number.case_id,
                number.source_letter_id,
                number.source_header_version_id,
                **changed_values,
            ),
        )


@story("API_DESIGN §1.12")
async def test_label_of_the_longest_length_can_be_saved(
    test_database_session: AsyncSession,
) -> None:
    """The database counts characters and not bytes."""
    longest_label = "Ä" * 50
    number = (await add_new_case(test_database_session)).reference_number
    case = await test_database_session.get_one(UserAuthorityCase, number.case_id)

    for row in (
        build_user_authority_case(
            case.user_id, case.authority_id, case_reference_label=longest_label
        ),
        build_case_reference_number(
            number.case_id,
            number.source_letter_id,
            number.source_header_version_id,
            reference_label=longest_label,
        ),
    ):
        await add_and_flush(test_database_session, row)

    labels = await test_database_session.scalars(
        select(UserAuthorityCase.case_reference_label)
    )
    assert longest_label in labels.all()


@story(TABLE_STORY)
@pytest.mark.parametrize("filled_column_name", CONTACT_COLUMNS)
async def test_contact_with_only_one_value_can_be_saved(
    test_database_session: AsyncSession, filled_column_name: str
) -> None:
    """Each of the five values alone is enough."""
    contact = (await add_new_case(test_database_session)).contact_version

    await add_and_flush(
        test_database_session,
        build_case_contact_version(
            contact.case_id,
            contact.source_letter_id,
            contact.source_header_version_id,
            **{name: None for name in CONTACT_COLUMNS if name != filled_column_name},
        ),
    )

    assert len(await _read_ids(test_database_session, CaseContactVersion.id)) == 2


@story(TABLE_STORY)
async def test_contact_without_any_value_is_refused(
    test_database_session: AsyncSession,
) -> None:
    """An empty contact would hide the real one of an older letter."""
    contact = (await add_new_case(test_database_session)).contact_version

    with pytest.raises(IntegrityError, match="ck_case_contact_versions_has_a_value"):
        await add_and_flush(
            test_database_session,
            build_case_contact_version(
                contact.case_id,
                contact.source_letter_id,
                contact.source_header_version_id,
                **dict.fromkeys(CONTACT_COLUMNS),
            ),
        )


# One case for one number.


@story(INDEX_STORY)
async def test_same_case_twice_is_refused(test_database_session: AsyncSession) -> None:
    """The same hash at the same authority is the same case."""
    case = (await add_new_case(test_database_session)).case

    with pytest.raises(
        IntegrityError, match="uq_user_authority_cases_user_authority_lookup_hash"
    ):
        await add_and_flush(
            test_database_session,
            build_user_authority_case(
                case.user_id,
                case.authority_id,
                case_reference_lookup_hash=case.case_reference_lookup_hash,
            ),
        )


@story(INDEX_STORY)
@pytest.mark.parametrize("other_part", ["user", "authority", "hash"])
async def test_case_that_differs_in_one_part_is_another_case(
    test_database_session: AsyncSession, other_part: str
) -> None:
    """The user, the authority and the hash count together."""
    case = (await add_new_case(test_database_session)).case
    other_user = await add_new_user(test_database_session)
    other_authority = await add_new_authority(test_database_session)

    await add_and_flush(
        test_database_session,
        build_user_authority_case(
            other_user.id if other_part == "user" else case.user_id,
            other_authority.id if other_part == "authority" else case.authority_id,
            case_reference_lookup_hash=(
                "0" * 64 if other_part == "hash" else case.case_reference_lookup_hash
            ),
        ),
    )

    assert len(await _read_ids(test_database_session, UserAuthorityCase.id)) == 2


# The owner and the source of each row.


@story(RELATIONSHIP_STORY)
@pytest.mark.parametrize(
    ("named_owner", "constraint_name"),
    [
        ("owner_of_letter", "fk_letter_cases_case_id_user_authority_cases"),
        ("owner_of_case", "fk_letter_cases_letter_id_letters"),
    ],
)
async def test_link_between_two_users_is_refused(
    test_database_session: AsyncSession, named_owner: str, constraint_name: str
) -> None:
    """No owner in the row can make a foreign letter fit to a case."""
    case = (await add_new_case(test_database_session)).case
    foreign_letter = await add_new_letter(test_database_session)
    user_id = (
        foreign_letter.user_id if named_owner == "owner_of_letter" else case.user_id
    )

    with pytest.raises(IntegrityError, match=constraint_name):
        await add_and_flush(
            test_database_session,
            build_letter_case(foreign_letter.id, case.id, user_id),
        )


@story(RELATIONSHIP_STORY)
@pytest.mark.parametrize("table_name", ["letter_cases", "user_authority_cases"])
async def test_owner_of_a_linked_row_cannot_be_changed(
    test_database_session: AsyncSession, table_name: str
) -> None:
    """An update cannot give a case or a link to another user."""
    saved_case = await add_new_case(test_database_session)
    other_user = await add_new_user(test_database_session)

    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        update(Base.metadata.tables[table_name]).values(user_id=other_user.id),
    )

    assert sqlstate == FOREIGN_KEY_ERROR_SQLSTATE
    await test_database_session.refresh(saved_case.case)
    assert saved_case.case.user_id != other_user.id


@story(RELATIONSHIP_STORY)
@pytest.mark.parametrize("table_name", HISTORY_TABLE_NAMES)
async def test_history_of_a_letter_that_is_not_linked_is_refused(
    test_database_session: AsyncSession, table_name: str
) -> None:
    """The letter and its version exist, but the letter has no link."""
    saved_case, letter, version = await _add_case_with_second_letter(
        test_database_session
    )
    build_row = (
        build_case_reference_number
        if table_name == "case_reference_numbers"
        else build_case_contact_version
    )

    with pytest.raises(
        IntegrityError, match=f"fk_{table_name}_source_letter_id_letter_cases"
    ):
        await add_and_flush(
            test_database_session, build_row(saved_case.case.id, letter.id, version.id)
        )


@story(RELATIONSHIP_STORY)
@pytest.mark.parametrize("table_name", HISTORY_TABLE_NAMES)
async def test_header_version_of_another_letter_is_refused(
    test_database_session: AsyncSession, table_name: str
) -> None:
    """Both letters are linked to the case, so only the version is wrong."""
    saved_case, letter, _version = await _add_case_with_second_letter(
        test_database_session
    )
    case = saved_case.case
    await add_and_flush(
        test_database_session, build_letter_case(letter.id, case.id, case.user_id)
    )
    foreign_version_id = saved_case.reference_number.source_header_version_id
    build_row = (
        build_case_reference_number
        if table_name == "case_reference_numbers"
        else build_case_contact_version
    )

    with pytest.raises(IntegrityError, match=f"fk_{table_name}_header_version_letter"):
        await add_and_flush(
            test_database_session, build_row(case.id, letter.id, foreign_version_id)
        )


@story(RELATIONSHIP_STORY)
@pytest.mark.parametrize(
    ("constraint_name", "definition"),
    [
        (
            "fk_user_authority_cases_user_id_users",
            "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE",
        ),
        (
            "fk_user_authority_cases_authority_id_authorities",
            "FOREIGN KEY (authority_id) REFERENCES authorities(id) ON DELETE RESTRICT",
        ),
        (
            "fk_letter_cases_letter_id_letters",
            "FOREIGN KEY (letter_id, user_id) REFERENCES letters(id, user_id) "
            "ON DELETE CASCADE",
        ),
        (
            "fk_letter_cases_case_id_user_authority_cases",
            "FOREIGN KEY (case_id, user_id) "
            "REFERENCES user_authority_cases(id, user_id) ON DELETE CASCADE",
        ),
        *(
            definition
            for table_name in HISTORY_TABLE_NAMES
            for definition in (
                (
                    f"fk_{table_name}_source_letter_id_letter_cases",
                    "FOREIGN KEY (source_letter_id, case_id) "
                    "REFERENCES letter_cases(letter_id, case_id) ON DELETE CASCADE",
                ),
                (
                    f"fk_{table_name}_header_version_letter",
                    "FOREIGN KEY (source_header_version_id, source_letter_id) "
                    "REFERENCES letter_header_versions(id, letter_id) "
                    "ON DELETE CASCADE",
                ),
            )
        ),
    ],
)
async def test_foreign_keys_name_both_columns(
    test_database_session: AsyncSession, constraint_name: str, definition: str
) -> None:
    """The pairs are the protection, so each one is written out here."""
    assert (
        await read_constraint_definition(test_database_session, constraint_name)
        == definition
    )


# What a deletion takes with it.


@story("PRD H-04")
async def test_delete_of_a_letter_takes_only_its_own_rows(
    test_database_session: AsyncSession,
) -> None:
    """The case stays with the rows of the other letter."""
    # Arrange: a second letter of the same case, and the case of another user.
    saved_case, letter, version = await _add_case_with_second_letter(
        test_database_session
    )
    case = saved_case.case
    second_number = build_case_reference_number(case.id, letter.id, version.id)
    second_contact = build_case_contact_version(case.id, letter.id, version.id)
    for row in (
        build_letter_case(letter.id, case.id, case.user_id),
        second_number,
        second_contact,
    ):
        await add_and_flush(test_database_session, row)
    foreign_case = await add_new_case(test_database_session)

    # Act
    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        delete(Letter).where(Letter.id == saved_case.link.letter_id),
    )

    # Assert
    assert sqlstate is None
    session = test_database_session
    assert await _read_ids(session, UserAuthorityCase.id) == {
        case.id,
        foreign_case.case.id,
    }
    assert await _read_ids(session, LetterCase.letter_id) == {
        letter.id,
        foreign_case.link.letter_id,
    }
    assert await _read_ids(session, CaseReferenceNumber.id) == {
        second_number.id,
        foreign_case.reference_number.id,
    }
    assert await _read_ids(session, CaseContactVersion.id) == {
        second_contact.id,
        foreign_case.contact_version.id,
    }


@story(RELATIONSHIP_STORY)
@pytest.mark.parametrize("deleted_table_name", ["user_authority_cases", "letter_cases"])
async def test_delete_of_a_case_or_a_link_takes_the_history(
    test_database_session: AsyncSession, deleted_table_name: str
) -> None:
    """The letter and its header versions stay."""
    saved_case = await add_new_case(test_database_session)
    foreign_case = await add_new_case(test_database_session)
    deleted_table = Base.metadata.tables[deleted_table_name]

    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        delete(deleted_table).where(deleted_table.c.user_id == saved_case.case.user_id),
    )

    assert sqlstate is None
    session = test_database_session
    foreign_letter_ids = {foreign_case.link.letter_id}
    assert await _read_ids(session, LetterCase.letter_id) == foreign_letter_ids
    for id_column in (
        CaseReferenceNumber.source_letter_id,
        CaseContactVersion.source_letter_id,
    ):
        assert await _read_ids(session, id_column) == foreign_letter_ids
    letter_ids = foreign_letter_ids | {saved_case.link.letter_id}
    assert await _read_ids(session, Letter.id) == letter_ids
    assert await _read_ids(session, LetterHeaderVersion.letter_id) == letter_ids


@story(RELATIONSHIP_STORY)
async def test_delete_of_a_user_takes_the_cases(
    test_database_session: AsyncSession,
) -> None:
    """Only a user without letters can really be deleted."""
    user = await add_new_user(test_database_session)
    authority = await add_new_authority(test_database_session)
    await add_and_flush(
        test_database_session, build_user_authority_case(user.id, authority.id)
    )
    foreign_case = await add_new_case(test_database_session)

    sqlstate = await get_sqlstate_of_statement(
        test_database_session, delete(User).where(User.id == user.id)
    )

    assert sqlstate is None
    assert await _read_ids(test_database_session, UserAuthorityCase.id) == {
        foreign_case.case.id
    }


@story(RELATIONSHIP_STORY)
async def test_authority_with_a_case_cannot_be_deleted(
    test_database_session: AsyncSession,
) -> None:
    """An admin never takes the cases of the users away."""
    case = (await add_new_case(test_database_session)).case

    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        delete(Authority).where(Authority.id == case.authority_id),
    )

    # Postgres gives RESTRICT a code of its own from version 18 on.
    assert sqlstate in {FOREIGN_KEY_ERROR_SQLSTATE, "23001"}


@story(TRIGGER_STORY)
@pytest.mark.parametrize("table_name", HISTORY_TABLE_NAMES)
async def test_history_rows_of_one_letter_can_be_deleted(
    test_database_session: AsyncSession, table_name: str
) -> None:
    """A new header version replaces the rows of its letter."""
    saved_case = await add_new_case(test_database_session)
    table = Base.metadata.tables[table_name]

    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        delete(table).where(table.c.source_letter_id == saved_case.link.letter_id),
    )

    assert sqlstate is None
    assert await _read_ids(test_database_session, table.c.id) == set()


# The history is insert-only.


@story(TRIGGER_STORY)
@pytest.mark.parametrize("is_key_changed_too", [False, True], ids=["alone", "with_key"])
@pytest.mark.parametrize(
    ("table_name", "column_name"),
    [
        (table_name, column_name)
        for table_name, changes in FIXED_COLUMN_CHANGES.items()
        for column_name in changes
    ],
)
async def test_trigger_refuses_a_change_of_every_fixed_column(
    test_database_session: AsyncSession,
    table_name: str,
    column_name: str,
    is_key_changed_too: bool,
) -> None:
    """Alone, and hidden in an update that would be allowed."""
    saved_case = await add_new_case(test_database_session)
    row = _get_history_row(saved_case, table_name)
    changed_values = {column_name: FIXED_COLUMN_CHANGES[table_name][column_name]}
    if is_key_changed_too:
        changed_values |= {
            name: _give_new_key(getattr(row, name))
            for name in ENCRYPTED_COLUMNS[table_name]
        }

    sqlstate = await _update_history_row(
        test_database_session, saved_case, table_name, **changed_values
    )

    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@story(TRIGGER_STORY)
@pytest.mark.parametrize("table_name", HISTORY_TABLE_NAMES)
async def test_trigger_refuses_to_remove_or_add_a_letter_date(
    test_database_session: AsyncSession, table_name: str
) -> None:
    """NULL is a value of its own for the comparison."""
    dated_case, letter, version = await _add_case_with_second_letter(
        test_database_session
    )
    undated_case = await add_case_of_letter(
        test_database_session,
        user_id=letter.user_id,
        authority_id=dated_case.case.authority_id,
        letter_id=letter.id,
        header_version_id=version.id,
        source_letter_date=None,
    )

    for saved_case, new_date in (
        (dated_case, None),
        (undated_case, text("DATE '2026-11-28'")),
    ):
        row = _get_history_row(saved_case, table_name)
        new_keys = {
            name: _give_new_key(getattr(row, name))
            for name in ENCRYPTED_COLUMNS[table_name]
        }
        sqlstate = await _update_history_row(
            test_database_session,
            saved_case,
            table_name,
            source_letter_date=new_date,
            **new_keys,
        )
        assert sqlstate == TRIGGER_ERROR_SQLSTATE


@story(TRIGGER_STORY)
@pytest.mark.parametrize(
    "change_value",
    [
        _change_content,
        lambda value: _give_new_key(value) + b"x",
        lambda value: _give_new_key(value)[:-1],
        lambda _value: b"",
        lambda _value: None,
        lambda value: value,
    ],
    ids=[
        "same_key",
        "longer_value",
        "shorter_value",
        "empty_value",
        "null",
        "nothing_changes",
    ],
)
@pytest.mark.parametrize(
    ("table_name", "column_name"),
    [
        (table_name, column_name)
        for table_name, column_names in ENCRYPTED_COLUMNS.items()
        for column_name in column_names
    ],
)
async def test_trigger_refuses_every_other_change_of_a_value(
    test_database_session: AsyncSession,
    table_name: str,
    column_name: str,
    change_value: Callable[[bytes], bytes | None],
) -> None:
    """Only the same value with a new key can be written."""
    saved_case = await add_new_case(test_database_session)
    row = _get_history_row(saved_case, table_name)
    old_value = getattr(row, column_name)

    sqlstate = await _update_history_row(
        test_database_session,
        saved_case,
        table_name,
        **{column_name: change_value(old_value)},
    )

    assert sqlstate == TRIGGER_ERROR_SQLSTATE
    await test_database_session.refresh(row)
    assert getattr(row, column_name) == old_value


@story(TRIGGER_STORY)
@pytest.mark.parametrize("column_name", CONTACT_COLUMNS)
async def test_trigger_refuses_one_wrong_value_beside_new_keys(
    test_database_session: AsyncSession, column_name: str
) -> None:
    """Four good values never hide a changed fifth one."""
    saved_case = await add_new_case(test_database_session)
    contact = saved_case.contact_version
    changed_values = {
        name: _give_new_key(getattr(contact, name)) for name in CONTACT_COLUMNS
    } | {column_name: _change_content(getattr(contact, column_name))}

    sqlstate = await _update_history_row(
        test_database_session, saved_case, "case_contact_versions", **changed_values
    )

    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@story(TRIGGER_STORY)
@pytest.mark.parametrize("column_name", CONTACT_COLUMNS)
async def test_trigger_refuses_to_fill_an_empty_value(
    test_database_session: AsyncSession, column_name: str
) -> None:
    """A value that the letter did not have cannot come later."""
    first_contact = (await add_new_case(test_database_session)).contact_version
    contact = build_case_contact_version(
        first_contact.case_id,
        first_contact.source_letter_id,
        first_contact.source_header_version_id,
        **{column_name: None},
    )
    await add_and_flush(test_database_session, contact)
    changed_values = {
        name: _give_new_key(getattr(contact, name))
        for name in CONTACT_COLUMNS
        if name != column_name
    } | {column_name: b"\x02invented"}
    table = Base.metadata.tables["case_contact_versions"]

    sqlstate = await get_sqlstate_of_statement(
        test_database_session,
        update(table).where(table.c.id == contact.id).values(changed_values),
    )

    assert sqlstate == TRIGGER_ERROR_SQLSTATE


@story("SECURITY §5.3")
@pytest.mark.parametrize(
    ("table_name", "column_names"),
    [
        ("case_reference_numbers", ENCRYPTED_COLUMNS["case_reference_numbers"]),
        ("case_contact_versions", CONTACT_COLUMNS),
        # A value that cannot be read keeps its old key.
        *(("case_contact_versions", (name,)) for name in CONTACT_COLUMNS),
    ],
)
async def test_values_can_get_a_new_key(
    test_database_session: AsyncSession, table_name: str, column_names: tuple[str, ...]
) -> None:
    """All values together, or only some of them."""
    saved_case = await add_new_case(test_database_session)
    row = _get_history_row(saved_case, table_name)
    new_values = {name: _give_new_key(getattr(row, name)) for name in column_names}

    sqlstate = await _update_history_row(
        test_database_session, saved_case, table_name, **new_values
    )

    assert sqlstate is None
    await test_database_session.refresh(row)
    assert {name: getattr(row, name) for name in column_names} == new_values


@story(TRIGGER_STORY)
@pytest.mark.parametrize("table_name", HISTORY_TABLE_NAMES)
def test_trigger_tests_know_every_column_of_the_history(table_name: str) -> None:
    """A new column must also go into the trigger function and the tests above."""
    column_names = {column.name for column in Base.metadata.tables[table_name].columns}

    assert column_names == {
        *FIXED_COLUMN_CHANGES[table_name],
        *ENCRYPTED_COLUMNS[table_name],
    }


# What the migration has made.


@story(TRIGGER_STORY)
async def test_case_tables_have_their_checks_and_triggers(
    test_database_session: AsyncSession,
) -> None:
    """The names are written out, so nothing disappears unnoticed."""
    triggers = {
        name: await read_trigger_definitions(test_database_session, name)
        for name in CASE_TABLE_NAMES
    }
    check_names = {
        name: set(await read_check_names(test_database_session, name))
        for name in CASE_TABLE_NAMES
    }

    assert triggers == {
        "user_authority_cases": [
            "CREATE TRIGGER set_updated_at_on_user_authority_cases "
            "BEFORE UPDATE ON public.user_authority_cases "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        ],
        "letter_cases": [],
        "case_reference_numbers": [
            "CREATE TRIGGER "
            "reject_case_reference_number_change_on_case_reference_numbers "
            "BEFORE UPDATE ON public.case_reference_numbers "
            "FOR EACH ROW EXECUTE FUNCTION reject_case_reference_number_change()"
        ],
        "case_contact_versions": [
            "CREATE TRIGGER "
            "reject_case_contact_version_change_on_case_contact_versions "
            "BEFORE UPDATE ON public.case_contact_versions "
            "FOR EACH ROW EXECUTE FUNCTION reject_case_contact_version_change()"
        ],
    }
    assert check_names == {
        "user_authority_cases": {
            "ck_user_authority_cases_case_reference_kind_allowed_values",
            "ck_user_authority_cases_case_reference_label_length",
            "ck_user_authority_cases_case_reference_label_trimmed",
            "ck_user_authority_cases_case_reference_lookup_hash_format",
        },
        "letter_cases": set(),
        "case_reference_numbers": {
            "ck_case_reference_numbers_reference_kind_allowed_values",
            "ck_case_reference_numbers_reference_label_length",
            "ck_case_reference_numbers_reference_label_trimmed",
        },
        "case_contact_versions": {"ck_case_contact_versions_has_a_value"},
    }


@story(INDEX_STORY)
async def test_case_tables_have_the_indexes_of_the_data_model(
    test_database_session: AsyncSession,
) -> None:
    """A letter without a date comes last in the order of the history."""
    indexes = {
        name: set(await read_index_definitions(test_database_session, name))
        for name in CASE_TABLE_NAMES
    }

    history_indexes = {
        table_name: {
            f"CREATE UNIQUE INDEX pk_{table_name} "
            f"ON public.{table_name} USING btree (id)",
            f"CREATE INDEX ix_{table_name}_case_id_source_letter_date "
            f"ON public.{table_name} USING btree "
            "(case_id, source_letter_date DESC NULLS LAST)",
            f"CREATE INDEX ix_{table_name}_source_letter_id "
            f"ON public.{table_name} USING btree (source_letter_id)",
        }
        for table_name in HISTORY_TABLE_NAMES
    }
    assert indexes == history_indexes | {
        "user_authority_cases": {
            "CREATE UNIQUE INDEX pk_user_authority_cases "
            "ON public.user_authority_cases USING btree (id)",
            "CREATE UNIQUE INDEX uq_user_authority_cases_user_authority_lookup_hash "
            "ON public.user_authority_cases USING btree "
            "(user_id, authority_id, case_reference_lookup_hash)",
            "CREATE UNIQUE INDEX uq_user_authority_cases_id_user_id "
            "ON public.user_authority_cases USING btree (id, user_id)",
            "CREATE INDEX ix_user_authority_cases_authority_id "
            "ON public.user_authority_cases USING btree (authority_id)",
        },
        "letter_cases": {
            "CREATE UNIQUE INDEX pk_letter_cases "
            "ON public.letter_cases USING btree (letter_id, case_id)",
            "CREATE INDEX ix_letter_cases_case_id "
            "ON public.letter_cases USING btree (case_id)",
        },
    }


@story(RIGHTS_STORY)
@pytest.mark.parametrize("table_name", CASE_TABLE_NAMES)
async def test_case_tables_have_deny_all_row_level_security(
    test_database_session: AsyncSession, table_name: str
) -> None:
    """The Data API can read and write nothing."""
    row_level_security = await read_row_level_security(
        test_database_session, table_name
    )

    assert row_level_security == DENY_ALL_ROW_LEVEL_SECURITY


@story(RIGHTS_STORY)
def test_upgrade_revokes_all_rights_when_default_rights_are_open(
    migrated_test_database_url: SecretStr,
) -> None:
    """Without open default rights this test would pass without any revoke."""
    with open_default_rights_at_revision(
        migrated_test_database_url, PREVIOUS_MIGRATION_REVISION_ID
    ) as alembic_configuration:
        command.upgrade(alembic_configuration, "head")

        no_rights = dict.fromkeys(DATA_API_ROLE_NAMES, False)
        for table_name in CASE_TABLE_NAMES:
            table_rights = asyncio.run(
                read_table_rights(migrated_test_database_url, f"public.{table_name}")
            )
            assert table_rights == no_rights, table_name
        for function_name in TRIGGER_FUNCTION_NAMES:
            function_rights = asyncio.run(
                read_function_rights(
                    migrated_test_database_url, f"public.{function_name}()"
                )
            )
            assert function_rights == no_rights, function_name


@story("RULES §9")
def test_migration_goes_down_and_up_again_with_rows(
    alembic_configuration_at_head: Config, migrated_test_database_url: SecretStr
) -> None:
    """The downgrade leaves nothing behind, and the upgrade makes it all again."""

    async def save_rows(session: AsyncSession) -> None:
        await empty_application_tables(await session.connection())
        await add_new_case(session)

    asyncio.run(use_own_session(migrated_test_database_url, save_rows))
    schema_at_head = asyncio.run(read_schema_snapshot(migrated_test_database_url))

    # Act and assert: nothing names one of the new objects any more.
    command.downgrade(alembic_configuration_at_head, PREVIOUS_MIGRATION_REVISION_ID)
    old_schema = asyncio.run(read_schema_snapshot(migrated_test_database_url))
    new_names = (
        *CASE_TABLE_NAMES,
        *TRIGGER_FUNCTION_NAMES,
        "uq_letter_header_versions_id_letter_id",
    )
    left_over_lines = [
        line
        for lines in old_schema.values()
        for line in lines
        if any(name in line for name in new_names)
    ]
    assert left_over_lines == []

    # Act and assert
    command.upgrade(alembic_configuration_at_head, "head")
    assert (
        asyncio.run(read_schema_snapshot(migrated_test_database_url)) == schema_at_head
    )


@story(TABLE_STORY)
async def test_history_of_a_case_needs_a_case(
    test_database_session: AsyncSession,
) -> None:
    """An id that nobody has cannot be linked."""
    letter = await add_new_letter(test_database_session)

    with pytest.raises(
        IntegrityError, match="fk_letter_cases_case_id_user_authority_cases"
    ):
        await add_and_flush(
            test_database_session,
            build_letter_case(letter.id, uuid4(), letter.user_id),
        )
