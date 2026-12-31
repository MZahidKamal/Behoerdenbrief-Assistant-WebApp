"""Integration tests: the function that builds the cases of one letter (PRD C-01).

The API tests go through the confirmation and the correction of a header. Here
are the states that only another caller can give to the function, such as the
change of the authority (TASKS T-281).
"""

from datetime import datetime
from uuid import UUID, uuid4

import allure
from pydantic import SecretBytes
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.cases.case_rebuild_service import rebuild_cases_of_letter
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.cases.service import get_case, list_cases
from app.features.letters.constants import LetterKind, LetterProcessingStatus
from app.features.letters.current_header_service import (
    encrypt_header,
    find_confirmed_header,
)
from app.features.letters.models import Letter
from app.features.letters.schemas import LetterHeader
from tests.factories.letters import build_letter_header_version
from tests.support.allure_stories import story
from tests.support.authenticated_requests import NOW
from tests.support.case_requests import build_header, build_number
from tests.support.database_rows import (
    add_and_flush,
    add_new_authority,
    add_new_letter,
    add_new_user,
)
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS

pytestmark = [allure.feature("cases")]

STORY = "PRD C-01"
HASH_KEY = SecretBytes(bytes(range(32)))
CASE_MODELS = (UserAuthorityCase, LetterCase, CaseReferenceNumber, CaseContactVersion)


async def _add_letter_with_number(
    session: AsyncSession,
    *,
    confirmed_at: datetime | None = NOW,
    processing_status: str = LetterProcessingStatus.READY,
) -> Letter:
    letter = await add_new_letter(session, LetterKind.UPLOADED, processing_status)
    version_id = uuid4()
    header = LetterHeader.model_validate(
        build_header(build_number("AZ 1")) | {"deadlines": []}
    )
    version = build_letter_header_version(
        letter.id,
        letter.user_id,
        id=version_id,
        header_encrypted=encrypt_header(header, version_id, TEST_ENCRYPTION_KEYS),
        confirmed_at=confirmed_at,
    )
    await add_and_flush(session, version)
    return letter


async def _rebuild(session: AsyncSession, letter: Letter, user_id: UUID) -> None:
    await rebuild_cases_of_letter(
        session,
        user_id=user_id,
        letter_id=letter.id,
        encryption_keys=TEST_ENCRYPTION_KEYS,
        case_reference_hash_key=HASH_KEY,
    )


async def _count_rows(session: AsyncSession) -> list[int]:
    return [len((await session.execute(select(model))).all()) for model in CASE_MODELS]


@story(STORY)
async def test_new_authority_moves_the_letter_to_another_case(
    test_database_session: AsyncSession,
) -> None:
    """The change of the authority (T-281) only has to call the function again."""
    session = test_database_session
    letter = await _add_letter_with_number(session)
    await _rebuild(session, letter, letter.user_id)
    [old_case_id] = await session.scalars(select(UserAuthorityCase.id))

    new_authority = await add_new_authority(session)
    letter.authority_id = new_authority.id
    await session.flush()
    await _rebuild(session, letter, letter.user_id)

    [new_case] = await session.scalars(select(UserAuthorityCase))
    assert new_case.id != old_case_id
    assert new_case.authority_id == new_authority.id
    assert await _count_rows(session) == [1, 1, 1, 1]


@story(STORY)
async def test_second_rebuild_changes_nothing(
    test_database_session: AsyncSession,
) -> None:
    """A repeated call gives the same case with the same id."""
    session = test_database_session
    letter = await _add_letter_with_number(session)
    await _rebuild(session, letter, letter.user_id)
    old_case_ids = list(await session.scalars(select(UserAuthorityCase.id)))

    await _rebuild(session, letter, letter.user_id)

    assert list(await session.scalars(select(UserAuthorityCase.id))) == old_case_ids
    assert await _count_rows(session) == [1, 1, 1, 1]


@story(STORY)
async def test_unconfirmed_header_and_foreign_user_give_no_case(
    test_database_session: AsyncSession,
) -> None:
    """The function checks both itself, because it has more than one caller."""
    session = test_database_session
    unconfirmed_letter = await _add_letter_with_number(session, confirmed_at=None)
    confirmed_letter = await _add_letter_with_number(session)
    other_user = await add_new_user(session)

    await _rebuild(session, unconfirmed_letter, unconfirmed_letter.user_id)
    await _rebuild(session, confirmed_letter, other_user.id)

    assert await _count_rows(session) == [0, 0, 0, 0]


@story(STORY)
async def test_letter_without_an_authority_gives_no_case(
    test_database_session: AsyncSession,
) -> None:
    """The database allows this state only before the letter is ready."""
    session = test_database_session
    letter = await _add_letter_with_number(
        session, processing_status=LetterProcessingStatus.QUEUED
    )

    await _rebuild(session, letter, letter.user_id)

    assert letter.authority_id is None
    assert await _count_rows(session) == [0, 0, 0, 0]


@story("SECURITY §15")
async def test_no_value_of_a_case_is_in_a_repr(
    test_database_session: AsyncSession,
) -> None:
    """An error report can print any object, so no object shows a value."""
    session = test_database_session
    letter = await _add_letter_with_number(session)
    await _rebuild(session, letter, letter.user_id)

    confirmed_header = await find_confirmed_header(
        session,
        user_id=letter.user_id,
        letter_id=letter.id,
        encryption_keys=TEST_ENCRYPTION_KEYS,
    )
    [case_summary] = await list_cases(
        session,
        user_id=letter.user_id,
        authority_id=None,
        encryption_keys=TEST_ENCRYPTION_KEYS,
    )
    case_details = await get_case(
        session,
        user_id=letter.user_id,
        case_id=case_summary.id,
        encryption_keys=TEST_ENCRYPTION_KEYS,
    )

    assert case_details.reference_numbers[0].value == "AZ 1"
    assert case_details.contacts[0].officer_name == "Frau Möller"
    for printed_object in (confirmed_header, case_summary, case_details):
        printed_text = repr(printed_object)
        assert "AZ 1" not in printed_text
        assert "Möller" not in printed_text
        assert "Rahima" not in printed_text
