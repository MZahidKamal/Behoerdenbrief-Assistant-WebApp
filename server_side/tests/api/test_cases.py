"""API tests: the cases that confirmed headers build (API_DESIGN §4.4)."""

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import event, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.database import create_session_factory
from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.letters.constants import LetterKind
from app.features.letters.models import LetterHeaderVersion
from tests.factories.authorities import build_authority
from tests.support.authenticated_requests import NOW, assert_problem
from tests.support.case_requests import (
    CASES_ROUTE_PATH,
    NO_SENDER,
    CaseTestUser,
    build_header,
    build_number,
    count_saved_rows,
    save_case_test_user,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("cases")]

BUILD_STORY = "PRD C-01"
HISTORY_STORY = "PRD C-02"
LIST_STORY = "PRD C-03"
DELETION_STORY = "PRD H-04"
OWNER_STORY = "API_DESIGN §2.3"

CASE_MODELS = (UserAuthorityCase, LetterCase, CaseReferenceNumber, CaseContactVersion)
FOUR_KINDS = ("aktenzeichen", "kundennummer", "bg_nummer", "versichertennummer")


def _read_numbers(case: dict[str, Any], *, is_current: bool | None = None) -> list[str]:
    return [
        number["value"]
        for number in case["reference_numbers"]
        if is_current is None or number["is_current"] is is_current
    ]


def _read_officers(case: dict[str, Any]) -> list[tuple[str, bool]]:
    return [
        (contact["officer_name"], contact["is_current"]) for contact in case["contacts"]
    ]


