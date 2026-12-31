"""API tests: read, confirm and correct the header of a letter (API_DESIGN §4.5)."""

import logging
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.letters.constants import (
    LetterHeaderVersionSource,
    LetterKind,
    LetterProcessingStatus,
)
from app.features.letters.models import LetterHeaderVersion
from tests.factories.letters import build_letter_header_version
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.case_requests import (
    INVENTED_DEADLINES,
    NO_SENDER,
    CaseTestUser,
    build_header,
    build_number,
    count_saved_rows,
    read_letter_date,
    read_stored_headers,
    save_case_test_user,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.letter_requests import save_letter, save_ready_letter
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("letters")]

HEADER_STORY = "PRD E-11"
CORRECTION_STORY = "PRD E-12"
LIMIT_STORY = "API_DESIGN §1.12"
OWNER_STORY = "API_DESIGN §2.3"

CASE_MODELS = (UserAuthorityCase, LetterCase, CaseReferenceNumber, CaseContactVersion)

type HeaderRequest = Callable[[CaseTestUser, UUID], Awaitable[httpx.Response]]


async def _send_valid_correction(user: CaseTestUser, letter_id: UUID) -> httpx.Response:
    return await user.correct_header(letter_id, build_header(build_number("AZ 1")))


ALL_HEADER_REQUESTS = pytest.mark.parametrize(
    "send_request",
    [CaseTestUser.get_header, CaseTestUser.confirm_header, _send_valid_correction],
    ids=["read", "confirm", "correct"],
)


