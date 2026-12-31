"""API tests: two changes of the cases of one user at once (MEMORY D-228).

Each race uses two real connections. One transaction stays open until the other
one waits for it, so the order is the same in every run.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import create_session_factory
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.letters import header_service
from app.features.letters import service as letters_service
from app.features.letters.header_schemas import LetterHeaderRequest
from app.features.letters.models import Letter, LetterHeaderVersion
from tests.support.authenticated_requests import (
    NOW,
    build_bearer_header,
    sign_token_with_authentications,
)
from tests.support.blocked_work import wait_until_blocked
from tests.support.case_requests import (
    CaseTestUser,
    build_header,
    build_number,
    count_saved_rows,
)

pytestmark = [allure.feature("cases")]

RACE_STORY = "MEMORY D-228"
CASE_MODELS = (UserAuthorityCase, LetterCase, CaseReferenceNumber, CaseContactVersion)
WITH_NUMBER = build_header(build_number("AZ 1"))
WITHOUT_NUMBER = build_header()


@dataclass(frozen=True)
class CaseRace:
    """The user of a race, and the same changes without their commit."""

    user: CaseTestUser
    application: FastAPI

    @asynccontextmanager
    async def _open_transaction(self) -> AsyncIterator[AsyncSession]:
        async with create_session_factory(self.user.engine)() as session:
            yield session

    @asynccontextmanager
    async def open_confirmation(self, letter_id: UUID) -> AsyncIterator[AsyncSession]:
        """Confirm a header and keep the transaction open."""
        async with self._open_transaction() as session:
            state = self.application.state
            await header_service.confirm_header(
                session,
                user_id=self.user.user_id,
                letter_id=letter_id,
                encryption_keys=state.encryption_keys,
                case_reference_hash_key=state.case_reference_hash_key,
                clock=state.clock,
            )
            yield session

    @asynccontextmanager
    async def open_correction(
        self, letter_id: UUID, header: dict[str, Any]
    ) -> AsyncIterator[AsyncSession]:
        """Correct a header and keep the transaction open."""
        async with self._open_transaction() as session:
            state = self.application.state
            await header_service.create_header_version(
                session,
                user_id=self.user.user_id,
                letter_id=letter_id,
                header_request=LetterHeaderRequest.model_validate(header),
                encryption_keys=state.encryption_keys,
                case_reference_hash_key=state.case_reference_hash_key,
                clock=state.clock,
            )
            yield session

    @asynccontextmanager
    async def open_deletion(self, letter_id: UUID) -> AsyncIterator[AsyncSession]:
        """Delete a letter and keep the transaction open."""
        async with self._open_transaction() as session:
            state = self.application.state
            await letters_service.delete_letter(
                session,
                user_id=self.user.user_id,
                letter_id=letter_id,
                storage_adapter=state.storage_adapter,
                task_sender=state.background_task_sender,
                clock=state.clock,
            )
            yield session

    async def finish_after(
        self, session: AsyncSession, request: Awaitable[httpx.Response]
    ) -> httpx.Response:
        """Send a request, wait until it is blocked, then commit the first change.

        Args:
            session: The open transaction of the first change.
            request: The second change.

        Returns:
            The answer of the second change.
        """
        work = asyncio.ensure_future(request)
        await wait_until_blocked(self.user.engine, work)
        await session.commit()
        return await work


@pytest.fixture
async def case_race(
    case_test_user: CaseTestUser, access_level_application: FastAPI
) -> CaseRace:
    """Give the user of a race.

    Args:
        case_test_user: The user with an authority.
        access_level_application: The app with the keys and the clock.

    Returns:
        The race.
    """
    # The first request of a day changes the row of the user. In a race it would
    # wait for that row, and a missing lock of a letter or a case would not show.
    response = await case_test_user.list_cases()
    assert response.status_code == 200
    return CaseRace(user=case_test_user, application=access_level_application)


async def _read_the_one_case(user: CaseTestUser) -> dict[str, Any]:
    cases = await user.read_case_values()
    # A race that goes wrong removes the case without any error.
    assert list(cases) == ["AZ 1"]
    return cases["AZ 1"]


async def test_second_confirmation_waits_and_is_refused(case_race: CaseRace) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    letter_id = await user.save_letter_with_header(WITH_NUMBER)

    async with case_race.open_confirmation(letter_id) as session:
        response = await case_race.finish_after(session, user.confirm_header(letter_id))

    assert (response.status_code, response.json().get("code")) == (
        409,
        "header_already_confirmed",
    )
    assert len((await _read_the_one_case(user))["reference_numbers"]) == 1


async def test_second_correction_waits_and_gets_the_next_number(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    letter_id = await user.save_letter_with_header(WITHOUT_NUMBER)

    async with case_race.open_correction(letter_id, WITHOUT_NUMBER) as session:
        response = await case_race.finish_after(
            session, user.correct_header(letter_id, WITH_NUMBER)
        )

    assert (response.status_code, response.json().get("version_number")) == (201, 3)
    assert len((await _read_the_one_case(user))["reference_numbers"]) == 1


async def test_two_letters_with_one_new_number_make_one_case(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    first_id = await user.save_letter_with_header(WITH_NUMBER)
    second_id = await user.save_letter_with_header(WITH_NUMBER)

    async with case_race.open_confirmation(first_id) as session:
        response = await case_race.finish_after(session, user.confirm_header(second_id))

    assert response.status_code == 200
    [case] = (await user.read_case_values()).values()
    assert {row["source_letter_id"] for row in case["reference_numbers"]} == {
        str(first_id),
        str(second_id),
    }


async def test_case_survives_when_its_letter_goes_and_another_one_comes(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    leaving_id = await user.save_confirmed_letter(WITH_NUMBER)
    coming_id = await user.save_letter_with_header(WITH_NUMBER)

    # The first change has already deleted the case, but not saved it yet.
    async with case_race.open_correction(leaving_id, WITHOUT_NUMBER) as session:
        response = await case_race.finish_after(session, user.confirm_header(coming_id))

    assert response.status_code == 200
    case = await _read_the_one_case(user)
    assert [row["source_letter_id"] for row in case["reference_numbers"]] == [
        str(coming_id)
    ]
    assert len(case["contacts"]) == 1


async def test_case_survives_when_another_letter_comes_just_before(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    leaving_id = await user.save_confirmed_letter(WITH_NUMBER)
    coming_id = await user.save_letter_with_header(WITH_NUMBER)
    case_id = (await user.read_case_values())["AZ 1"]["id"]

    async with case_race.open_confirmation(coming_id) as session:
        response = await case_race.finish_after(
            session, user.correct_header(leaving_id, WITHOUT_NUMBER)
        )

    assert response.status_code == 201
    case = await _read_the_one_case(user)
    assert case["id"] == case_id
    assert [row["source_letter_id"] for row in case["reference_numbers"]] == [
        str(coming_id)
    ]


async def test_deletion_keeps_a_case_that_gets_a_letter_just_before(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    deleted_id = await user.save_confirmed_letter(WITH_NUMBER)
    coming_id = await user.save_letter_with_header(WITH_NUMBER)

    async with case_race.open_confirmation(coming_id) as session:
        response = await case_race.finish_after(session, user.delete_letter(deleted_id))

    assert response.status_code == 204
    case = await _read_the_one_case(user)
    assert [row["source_letter_id"] for row in case["reference_numbers"]] == [
        str(coming_id)
    ]


async def test_letter_gets_a_new_case_when_the_deletion_is_first(
    case_race: CaseRace,
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    deleted_id = await user.save_confirmed_letter(WITH_NUMBER)
    coming_id = await user.save_letter_with_header(WITH_NUMBER)

    async with case_race.open_deletion(deleted_id) as session:
        response = await case_race.finish_after(session, user.confirm_header(coming_id))

    assert response.status_code == 200
    case = await _read_the_one_case(user)
    assert [row["source_letter_id"] for row in case["reference_numbers"]] == [
        str(coming_id)
    ]


async def _delete_account(
    user: CaseTestUser, signing_key: ec.EllipticCurvePrivateKey
) -> httpx.Response:
    # The deletion needs a login of the last minutes.
    access_token = sign_token_with_authentications(
        user.user_id, signing_key, [("password", NOW - timedelta(minutes=1))]
    )
    return await user.client.request(
        "DELETE",
        "/api/v1/me",
        json={"confirmation": "delete_my_account"},
        headers=build_bearer_header(access_token),
    )


async def test_account_deletion_removes_a_case_that_was_built_just_before(
    case_race: CaseRace, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    allure.dynamic.story("PRD H-05")
    user = case_race.user
    letter_id = await user.save_letter_with_header(WITH_NUMBER)

    async with case_race.open_confirmation(letter_id) as session:
        response = await case_race.finish_after(
            session, _delete_account(user, signing_key)
        )

    assert response.status_code == 204
    assert await count_saved_rows(user.engine, CASE_MODELS) == 0
    assert await count_saved_rows(user.engine, [Letter, LetterHeaderVersion]) == 0


async def test_many_changes_at_once_never_end_in_a_deadlock(
    case_race: CaseRace, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    allure.dynamic.story(RACE_STORY)
    user = case_race.user
    numbers = [build_number(f"AZ {position}") for position in range(4)]
    confirmed_ids = [
        await user.save_confirmed_letter(build_header(*numbers)) for _ in range(4)
    ]
    waiting_ids = [
        await user.save_letter_with_header(build_header(*reversed(numbers)))
        for _ in range(3)
    ]
    changes: list[Callable[[], Awaitable[httpx.Response]]] = [
        lambda: user.correct_header(confirmed_ids[0], build_header(numbers[2])),
        lambda: user.correct_header(confirmed_ids[1], build_header(*numbers[::-1])),
        lambda: user.delete_letter(confirmed_ids[2]),
        lambda: user.delete_letter(confirmed_ids[3]),
        *(
            lambda letter_id=letter_id: user.confirm_header(letter_id)
            for letter_id in waiting_ids
        ),
    ]

    responses = await asyncio.gather(*(change() for change in changes))

    # A deadlock would be a 500.
    assert [response.status_code for response in responses] == [
        201,
        201,
        204,
        204,
        200,
        200,
        200,
    ]
    cases = await user.read_case_values()
    assert cases.keys() == {number["value"] for number in numbers}

    # The same again, now with the deletion of the account beside them.
    account_deletion, *other_responses = await asyncio.gather(
        _delete_account(user, signing_key),
        user.correct_header(confirmed_ids[0], build_header(*numbers)),
        user.delete_letter(confirmed_ids[1]),
        user.delete_letter(waiting_ids[0]),
        user.correct_header(waiting_ids[1], build_header()),
    )

    assert account_deletion.status_code == 204
    assert {response.status_code for response in other_responses} <= {
        201,
        204,
        403,
        404,
    }
    assert await count_saved_rows(user.engine, CASE_MODELS) == 0