async def test_one_letter_builds_one_case_for_each_number(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(BUILD_STORY)
    numbers = [build_number(f"NR {kind}", kind) for kind in FOUR_KINDS]
    other_number = build_number("RE 5", "other", "Rechnung")

    letter_id = await case_test_user.save_confirmed_letter(
        build_header(*numbers, other_number)
    )
    cases = await case_test_user.read_case_values()

    # A number of the kind `other` makes no case and is in no history.
    assert cases.keys() == {number["value"] for number in numbers}
    for number in numbers:
        case = cases[number["value"]]
        assert case["case_reference"] == number
        assert case["authority"]["id"] == str(case_test_user.authority_id)
        # The number of the case first, then the fixed order of the kinds.
        others = [other for other in numbers if other != number]
        assert case["reference_numbers"] == [
            current_number
            | {
                "source_letter_id": str(letter_id),
                "source_letter_date": "2026-11-12",
                "is_current": True,
            }
            for current_number in [number, *others]
        ]
        assert _read_officers(case) == [("Frau Möller", True)]


async def test_contact_is_the_sender_and_never_the_receiver(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(BUILD_STORY)
    sender = {
        "department": "Team 3",
        "officer_name": "Frau Möller",
        "phone": "0221 000000",
        "email": "amt@example.test",
        "address": "Amtsweg 1\n50667 Köln",
    }
    await case_test_user.save_confirmed_letter(
        build_header(build_number("AZ 1"), sender=sender)
    )

    case = (await case_test_user.read_case_values())["AZ 1"]

    [contact] = case["contacts"]
    assert {name: contact[name] for name in sender} == sender
    assert "Rahima Begum" not in str(case)
    assert "Altweg" not in str(case)


async def test_sender_without_a_value_gives_no_contact(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(BUILD_STORY)
    await case_test_user.save_confirmed_letter(
        build_header(build_number("AZ 1"), sender=NO_SENDER)
    )

    case = (await case_test_user.read_case_values())["AZ 1"]

    assert _read_numbers(case) == ["AZ 1"]
    assert case["contacts"] == []


async def test_unconfirmed_header_builds_no_case(case_test_user: CaseTestUser) -> None:
    allure.dynamic.story(BUILD_STORY)
    await case_test_user.save_letter_with_header(build_header(build_number("AZ 1")))

    assert await case_test_user.read_case_values() == {}


async def test_same_number_in_another_writing_is_one_case(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("SECURITY §5.6")
    await case_test_user.save_confirmed_letter(
        build_header(
            build_number("az\u00a012 34", label="Zeichen"),
            build_number("AZ1234", "kundennummer", "Kundennummer"),
        )
    )
    await case_test_user.save_confirmed_letter(build_header(build_number("Az 1 2 3 4")))

    cases = await case_test_user.read_case_values()

    # The first number of the first letter names the case.
    [case] = cases.values()
    assert case["case_reference"] == build_number("az\u00a012 34", label="Zeichen")
    assert len(_read_numbers(case)) == 3
    assert len(case["contacts"]) == 2


async def test_same_number_at_another_authority_is_another_case(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("SECURITY §5.6")
    other_authority_id = uuid4()
    await save_and_commit_rows(
        case_test_user.engine, build_authority(id=other_authority_id)
    )
    header = build_header(build_number("AZ 1"))
    await case_test_user.save_confirmed_letter(header)
    await case_test_user.save_confirmed_letter(header, authority_id=other_authority_id)

    all_cases = (await case_test_user.list_cases()).json()["items"]
    filtered_cases = (await case_test_user.list_cases(other_authority_id)).json()
    unknown_authority = (await case_test_user.list_cases(uuid4())).json()

    assert len(all_cases) == 2
    assert [item["authority"]["id"] for item in filtered_cases["items"]] == [
        str(other_authority_id)
    ]
    assert unknown_authority == {"items": []}


async def test_correction_replaces_everything_of_its_letter(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(HISTORY_STORY)
    letter_id = await case_test_user.save_confirmed_letter(
        build_header(build_number("BLEIBT"), build_number("GEHT"))
    )
    cases_before = await case_test_user.read_case_values()

    await case_test_user.correct_header(
        letter_id,
        build_header(
            build_number("BLEIBT"),
            build_number("NEU"),
            letter_date="2026-10-01",
            officer_name="Herr Neu",
        ),
    )
    cases_after = await case_test_user.read_case_values()

    # A case that stays keeps its id. The other one had no other letter.
    assert cases_after.keys() == {"BLEIBT", "NEU"}
    assert cases_after["BLEIBT"]["id"] == cases_before["BLEIBT"]["id"]
    assert (await case_test_user.get_case(cases_before["GEHT"]["id"])).status_code == (
        404
    )
    for case in cases_after.values():
        assert sorted(_read_numbers(case)) == ["BLEIBT", "NEU"]
        assert _read_officers(case) == [("Herr Neu", True)]
        assert {
            row["source_letter_date"]
            for row in case["reference_numbers"] + case["contacts"]
        } == {"2026-10-01"}


async def test_correction_without_numbers_removes_all_cases(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(HISTORY_STORY)
    letter_id = await case_test_user.save_confirmed_letter(
        build_header(build_number("AZ 1"))
    )

    await case_test_user.correct_header(letter_id, build_header())

    assert await count_saved_rows(case_test_user.engine, CASE_MODELS) == 0


async def test_newest_letter_date_wins_and_not_the_newest_confirmation(
    case_test_user: CaseTestUser, application_clock: ManualClock
) -> None:
    allure.dynamic.story(HISTORY_STORY)
    case_number = build_number("AZ 1")
    old_letter_id = await case_test_user.save_confirmed_letter(
        build_header(
            case_number,
            build_number("KD ALT", "kundennummer"),
            letter_date="2026-01-10",
            officer_name="Frau Alt",
        )
    )
    application_clock.move_forward(timedelta(minutes=1))
    await case_test_user.save_confirmed_letter(
        build_header(
            case_number,
            build_number("KD NEU", "kundennummer"),
            letter_date="2026-06-10",
            officer_name="Frau Neu",
        )
    )

    # The old letter is corrected last. It must stay old.
    application_clock.move_forward(timedelta(minutes=1))
    await case_test_user.correct_header(
        old_letter_id,
        build_header(
            case_number,
            build_number("KD ALT", "kundennummer"),
            letter_date="2026-01-11",
            officer_name="Frau Alt",
        ),
    )
    case = (await case_test_user.read_case_values())["AZ 1"]

    assert _read_officers(case) == [("Frau Neu", True), ("Frau Alt", False)]
    assert _read_numbers(case, is_current=True) == ["AZ 1", "KD NEU"]
    assert _read_numbers(case, is_current=False) == ["AZ 1", "KD ALT"]


async def test_letters_without_a_date_come_after_all_others(
    case_test_user: CaseTestUser, application_clock: ManualClock
) -> None:
    allure.dynamic.story(HISTORY_STORY)
    for officer_name, letter_date in (
        ("Mit Datum", "2020-01-01"),
        ("Ohne Datum, zuerst", None),
        ("Ohne Datum, zuletzt", None),
    ):
        await case_test_user.save_confirmed_letter(
            build_header(
                build_number("AZ 1"), letter_date=letter_date, officer_name=officer_name
            )
        )
        application_clock.move_forward(timedelta(minutes=1))

    case = (await case_test_user.read_case_values())["AZ 1"]
    [summary] = (await case_test_user.list_cases()).json()["items"]

    # Among the letters without a date, the newest confirmation comes first.
    assert _read_officers(case) == [
        ("Mit Datum", True),
        ("Ohne Datum, zuletzt", False),
        ("Ohne Datum, zuerst", False),
    ]
    assert [number["is_current"] for number in case["reference_numbers"]] == [
        True,
        False,
        False,
    ]
    assert summary["newest_letter_date"] == "2020-01-01"


async def test_all_numbers_of_one_kind_in_the_newest_letter_are_current(
    case_test_user: CaseTestUser, application_clock: ManualClock
) -> None:
    allure.dynamic.story(HISTORY_STORY)
    await case_test_user.save_confirmed_letter(
        build_header(
            build_number("AZ 1"),
            build_number("BG 9", "bg_nummer"),
            letter_date="2026-01-01",
        )
    )
    application_clock.move_forward(timedelta(minutes=1))
    await case_test_user.save_confirmed_letter(
        build_header(
            build_number("AZ 3"),
            build_number("AZ 2"),
            build_number("AZ 1"),
            letter_date="2026-02-02",
        )
    )

    case = (await case_test_user.read_case_values())["AZ 1"]

    # The newer letter has no `bg_nummer`, so the older one stays current.
    assert _read_numbers(case, is_current=True) == ["AZ 1", "AZ 2", "AZ 3", "BG 9"]
    assert _read_numbers(case, is_current=False) == ["AZ 1"]


async def test_newer_letter_without_a_contact_changes_no_contact(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(HISTORY_STORY)
    await case_test_user.save_confirmed_letter(
        build_header(build_number("AZ 1"), letter_date="2026-01-01")
    )
    await case_test_user.save_confirmed_letter(
        build_header(build_number("AZ 1"), letter_date="2026-02-02", officer_name=None)
    )

    case = (await case_test_user.read_case_values())["AZ 1"]

    assert _read_officers(case) == [("Frau Möller", True)]
    assert len(case["reference_numbers"]) == 2


async def test_list_is_sorted_by_authority_then_by_date(
    case_test_user: CaseTestUser, application_clock: ManualClock
) -> None:
    allure.dynamic.story(LIST_STORY)
    first_id, last_id = uuid4(), uuid4()
    await save_and_commit_rows(
        case_test_user.engine,
        build_authority(id=last_id, display_name="Zollamt Invented"),
        build_authority(id=first_id, display_name="aok Invented"),
    )
    for value, authority_id, letter_date in (
        ("Z UNDATED FIRST", last_id, None),
        ("Z UNDATED LAST", last_id, None),
        ("Z OLD", last_id, "2026-01-01"),
        ("Z NEW", last_id, "2026-02-02"),
        ("A OLD", first_id, "2020-01-01"),
    ):
        await case_test_user.save_confirmed_letter(
            build_header(build_number(value), letter_date=letter_date),
            authority_id=authority_id,
        )
        application_clock.move_forward(timedelta(minutes=1))

    items = (await case_test_user.list_cases()).json()["items"]

    assert [
        (item["case_reference"]["value"], item["newest_letter_date"]) for item in items
    ] == [
        ("A OLD", "2020-01-01"),
        ("Z NEW", "2026-02-02"),
        ("Z OLD", "2026-01-01"),
        ("Z UNDATED LAST", None),
        ("Z UNDATED FIRST", None),
    ]


async def test_case_of_another_user_looks_like_an_unknown_one(
    case_test_user: CaseTestUser,
    server_error_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNER_STORY)
    other_user = await save_case_test_user(
        case_test_user.engine, signing_key, server_error_client
    )
    await other_user.save_confirmed_letter(build_header(build_number("AZ 1")))
    [foreign_case] = (await other_user.list_cases()).json()["items"]

    foreign_response = await case_test_user.get_case(foreign_case["id"])
    unknown_response = await case_test_user.get_case(uuid4())
    own_list = await case_test_user.list_cases()
    filtered_list = await case_test_user.list_cases(other_user.authority_id)

    for response in (foreign_response, unknown_response):
        assert_problem(response, 404, "not_found", "Case not found")
    assert own_list.json() == {"items": []}
    assert filtered_list.json() == {"items": []}


async def test_two_users_with_one_number_have_two_cases(
    case_test_user: CaseTestUser,
    server_error_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(OWNER_STORY)
    other_user = await save_case_test_user(
        case_test_user.engine, signing_key, server_error_client
    )
    for user, officer_name in (
        (case_test_user, "Frau Eins"),
        (other_user, "Frau Zwei"),
    ):
        letter_id = await user.save_confirmed_letter(
            build_header(build_number("AZ 1"), officer_name=officer_name),
            authority_id=case_test_user.authority_id,
        )

    # The deletion of one user never touches the case of the other one.
    await other_user.delete_letter(letter_id)

    cases = await case_test_user.read_case_values()
    assert list(cases) == ["AZ 1"]
    assert _read_officers(cases["AZ 1"]) == [("Frau Eins", True)]
    assert await count_saved_rows(case_test_user.engine, [UserAuthorityCase]) == 1
    assert await other_user.read_case_values() == {}


async def test_read_only_account_sees_its_cases(
    case_test_user: CaseTestUser,
    server_error_client: httpx.AsyncClient,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story("PRD B-09")
    user = await save_case_test_user(
        case_test_user.engine, signing_key, server_error_client, is_read_only=True
    )
    await user.save_confirmed_letter(build_header(build_number("AZ 1")))

    assert (await user.read_case_values()).keys() == {"AZ 1"}


@pytest.mark.parametrize(
    "path", [CASES_ROUTE_PATH, f"{CASES_ROUTE_PATH}/{UUID(int=1)}"]
)
async def test_cases_need_a_login(path: str, case_test_user: CaseTestUser) -> None:
    allure.dynamic.story(OWNER_STORY)

    assert (await case_test_user.client.get(path)).status_code == 401


async def _count_statements(engine: AsyncEngine, user: CaseTestUser) -> list[int]:
    # The number of SQL statements of the list, then of one case.
    statements: list[str] = []

    def remember(
        _connection: object, _cursor: object, statement: str, *_: object
    ) -> None:
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", remember)
    try:
        listed = await user.list_cases()
        counts = [len(statements)]
        statements.clear()
        await user.get_case(listed.json()["items"][0]["id"])
        counts.append(len(statements))
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", remember)
    return counts


async def test_number_of_queries_does_not_grow(case_test_user: CaseTestUser) -> None:
    allure.dynamic.story("API_DESIGN §4.4")
    engine = case_test_user.engine
    await case_test_user.save_confirmed_letter(build_header(build_number("AZ 0")))
    # The first request also writes the last activity, so it does not count.
    await case_test_user.list_cases()
    counts_of_one = await _count_statements(engine, case_test_user)

    for position in range(5):
        await case_test_user.save_confirmed_letter(
            build_header(build_number("AZ 0"), build_number(f"AZ {position}"))
        )
    counts_of_many = await _count_statements(engine, case_test_user)

    assert len((await case_test_user.list_cases()).json()["items"]) == 5
    assert counts_of_many == counts_of_one


async def test_unreadable_value_gives_no_half_case(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("SECURITY §5.2")
    await case_test_user.save_confirmed_letter(build_header(build_number("AZ 1")))
    [case] = (await case_test_user.list_cases()).json()["items"]
    async with create_session_factory(case_test_user.engine).begin() as session:
        await session.execute(
            update(UserAuthorityCase).values(
                case_reference_value_encrypted=b"\x01invented encrypted bytes"
            )
        )

    for response in (
        await case_test_user.list_cases(),
        await case_test_user.get_case(case["id"]),
    ):
        assert (response.status_code, response.json().get("code")) == (
            500,
            "internal_error",
        )
        assert "AZ 1" not in response.text


async def test_composed_letter_changes_no_case(case_test_user: CaseTestUser) -> None:
    allure.dynamic.story("PRD C-04")
    await case_test_user.save_confirmed_letter(build_header(build_number("AZ 1")))
    case_before = (await case_test_user.read_case_values())["AZ 1"]
    composed_letter_id = await case_test_user.save_letter_with_header(
        build_header(build_number("AZ 1"), letter_date=None),
        letter_kind=LetterKind.COMPOSED,
        confirmed_at=NOW,
    )
    await case_test_user.link_letter(composed_letter_id, UUID(case_before["id"]))

    response = await case_test_user.correct_header(
        composed_letter_id,
        build_header(build_number("AZ 1"), build_number("AZ 2"), officer_name="Neu"),
    )

    assert response.status_code == 201
    assert await case_test_user.read_case_values() == {"AZ 1": case_before}
    # The link of the composed letter stays too.
    assert await count_saved_rows(case_test_user.engine, [LetterCase]) == 2


async def test_case_with_only_a_composed_letter_is_deleted(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(DELETION_STORY)
    uploaded_letter_id = await case_test_user.save_confirmed_letter(
        build_header(build_number("AZ 1"))
    )
    case = (await case_test_user.read_case_values())["AZ 1"]
    composed_letter_id = await case_test_user.save_letter_with_header(
        build_header(build_number("AZ 1"), letter_date=None),
        letter_kind=LetterKind.COMPOSED,
        confirmed_at=NOW,
    )
    await case_test_user.link_letter(composed_letter_id, UUID(case["id"]))
    header_before = (await case_test_user.get_header(composed_letter_id)).json()

    response = await case_test_user.delete_letter(uploaded_letter_id)

    assert response.status_code == 204
    assert await count_saved_rows(case_test_user.engine, CASE_MODELS) == 0
    # The composed letter keeps its own header versions.
    header_after = (await case_test_user.get_header(composed_letter_id)).json()
    assert header_after == header_before


async def test_correction_also_deletes_a_case_with_only_a_composed_letter(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(HISTORY_STORY)
    uploaded_letter_id = await case_test_user.save_confirmed_letter(
        build_header(build_number("AZ 1"))
    )
    case = (await case_test_user.read_case_values())["AZ 1"]
    composed_letter_id = await case_test_user.save_letter_with_header(
        build_header(letter_date=None),
        letter_kind=LetterKind.COMPOSED,
        confirmed_at=NOW,
    )
    await case_test_user.link_letter(composed_letter_id, UUID(case["id"]))

    await case_test_user.correct_header(
        uploaded_letter_id, build_header(build_number("AZ 2"))
    )

    assert (await case_test_user.read_case_values()).keys() == {"AZ 2"}
    assert await count_saved_rows(case_test_user.engine, [LetterCase]) == 1


async def test_deleted_letter_takes_only_its_own_rows(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(DELETION_STORY)
    deleted_letter_id = await case_test_user.save_confirmed_letter(
        build_header(
            build_number("AZ 1"),
            build_number("AZ 2"),
            letter_date="2026-06-06",
            officer_name="Frau Neu",
        )
    )
    await case_test_user.save_confirmed_letter(
        build_header(
            build_number("AZ 1"), letter_date="2026-01-01", officer_name="Frau Alt"
        )
    )

    await case_test_user.delete_letter(deleted_letter_id)

    # The older letter still supports its case, and its values are current again.
    cases = await case_test_user.read_case_values()
    assert cases.keys() == {"AZ 1"}
    assert _read_officers(cases["AZ 1"]) == [("Frau Alt", True)]
    assert _read_numbers(cases["AZ 1"], is_current=True) == ["AZ 1"]
    # One case, one link, one number and one contact.
    assert await count_saved_rows(case_test_user.engine, CASE_MODELS) == 4
    assert await count_saved_rows(case_test_user.engine, [LetterHeaderVersion]) == 1