async def test_unconfirmed_header_shows_version_one(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(HEADER_STORY)
    header = build_header(build_number("AZ 1"))
    letter_id = await case_test_user.save_letter_with_header(header)

    response = await case_test_user.get_header(letter_id)

    assert response.status_code == 200
    answer = response.json()
    current = answer["current"]
    assert answer["items"] == [current]
    assert UUID(current.pop("id"))
    assert current == {
        "version_number": 1,
        "version_source": "extracted",
        "confirmed_at": None,
        "header": header | {"deadlines": INVENTED_DEADLINES},
    }


async def test_confirmation_sets_the_time_once(case_test_user: CaseTestUser) -> None:
    allure.dynamic.story(HEADER_STORY)
    letter_id = await case_test_user.save_letter_with_header(
        build_header(build_number("AZ 1"))
    )
    letter_before = await case_test_user.get_letter(letter_id)

    response = await case_test_user.confirm_header(letter_id)
    second_response = await case_test_user.confirm_header(letter_id)

    assert response.status_code == 200
    assert response.json()["version_number"] == 1
    assert response.json()["confirmed_at"] == NOW.isoformat().replace("+00:00", "Z")
    assert_problem(
        second_response, 409, "header_already_confirmed", "Header already confirmed"
    )
    letter_after = await case_test_user.get_letter(letter_id)
    assert letter_before.json()["is_header_confirmed"] is False
    assert letter_after.json()["is_header_confirmed"] is True


async def test_correction_before_the_confirmation_makes_version_two(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(CORRECTION_STORY)
    letter_id = await case_test_user.save_letter_with_header(
        build_header(build_number("AZ 1"))
    )

    response = await case_test_user.correct_header(
        letter_id, build_header(build_number("AZ 2"))
    )
    confirmation = await case_test_user.confirm_header(letter_id)

    assert response.status_code == 201
    new_version = response.json()
    assert (new_version["version_number"], new_version["version_source"]) == (2, "user")
    assert new_version["confirmed_at"] is not None
    assert_problem(
        confirmation, 409, "header_already_confirmed", "Header already confirmed"
    )
    versions = (await case_test_user.get_header(letter_id)).json()
    assert versions["current"] == new_version
    assert [item["version_number"] for item in versions["items"]] == [2, 1]
    # Version 1 stays unconfirmed for ever.
    assert versions["items"][1]["confirmed_at"] is None
    assert (await case_test_user.get_letter(letter_id)).json()["is_header_confirmed"]


async def test_every_correction_copies_the_deadlines(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("PRD E-07")
    letter_id = await case_test_user.save_letter_with_header(build_header())

    for value in ("AZ 2", "AZ 3"):
        response = await case_test_user.correct_header(
            letter_id, build_header(build_number(value))
        )
        assert response.json()["header"]["deadlines"] == INVENTED_DEADLINES

    stored_headers = await read_stored_headers(case_test_user.engine, letter_id)
    assert [number for number, _ in stored_headers] == [1, 2, 3]
    assert all(
        header["deadlines"] == INVENTED_DEADLINES for _, header in stored_headers
    )


def _change_header(path: str, value: object) -> dict[str, Any]:
    # `sender.phone` sets one inner value, `letter_date` one of the header.
    header = build_header(build_number("AZ 1"))
    *parents, field_name = path.split(".")
    part = header
    for parent in parents:
        part = part[parent]
    part[field_name] = value
    return header


@pytest.mark.parametrize(
    ("path", "value", "pointer", "code"),
    [
        ("deadlines", INVENTED_DEADLINES, "/header/deadlines", "invalid_format"),
        ("authority", "TK", "/header/authority", "invalid_format"),
        ("letter_date", "1999-12-31", "/header/letter_date", "out_of_range"),
        ("letter_date", "2101-01-01", "/header/letter_date", "out_of_range"),
        ("letter_date", "12.11.2026", "/header/letter_date", "invalid_format"),
        ("sender.department", "", "/header/sender/department", "too_short"),
        ("sender.department", "D" * 101, "/header/sender/department", "too_long"),
        ("sender.department", "A\nB", "/header/sender/department", "invalid_format"),
        ("sender.officer_name", "O" * 101, "/header/sender/officer_name", "too_long"),
        (
            "sender.officer_name",
            "\u200b",
            "/header/sender/officer_name",
            "invalid_format",
        ),
        ("sender.phone", "1" * 31, "/header/sender/phone", "too_long"),
        ("sender.phone", 49221, "/header/sender/phone", "invalid_format"),
        ("sender.email", "a@", "/header/sender/email", "too_short"),
        ("sender.email", "kein-at-zeichen", "/header/sender/email", "invalid_format"),
        ("sender.address", 7, "/header/sender/address", "invalid_format"),
        ("sender.address", "A" * 201, "/header/sender/address", "too_long"),
        ("sender.address", "1\n2\n3\n4\n5\n6\n7", "/header/sender/address", "too_long"),
        ("sender.address", "A\x00B", "/header/sender/address", "invalid_format"),
        ("sender.address", "Amt\n\u200b", "/header/sender/address", "invalid_format"),
        ("sender.website", "x", "/header/sender/website", "invalid_format"),
        ("receiver.name", "N" * 101, "/header/receiver/name", "too_long"),
        ("receiver.address", " \n ", "/header/receiver/address", "too_short"),
    ],
    ids=[
        "deadlines",
        "unknown_field",
        "date_too_early",
        "date_too_late",
        "date_in_german_form",
        "department_empty",
        "department_too_long",
        "department_two_lines",
        "officer_too_long",
        "officer_invisible",
        "phone_too_long",
        "phone_as_number",
        "email_too_short",
        "email_wrong_form",
        "address_as_number",
        "address_too_long",
        "address_seven_lines",
        "address_with_nul",
        "address_invisible_line",
        "sender_unknown_field",
        "receiver_name_too_long",
        "receiver_address_only_spaces",
    ],
)
async def test_wrong_header_value_is_refused(
    path: str, value: object, pointer: str, code: str, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    letter_id = await case_test_user.save_letter_with_header(build_header())

    response = await case_test_user.correct_header(
        letter_id, _change_header(path, value)
    )

    assert (response.status_code, response.json().get("code")) == (
        422,
        "validation_failed",
    )
    assert read_field_errors(response) == [(pointer, code)]
    assert await count_saved_rows(case_test_user.engine, [LetterHeaderVersion]) == 1
    assert await count_saved_rows(case_test_user.engine, CASE_MODELS) == 0


@pytest.mark.parametrize(
    ("changed_values", "field_name", "code"),
    [
        ({"label": " "}, "label", "too_short"),
        ({"label": "\u00a0\u2003"}, "label", "too_short"),
        ({"label": "L" * 51}, "label", "too_long"),
        ({"label": "\u200d"}, "label", "invalid_format"),
        ({"label": "A\x1fB"}, "label", "invalid_format"),
        ({"value": ""}, "value", "too_short"),
        ({"value": "\u00a0\u202f"}, "value", "too_short"),
        ({"value": "\x1c\x1d\x1e\x1f\x85"}, "value", "too_short"),
        ({"value": "\u200b\ufeff"}, "value", "invalid_format"),
        ({"value": " - / . "}, "value", "invalid_format"),
        ({"value": "1\u20282"}, "value", "invalid_format"),
        ({"value": "9" * 51}, "value", "too_long"),
        ({"kind": "steuernummer"}, "kind", "invalid_format"),
    ],
    ids=[
        "label_space",
        "label_other_spaces",
        "label_too_long",
        "label_invisible",
        "label_control_sign",
        "value_empty",
        "value_other_spaces",
        "value_separator_signs",
        "value_invisible",
        "value_only_punctuation",
        "value_line_separator",
        "value_too_long",
        "kind_unknown",
    ],
)
async def test_wrong_reference_number_is_refused(
    changed_values: dict[str, str],
    field_name: str,
    code: str,
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    letter_id = await case_test_user.save_letter_with_header(build_header())

    response = await case_test_user.correct_header(
        letter_id,
        build_header(build_number("AZ 1"), build_number("AZ 2") | changed_values),
    )

    assert response.status_code == 422
    assert read_field_errors(response) == [
        (f"/header/reference_numbers/1/{field_name}", code)
    ]


async def test_half_of_a_character_is_refused(case_test_user: CaseTestUser) -> None:
    allure.dynamic.story(LIMIT_STORY)
    letter_id = await case_test_user.save_letter_with_header(build_header())

    # JSON can write it, but UTF-8 cannot, so it could never be saved.
    response = await case_test_user.correct_header(
        letter_id, build_header(officer_name="Frau \ud83d")
    )

    assert response.status_code == 422
    assert read_field_errors(response) == [
        ("/header/sender/officer_name", "invalid_format")
    ]


async def test_more_than_ten_numbers_are_refused(case_test_user: CaseTestUser) -> None:
    allure.dynamic.story(LIMIT_STORY)
    letter_id = await case_test_user.save_letter_with_header(build_header())
    numbers = [build_number(f"AZ {position}") for position in range(11)]

    refused = await case_test_user.correct_header(letter_id, build_header(*numbers))
    accepted = await case_test_user.correct_header(
        letter_id, build_header(*numbers[:10])
    )

    assert read_field_errors(refused) == [("/header/reference_numbers", "too_long")]
    assert accepted.status_code == 201


@pytest.mark.parametrize(
    ("part_name", "field_name"),
    [
        (None, "sender"),
        (None, "receiver"),
        (None, "letter_date"),
        (None, "reference_numbers"),
        ("sender", "email"),
        ("receiver", "address"),
    ],
)
async def test_missing_header_field_is_refused(
    part_name: str | None, field_name: str, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(LIMIT_STORY)
    letter_id = await case_test_user.save_letter_with_header(build_header())
    header = build_header()
    part = header if part_name is None else header[part_name]
    del part[field_name]

    response = await case_test_user.correct_header(letter_id, header)

    # A forgotten field must never delete a value without a word.
    pointer = "/header" if part_name is None else f"/header/{part_name}"
    assert response.status_code == 422
    assert read_field_errors(response) == [(f"{pointer}/{field_name}", "required")]


async def test_texts_are_saved_in_a_tidy_form(case_test_user: CaseTestUser) -> None:
    allure.dynamic.story(LIMIT_STORY)
    letter_id = await case_test_user.save_letter_with_header(build_header())
    header = build_header(
        build_number("\u00a012 34\t", label="  Aktenzeichen "),
        sender=NO_SENDER
        | {
            "department": " Team 3 ",
            "email": " amt@musteramt.example ",
            "address": " Amt \r\n\r\n Weg 1\r50667 Köln \n",
        },
    )

    response = await case_test_user.correct_header(letter_id, header)

    assert response.status_code == 201
    saved_header = response.json()["header"]
    assert saved_header["sender"] == NO_SENDER | {
        "department": "Team 3",
        "email": "amt@musteramt.example",
        "address": "Amt\nWeg 1\n50667 Köln",
    }
    assert saved_header["reference_numbers"] == [build_number("12 34")]


@ALL_HEADER_REQUESTS
async def test_header_of_another_user_looks_like_an_unknown_one(
    send_request: HeaderRequest,
    case_test_user: CaseTestUser,
    server_error_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNER_STORY)
    other_user = await save_case_test_user(
        case_test_user.engine, signing_key, server_error_client
    )
    letter_id = await other_user.save_letter_with_header(
        build_header(build_number("AZ 1"))
    )

    foreign_response = await send_request(case_test_user, letter_id)
    unknown_response = await send_request(case_test_user, uuid4())

    for response in (foreign_response, unknown_response):
        assert_problem(response, 404, "not_found", "Letter not found")
    assert await count_saved_rows(case_test_user.engine, [LetterHeaderVersion]) == 1
    assert await count_saved_rows(case_test_user.engine, CASE_MODELS) == 0


@ALL_HEADER_REQUESTS
@pytest.mark.parametrize(
    "processing_status",
    [
        LetterProcessingStatus.QUEUED,
        LetterProcessingStatus.PROCESSING,
        LetterProcessingStatus.FAILED,
    ],
)
async def test_header_of_a_letter_that_is_not_ready_is_refused(
    processing_status: str, send_request: HeaderRequest, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(HEADER_STORY)
    letter_id, _ = await save_letter(
        case_test_user.engine, case_test_user.user_id, processing_status
    )

    response = await send_request(case_test_user, letter_id)

    assert (response.status_code, response.json().get("code")) == (409, "invalid_state")


@ALL_HEADER_REQUESTS
async def test_ready_letter_without_a_header_is_refused(
    send_request: HeaderRequest, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story(HEADER_STORY)
    letter_id = await save_ready_letter(case_test_user.engine, case_test_user.user_id)

    response = await send_request(case_test_user, letter_id)

    assert (response.status_code, response.json().get("code")) == (409, "invalid_state")
    assert await count_saved_rows(case_test_user.engine, [LetterHeaderVersion]) == 0


async def test_read_only_account_can_correct_and_confirm(
    case_test_user: CaseTestUser,
    server_error_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")
    user = await save_case_test_user(
        case_test_user.engine, signing_key, server_error_client, is_read_only=True
    )
    letter_id = await user.save_letter_with_header(build_header(build_number("AZ 1")))

    confirmation = await user.confirm_header(letter_id)
    correction = await _send_valid_correction(user, letter_id)
    reading = await user.get_header(letter_id)

    assert [
        response.status_code for response in (confirmation, correction, reading)
    ] == [200, 201, 200]


@pytest.mark.parametrize("route", ["header", "header/confirmation", "header/versions"])
async def test_header_needs_a_login(route: str, case_test_user: CaseTestUser) -> None:
    allure.dynamic.story(OWNER_STORY)
    method = "GET" if route == "header" else "POST"

    response = await case_test_user.client.request(
        method, f"/api/v1/letters/{uuid4()}/{route}"
    )

    assert response.status_code == 401


async def test_letter_date_follows_the_current_version(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")
    engine = case_test_user.engine
    letter_id = await case_test_user.save_letter_with_header(
        build_header(letter_date="2026-11-12")
    )
    dates = [await read_letter_date(engine, letter_id)]

    await case_test_user.confirm_header(letter_id)
    dates.append(await read_letter_date(engine, letter_id))
    for letter_date in ("2026-10-01", None):
        await case_test_user.correct_header(
            letter_id, build_header(letter_date=letter_date)
        )
        dates.append(await read_letter_date(engine, letter_id))

    assert dates == [None, date(2026, 11, 12), date(2026, 10, 1), None]


async def test_composed_letter_never_gets_a_letter_date(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("DATA_MODEL §5")
    letter_id = await case_test_user.save_letter_with_header(
        build_header(letter_date=None),
        letter_kind=LetterKind.COMPOSED,
        confirmed_at=NOW,
    )

    response = await case_test_user.correct_header(
        letter_id, build_header(build_number("AZ 1"), letter_date="2026-10-01")
    )

    assert response.status_code == 201
    assert response.json()["header"]["letter_date"] == "2026-10-01"
    assert await read_letter_date(case_test_user.engine, letter_id) is None


async def test_hundred_and_first_version_is_refused(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(CORRECTION_STORY)
    letter_id = await case_test_user.save_letter_with_header(build_header())
    for version_number in range(2, 100):
        await case_test_user.save_header_version(
            letter_id,
            build_header(),
            version_number=version_number,
            version_source=LetterHeaderVersionSource.USER,
            confirmed_at=NOW,
        )

    last_allowed = await _send_valid_correction(case_test_user, letter_id)
    refused = await _send_valid_correction(case_test_user, letter_id)
    all_versions = await case_test_user.get_header(letter_id)

    assert last_allowed.status_code == 201
    assert last_allowed.json()["version_number"] == 100
    assert len(all_versions.json()["items"]) == 100
    assert_problem(
        refused, 409, "header_version_limit_reached", "Header version limit reached"
    )
    assert await count_saved_rows(case_test_user.engine, [LetterHeaderVersion]) == 100


@ALL_HEADER_REQUESTS
async def test_unreadable_header_gives_no_half_answer(
    send_request: HeaderRequest, case_test_user: CaseTestUser
) -> None:
    allure.dynamic.story("SECURITY §5.2")
    letter_id = await save_ready_letter(case_test_user.engine, case_test_user.user_id)
    await save_and_commit_rows(
        case_test_user.engine,
        build_letter_header_version(letter_id, case_test_user.user_id),
    )

    response = await send_request(case_test_user, letter_id)

    assert (response.status_code, response.json().get("code")) == (
        500,
        "internal_error",
    )
    assert await count_saved_rows(case_test_user.engine, [LetterHeaderVersion]) == 1
    letter = (await case_test_user.get_letter(letter_id)).json()
    assert letter["is_header_confirmed"] is False


async def test_no_value_of_a_header_gets_into_a_log_or_an_error(
    case_test_user: CaseTestUser, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("SECURITY §15")
    personal_values = ("GEHEIM-4711", "Frau Geheimnis", "0221 987654", "Geheimweg 7")
    number, officer_name, phone, address = personal_values
    sender = NO_SENDER | {
        "officer_name": officer_name,
        "phone": phone,
        "address": address,
    }
    header = build_header(build_number(number), sender=sender)
    letter_id = await case_test_user.save_letter_with_header(header)

    with caplog.at_level(logging.DEBUG, logger="app"):
        await case_test_user.confirm_header(letter_id)
        await case_test_user.correct_header(letter_id, header)
        # Wrong on purpose: the answer must not repeat the value.
        refused = await case_test_user.correct_header(
            letter_id, header | {"reference_numbers": [build_number(number * 9)]}
        )
        await case_test_user.list_cases()

    assert refused.status_code == 422
    logged_text = " ".join(str(vars(record)) for record in caplog.records)
    for personal_value in personal_values:
        assert personal_value not in logged_text
        assert personal_value not in refused.text
