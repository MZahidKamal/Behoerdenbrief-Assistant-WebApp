"""API tests: a letter from a case beside another change (MEMORY D-228, D-384).

Each race uses two real connections (`tests/support/case_races.py`).
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.database import create_session_factory
from app.features.billing.constants import LimitScope
from app.features.cases.models import LetterCase, UserAuthorityCase
from app.features.letters import repository as letters_repository
from app.features.letters import service as letters_service
from app.features.letters.models import Letter, LetterHeaderVersion
from app.features.transactions import service as transactions_service
from app.features.users import repository as users_repository
from app.features.users import service as users_service
from tests.support.authenticated_requests import NOW
from tests.support.case_races import CaseRace, delete_account, start_case_race
from tests.support.case_requests import (
    CaseTestUser,
    build_header,
    build_number,
    count_saved_rows,
    save_case_test_user,
)
from tests.support.form_requests import build_form, build_form_part
from tests.support.letter_requests import read_upload_state, upload_to_application
from tests.support.uploaded_file_samples import JPEG_START

pytestmark = [allure.feature("letters")]

RACE_STORY = "MEMORY D-228"
LIMIT_STORY = "PRD B-07"
GOOD_FORM = build_form(build_form_part(JPEG_START))


@pytest.fixture
async def one_place_race(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
    access_level_application: FastAPI,
) -> CaseRace:
    """Give the race of a user with one free letter this month.

    Returns:
        The race.
    """
    user = await save_case_test_user(
        test_database_engine, signing_key, server_error_client, transaction_limit=1
    )
    return await start_case_race(user, access_level_application)


@pytest.fixture
async def case_race(
    case_test_user: CaseTestUser, access_level_application: FastAPI
) -> CaseRace:
    """Give the race of a user with enough free letters.

    Returns:
        The race.
    """
    return await start_case_race(case_test_user, access_level_application)


@asynccontextmanager
async def _open_upload(race: CaseRace, upload_key: UUID) -> AsyncIterator[AsyncSession]:
    # The same steps as `upload_letter` does before its commit.
    async with create_session_factory(race.user.engine)() as session:
        user_id = race.user.user_id
        await users_service.keep_account_open(session, user_id)
        letter_id = await letters_repository.add_uploaded_letter(
            session, user_id, upload_key
        )
        assert letter_id is not None
        await transactions_service.check_total_monthly_limit(session, user_id, NOW)
        await transactions_service.start_uploaded_letter_transaction(
            session, user_id=user_id, letter_id=letter_id, now=NOW
        )
        yield session


def _read_code(response: httpx.Response) -> tuple[int, object]:
    return response.status_code, response.json().get("code")


async def _read_used_count(user: CaseTestUser) -> int:
    return (await read_upload_state(user.engine, user.user_id)).used_count


# --- One free letter ----------------------------------------------------------


async def test_two_composed_letters_with_one_free_place(
    one_place_race: CaseRace,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = one_place_race.user
    case_id = await user.save_case(build_number("AZ 1"))

    async with one_place_race.open_composition(case_id, uuid4()) as session:
        response = await one_place_race.finish_after(
            session, user.compose_letter(case_id)
        )

    assert _read_code(response) == (403, "transaction_limit_reached")
    assert await _read_used_count(user) == 1


async def test_two_composed_letters_with_one_free_place_per_authority(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
    access_level_application: FastAPI,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = await save_case_test_user(
        test_database_engine,
        signing_key,
        server_error_client,
        transaction_limit=1,
        limit_scope=LimitScope.PER_AUTHORITY,
    )
    race = await start_case_race(user, access_level_application)
    case_id = await user.save_case(build_number("AZ 1"))

    async with race.open_composition(case_id, uuid4()) as session:
        response = await race.finish_after(session, user.compose_letter(case_id))

    assert _read_code(response) == (403, "transaction_limit_reached")
    assert await _read_used_count(user) == 1


async def test_upload_waits_for_a_composed_letter_and_is_refused(
    one_place_race: CaseRace,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = one_place_race.user
    case_id = await user.save_case(build_number("AZ 1"))

    async with one_place_race.open_composition(case_id, uuid4()) as session:
        response = await one_place_race.finish_after(
            session,
            upload_to_application(
                one_place_race.application, user.login_header, uuid4(), GOOD_FORM
            ),
        )

    assert _read_code(response) == (403, "transaction_limit_reached")
    assert await _read_used_count(user) == 1


async def test_composed_letter_waits_for_an_upload_and_is_refused(
    one_place_race: CaseRace,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = one_place_race.user
    case_id = await user.save_case(build_number("AZ 1"))

    async with _open_upload(one_place_race, uuid4()) as session:
        response = await one_place_race.finish_after(
            session, user.compose_letter(case_id)
        )

    assert _read_code(response) == (403, "transaction_limit_reached")
    assert await _read_used_count(user) == 1


# --- One key ------------------------------------------------------------------


async def test_same_key_twice_at_once_gives_one_letter(
    one_place_race: CaseRace,
) -> None:
    allure.dynamic.story("API_DESIGN §4.5")
    user = one_place_race.user
    case_id = await user.save_case(build_number("AZ 1"))
    request_key = uuid4()

    async with one_place_race.open_composition(case_id, request_key) as session:
        response = await one_place_race.finish_after(
            session, user.compose_letter(case_id, request_key)
        )

    assert response.status_code == 201
    repeated = await user.compose_letter(case_id, request_key)
    assert repeated.json()["id"] == response.json()["id"]
    assert await _read_used_count(user) == 1


async def test_composed_letter_waits_for_an_upload_with_the_same_key(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story("API_DESIGN §4.5")
    user = case_race.user
    case_id = await user.save_case(build_number("AZ 1"))
    request_key = uuid4()

    async with _open_upload(case_race, request_key) as session:
        response = await case_race.finish_after(
            session, user.compose_letter(case_id, request_key)
        )

    assert _read_code(response) == (409, "invalid_state")
    assert await _read_used_count(user) == 1


async def test_upload_waits_for_a_composed_letter_with_the_same_key(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story("API_DESIGN §4.5")
    user = case_race.user
    case_id = await user.save_case(build_number("AZ 1"))
    request_key = uuid4()

    async with case_race.open_composition(case_id, request_key) as session:
        response = await case_race.finish_after(
            session,
            upload_to_application(
                case_race.application, user.login_header, request_key, GOOD_FORM
            ),
        )

    assert _read_code(response) == (409, "invalid_state")
    assert await _read_used_count(user) == 1


# --- The case or the account goes ---------------------------------------------


async def test_case_that_is_deleted_just_before_gives_404(case_race: CaseRace) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    letter_id = await user.save_confirmed_letter(build_header(build_number("AZ 1")))
    case_id = (await user.read_case_values())["AZ 1"]["id"]

    async with case_race.open_deletion(letter_id) as session:
        response = await case_race.finish_after(session, user.compose_letter(case_id))

    assert _read_code(response) == (404, "not_found")
    assert await count_saved_rows(user.engine, [Letter, LetterCase]) == 0
    assert await _read_used_count(user) == 0


async def test_case_that_is_deleted_just_after_leaves_the_letter(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    letter_id = await user.save_confirmed_letter(build_header(build_number("AZ 1")))
    case_id = (await user.read_case_values())["AZ 1"]["id"]
    request_key = uuid4()

    async with case_race.open_composition(case_id, request_key) as session:
        response = await case_race.finish_after(session, user.delete_letter(letter_id))

    assert response.status_code == 204
    assert await count_saved_rows(user.engine, [UserAuthorityCase, LetterCase]) == 0
    composed = await user.compose_letter(case_id, request_key)
    assert composed.json().get("is_header_confirmed") is True


async def test_account_deletion_removes_a_letter_that_came_just_before(
    case_race: CaseRace, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    allure.dynamic.story("PRD H-05")
    user = case_race.user
    case_id = await user.save_case(build_number("AZ 1"))

    async with case_race.open_composition(case_id, uuid4()) as session:
        response = await case_race.finish_after(
            session, delete_account(user, signing_key)
        )

    assert response.status_code == 204
    models = [Letter, LetterHeaderVersion, LetterCase, UserAuthorityCase]
    assert await count_saved_rows(user.engine, models) == 0


async def test_account_that_is_deleted_just_before_gets_no_letter(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story("PRD H-05")
    user = case_race.user
    case_id = await user.save_case(build_number("AZ 1"))

    # The same steps as the deletion of the account does before its commit.
    async with create_session_factory(user.engine)() as session:
        await users_repository.lock_account(session, user.user_id, is_shared=False)
        await users_repository.set_account_deleted(
            session, user.user_id, NOW, identity_data_retained_until=NOW.date()
        )
        await letters_service.delete_all_letters_of_user(session, user.user_id)
        response = await case_race.finish_after(session, user.compose_letter(case_id))

    assert _read_code(response) == (403, "account_deleted")
    models = [Letter, LetterHeaderVersion, LetterCase, UserAuthorityCase]
    assert await count_saved_rows(user.engine, models) == 0


async def test_many_changes_with_composed_letters_never_end_in_a_deadlock(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    header = build_header(build_number("AZ 1"))
    kept_id = await user.save_confirmed_letter(header)
    deleted_id = await user.save_confirmed_letter(header)
    waiting_id = await user.save_letter_with_header(header)
    case_id = (await user.read_case_values())["AZ 1"]["id"]
    shared_key = uuid4()

    responses = await asyncio.gather(
        user.compose_letter(case_id),
        user.confirm_header(waiting_id),
        user.compose_letter(case_id, shared_key),
        upload_to_application(
            case_race.application, user.login_header, shared_key, GOOD_FORM
        ),
        user.delete_letter(deleted_id),
        user.compose_letter(case_id),
        user.correct_header(kept_id, header),
    )

    # A deadlock would be a 500. Only one request can win the shared key.
    status_codes = [response.status_code for response in responses]
    assert (status_codes[2], status_codes[3]) in {(201, 409), (409, 202)}
    assert status_codes[:2] + status_codes[4:] == [201, 200, 204, 201, 201]
    assert await _read_used_count(user) == 3
