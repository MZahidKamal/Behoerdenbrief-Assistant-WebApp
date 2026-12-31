"""API tests: a letter that the user writes from a case (PRD C-04, API_DESIGN §4.5).

All texts are invented (SECURITY §16a).
"""

import logging
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.authorities.models import Authority
from app.features.billing.constants import LimitScope
from app.features.cases.models import LetterCase
from app.features.letters import repository
from app.features.letters.models import Letter, LetterHeaderVersion
from app.features.transactions.models import Transaction
from tests.factories.authorities import build_authority
from tests.support.authenticated_requests import NOW
from tests.support.case_requests import (
    NO_SENDER,
    CaseTestUser,
    build_header,
    build_number,
    count_saved_rows,
    read_stored_headers,
    save_case_test_user,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.form_requests import build_form, build_form_part
from tests.support.letter_requests import (
    LETTERS_ROUTE_PATH,
    read_upload_state,
    upload_to_application,
)
from tests.support.problem_details import read_field_errors
from tests.support.uploaded_file_samples import JPEG_START

pytestmark = [allure.feature("letters")]

COMPOSED_STORY = "PRD C-04"
LIMIT_STORY = "PRD B-07"
KEY_STORY = "API_DESIGN §4.5"
OWNERSHIP_STORY = "API_DESIGN §2.3"

COMPOSED_ROUTE_PATH = f"{LETTERS_ROUTE_PATH}/composed"
SAVED_MODELS = (Letter, LetterHeaderVersion, LetterCase, Transaction)
GOOD_FORM = build_form(build_form_part(JPEG_START))


def _read_code(response: httpx.Response) -> tuple[int, object]:
    return response.status_code, response.json().get("code")


async def _read_letter(engine: AsyncEngine, letter_id: object) -> Letter:
    async with create_session_factory(engine)() as session:
        return (
            await session.scalars(select(Letter).where(Letter.id == letter_id))
        ).one()


async def _read_used_count(user: CaseTestUser) -> int:
    return (await read_upload_state(user.engine, user.user_id)).used_count


# --- What the new letter has --------------------------------------------------


async def test_composed_letter_is_ready_with_a_confirmed_header(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(COMPOSED_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))

    response = await user.compose_letter(case_id)

    assert response.status_code == 201, response.text
    letter = response.json()
    assert letter.get("transaction_number")
    assert letter.get("authority", {}).get("id") == str(user.authority_id)
    expected_values: dict[str, object] = {
        "letter_kind": "composed",
        "processing_status": "ready",
        "processing_step": None,
        "error_code": None,
        "letter_date": None,
        "is_header_confirmed": True,
        "pages": [],
        "explanation_chat": None,
        "deadline": {
            "extracted_deadline": None,
            "user_deadline": None,
            "effective_deadline": None,
        },
    }
    assert {name: letter.get(name) for name in expected_values} == expected_values
    # The same letter as the page of the letter shows.
    assert (await user.get_letter(letter["id"])).json() == letter


async def test_header_has_the_current_contact_and_numbers_of_the_case(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(COMPOSED_STORY)
    user = case_test_user
    # The newer letter has another contact and another customer number.
    old_header = build_header(
        build_number("AZ 1"),
        build_number("KD 1", "kundennummer", "Kundennummer"),
        letter_date="2026-10-01",
        officer_name="Frau Alt",
    )
    await user.save_confirmed_letter(old_header)
    sender = {
        "department": "Team 4",
        "officer_name": "Herr Neu",
        "phone": "030 5550100",
        "email": "team4@amt.example",
        "address": "Amtsweg 2\n10115 Berlin",
    }
    case_id = await user.save_case(
        build_number("AZ 1"),
        build_number("KD 2", "kundennummer", "Kundennr."),
        letter_date="2026-11-01",
        sender=sender,
    )

    response = await user.compose_letter(case_id)

    letter_id = response.json()["id"]
    assert await read_stored_headers(user.engine, letter_id) == [
        (
            1,
            {
                "sender": sender,
                "receiver": {"name": None, "address": None},
                "letter_date": None,
                "deadlines": [],
                "reference_numbers": [
                    build_number("AZ 1"),
                    build_number("KD 2", "kundennummer", "Kundennr."),
                ],
            },
        )
    ]
    [version] = (await user.get_header(letter_id)).json()["items"]
    assert version.get("version_source") == "case"
    assert version.get("confirmed_at") is not None


async def test_case_without_a_contact_gives_an_empty_sender(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(COMPOSED_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"), officer_name=None)

    response = await user.compose_letter(case_id)

    [(_, header)] = await read_stored_headers(user.engine, response.json()["id"])
    assert header["sender"] == NO_SENDER


async def test_header_takes_ten_numbers_and_can_be_saved_again(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(COMPOSED_STORY)
    user = case_test_user
    # Each kind comes from its own newest letter, so 19 numbers are current.
    await user.save_confirmed_letter(
        build_header(
            build_number("AZ 1"),
            *(build_number(f"KD {n}", "kundennummer", "Kunde") for n in range(9)),
            letter_date="2026-10-01",
        )
    )
    case_id = await user.save_case(
        build_number("AZ 1"),
        *(build_number(f"BG {n}", "bg_nummer", "BG") for n in range(9)),
        letter_date="2026-11-01",
    )
    case = (await user.get_case(case_id)).json()
    current_numbers = [
        build_number(number["value"], number["kind"], number["label"])
        for number in case["reference_numbers"]
        if number["is_current"]
    ]
    assert len(current_numbers) == 19

    letter_id = (await user.compose_letter(case_id)).json()["id"]

    [(_, header)] = await read_stored_headers(user.engine, letter_id)
    assert header["reference_numbers"] == current_numbers[:10]
    assert header["reference_numbers"][0] == build_number("AZ 1")
    # The user saves the same header again, without the deadlines.
    header.pop("deadlines")
    assert (await user.correct_header(letter_id, header)).status_code == 201


async def test_composed_letter_never_changes_or_keeps_a_case(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("PRD H-04")
    user = case_test_user
    uploaded_id = await user.save_confirmed_letter(build_header(build_number("AZ 1")))
    cases_before = await user.read_case_values()
    letter_id = (await user.compose_letter(cases_before["AZ 1"]["id"])).json()["id"]
    changed_header = build_header(build_number("AZ 9"), officer_name="Herr Neu")
    assert (await user.correct_header(letter_id, changed_header)).status_code == 201
    assert await user.read_case_values() == cases_before
    headers_before = await read_stored_headers(user.engine, letter_id)

    # The only uploaded letter goes, so the case goes too.
    assert (await user.delete_letter(uploaded_id)).status_code == 204

    assert await user.read_case_values() == {}
    assert await count_saved_rows(user.engine, [LetterCase]) == 0
    assert (await user.get_letter(letter_id)).status_code == 200
    assert await read_stored_headers(user.engine, letter_id) == headers_before


async def test_composed_letter_is_linked_to_its_case(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(COMPOSED_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))

    letter_id = (await user.compose_letter(case_id)).json()["id"]

    async with create_session_factory(user.engine)() as session:
        links = await session.scalars(
            select(LetterCase).where(LetterCase.letter_id == letter_id)
        )
        assert [(str(link.case_id), link.user_id) for link in links] == [
            (case_id, user.user_id)
        ]


# --- The monthly limit --------------------------------------------------------


async def test_total_limit_refuses_and_saves_nothing(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = await save_case_test_user(
        test_database_engine, signing_key, server_error_client, transaction_limit=2
    )
    case_id = await user.save_case(build_number("AZ 1"))
    for _ in range(2):
        assert (await user.compose_letter(case_id)).status_code == 201
    row_count = await count_saved_rows(user.engine, SAVED_MODELS)

    response = await user.compose_letter(case_id)

    assert _read_code(response) == (403, "transaction_limit_reached")
    assert await count_saved_rows(user.engine, SAVED_MODELS) == row_count
    assert await _read_used_count(user) == 2


async def test_authority_limit_counts_only_the_authority_of_the_case(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = await save_case_test_user(
        test_database_engine,
        signing_key,
        server_error_client,
        transaction_limit=1,
        limit_scope=LimitScope.PER_AUTHORITY,
    )
    other_authority = build_authority()
    other_authority.id = uuid4()
    other_authority_id = other_authority.id
    await save_and_commit_rows(user.engine, other_authority)
    case_id = await user.save_case(build_number("AZ 1"))
    await user.save_confirmed_letter(
        build_header(build_number("AZ 2")), authority_id=other_authority_id
    )
    other_case_id = (await user.read_case_values())["AZ 2"]["id"]
    assert (await user.compose_letter(case_id)).status_code == 201
    row_count = await count_saved_rows(user.engine, SAVED_MODELS)

    refused = await user.compose_letter(case_id)
    row_count_after_refusal = await count_saved_rows(user.engine, SAVED_MODELS)
    allowed = await user.compose_letter(other_case_id)

    assert _read_code(refused) == (403, "transaction_limit_reached")
    assert row_count_after_refusal == row_count
    assert allowed.status_code == 201


async def test_composed_letter_and_upload_share_one_limit(
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = await save_case_test_user(
        test_database_engine, signing_key, server_error_client, transaction_limit=1
    )
    case_id = await user.save_case(build_number("AZ 1"))
    letter_id = (await user.compose_letter(case_id)).json()["id"]
    # A deleted letter still counts for its month.
    assert (await user.delete_letter(letter_id)).status_code == 204

    upload = await upload_to_application(
        access_level_application, user.login_header, uuid4(), GOOD_FORM
    )
    second = await user.compose_letter(case_id)

    assert _read_code(upload) == (403, "transaction_limit_reached")
    assert _read_code(second) == (403, "transaction_limit_reached")
    assert await _read_used_count(user) == 1


async def test_composed_letter_is_refused_after_the_last_upload(
    access_level_application: FastAPI,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    user = await save_case_test_user(
        test_database_engine, signing_key, server_error_client, transaction_limit=1
    )
    case_id = await user.save_case(build_number("AZ 1"))
    upload = await upload_to_application(
        access_level_application, user.login_header, uuid4(), GOOD_FORM
    )
    assert upload.status_code == 202

    response = await user.compose_letter(case_id)

    assert _read_code(response) == (403, "transaction_limit_reached")


# --- The key ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key_header", "code"),
    [
        pytest.param({}, "required", id="missing"),
        pytest.param({"Idempotency-Key": ""}, "invalid_format", id="empty"),
        pytest.param({"Idempotency-Key": "wrong"}, "invalid_format", id="no-uuid"),
    ],
)
async def test_composed_letter_needs_a_good_key(
    key_header: dict[str, str], code: str, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(KEY_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))

    response = await user.client.post(
        COMPOSED_ROUTE_PATH,
        json={"case_id": case_id},
        headers=user.login_header | key_header,
    )

    assert _read_code(response) == (422, "validation_failed")
    assert read_field_errors(response) == [("/header/Idempotency-Key", code)]
    assert await _read_used_count(user) == 0


async def test_same_key_gives_the_first_letter_and_counts_once(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(KEY_STORY)
    user = await save_case_test_user(
        test_database_engine, signing_key, server_error_client, transaction_limit=1
    )
    uploaded_id = await user.save_confirmed_letter(build_header(build_number("AZ 1")))
    case_id = (await user.read_case_values())["AZ 1"]["id"]
    request_key = uuid4()
    first = await user.compose_letter(case_id, request_key)

    # The limit is used up now. Then the case is gone too.
    second = await user.compose_letter(case_id, request_key)
    assert (await user.delete_letter(uploaded_id)).status_code == 204
    third = await user.compose_letter(case_id, request_key)

    assert [answer.status_code for answer in (first, second, third)] == [201, 201, 201]
    assert first.json() == second.json() == third.json()
    assert await _read_used_count(user) == 1


async def test_same_key_of_two_users_gives_two_letters(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)
    request_key = uuid4()
    letter_ids = set()
    for _ in range(2):
        user = await save_case_test_user(
            test_database_engine, signing_key, server_error_client
        )
        case_id = await user.save_case(build_number("AZ 1"))
        response = await user.compose_letter(case_id, request_key)
        assert response.status_code == 201
        letter_ids.add(response.json()["id"])

    assert len(letter_ids) == 2


async def test_key_of_an_upload_is_refused_for_a_composed_letter(
    access_level_application: FastAPI, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(KEY_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))
    upload_key = uuid4()
    upload = await upload_to_application(
        access_level_application, user.login_header, upload_key, GOOD_FORM
    )
    assert upload.status_code == 202

    response = await user.compose_letter(case_id, upload_key)

    assert _read_code(response) == (409, "invalid_state")
    assert str(upload_key) not in response.text
    assert await _read_used_count(user) == 1


@pytest.mark.parametrize("age", [timedelta(0), timedelta(days=1)], ids=["new", "old"])
async def test_upload_never_takes_the_key_of_a_composed_letter(
    age: timedelta, access_level_application: FastAPI, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(KEY_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))
    request_key = uuid4()
    letter_id = (await user.compose_letter(case_id, request_key)).json()["id"]
    # A dead upload loses its key after some minutes. This letter must not.
    async with create_session_factory(user.engine).begin() as session:
        await session.execute(
            update(Letter)
            .where(Letter.id == letter_id)
            .values(created_at=Letter.created_at - age)
        )

    upload = await upload_to_application(
        access_level_application, user.login_header, request_key, GOOD_FORM
    )

    assert _read_code(upload) == (409, "invalid_state")
    assert (await _read_letter(user.engine, letter_id)).upload_key == request_key
    assert await _read_used_count(user) == 1


async def test_clean_up_of_dead_uploads_leaves_composed_letters_alone(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(KEY_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))
    request_key = uuid4()
    letter_id = (await user.compose_letter(case_id, request_key)).json()["id"]

    # The step itself, because an upload refuses this key before it.
    async with create_session_factory(user.engine).begin() as session:
        await session.execute(
            update(Letter)
            .where(Letter.id == letter_id)
            .values(created_at=Letter.created_at - timedelta(days=1))
        )
        await repository.release_key_of_dead_upload(session, user.user_id, request_key)

    assert (await _read_letter(user.engine, letter_id)).upload_key == request_key


async def test_search_for_an_upload_does_not_find_a_composed_letter(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(KEY_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))
    request_key = uuid4()
    letter_id = (await user.compose_letter(case_id, request_key)).json()["id"]

    found = await user.client.get(
        LETTERS_ROUTE_PATH,
        params={"upload_key": str(request_key)},
        headers=user.login_header,
    )
    everything = await user.client.get(LETTERS_ROUTE_PATH, headers=user.login_header)

    assert found.json()["items"] == []
    assert letter_id in {letter["id"] for letter in everything.json()["items"]}


# --- Who may do it ------------------------------------------------------------


async def test_foreign_unknown_and_deleted_case_give_the_same_404(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story(OWNERSHIP_STORY)
    owner, user = [
        await save_case_test_user(
            test_database_engine, signing_key, server_error_client
        )
        for _ in range(2)
    ]
    foreign_case_id = await owner.save_case(build_number("AZ 1"))
    letter_id = await user.save_confirmed_letter(build_header(build_number("AZ 2")))
    deleted_case_id = (await user.read_case_values())["AZ 2"]["id"]
    assert (await user.delete_letter(letter_id)).status_code == 204
    row_count = await count_saved_rows(user.engine, SAVED_MODELS)

    responses = [
        await user.compose_letter(case_id)
        for case_id in (foreign_case_id, uuid4(), deleted_case_id)
    ]

    assert [_read_code(response) for response in responses] == [(404, "not_found")] * 3
    # Only the id of the request differs.
    bodies: list[dict[str, Any]] = [response.json() for response in responses]
    for body in bodies:
        body.pop("request_id", None)
    assert bodies[0] == bodies[1] == bodies[2]
    assert await count_saved_rows(user.engine, SAVED_MODELS) == row_count


async def test_case_at_an_inactive_authority_is_refused(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(COMPOSED_STORY)
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))
    async with create_session_factory(user.engine).begin() as session:
        await session.execute(
            update(Authority)
            .where(Authority.id == user.authority_id)
            .values(is_active=False)
        )
    row_count = await count_saved_rows(user.engine, SAVED_MODELS)

    response = await user.compose_letter(case_id)

    assert _read_code(response) == (409, "invalid_state")
    assert await count_saved_rows(user.engine, SAVED_MODELS) == row_count


async def test_read_only_account_is_refused(
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
    server_error_client: httpx.AsyncClient,
) -> None:
    allure.dynamic.story("PRD B-05")
    user = await save_case_test_user(
        test_database_engine, signing_key, server_error_client, is_read_only=True
    )
    case_id = await user.save_case(build_number("AZ 1"))

    response = await user.compose_letter(case_id)

    assert _read_code(response) == (403, "account_read_only")


async def test_stranger_gets_401(server_error_client: httpx.AsyncClient) -> None:
    allure.dynamic.story("API_DESIGN §2.2")

    response = await server_error_client.post(
        COMPOSED_ROUTE_PATH, json={"case_id": str(uuid4())}
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("body", "pointer"),
    [
        pytest.param({}, "/case_id", id="missing"),
        pytest.param({"case_id": "x"}, "/case_id", id="no-uuid"),
        pytest.param({"case_id": str(UUID(int=1)), "a": 1}, "/a", id="extra"),
    ],
)
async def test_wrong_body_gets_422(
    body: dict[str, object], pointer: str, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(KEY_STORY)

    response = await case_test_user.client.post(
        COMPOSED_ROUTE_PATH,
        json=body,
        headers=case_test_user.login_header | {"Idempotency-Key": str(uuid4())},
    )

    assert _read_code(response) == (422, "validation_failed")
    assert [field for field, _ in read_field_errors(response)] == [pointer]


async def test_no_value_of_the_case_is_logged(
    case_test_user: CaseTestUser, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("SECURITY §15")
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 77123"), officer_name="Herr Geheim")
    request_key = uuid4()

    with caplog.at_level(logging.DEBUG, logger="app"):
        created = await user.compose_letter(case_id, request_key)
        refused = await user.compose_letter(uuid4())

    assert (created.status_code, refused.status_code) == (201, 404)
    logged_text = "\n".join(
        str(value) for record in caplog.records for value in vars(record).values()
    )
    for hidden_value in ("77123", "Geheim", str(request_key)):
        assert hidden_value not in logged_text


async def test_letter_counts_in_the_month_of_the_app_clock(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("PRD B-08")
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"))

    letter_id = (await user.compose_letter(case_id)).json()["id"]

    async with create_session_factory(user.engine)() as session:
        transaction = (
            await session.scalars(
                select(Transaction).where(Transaction.letter_id == letter_id)
            )
        ).one()
    assert transaction.started_at == NOW
    assert transaction.transaction_kind == "composed_letter"
    assert transaction.transaction_status == "started"
    assert transaction.authority_id == user.authority_id
