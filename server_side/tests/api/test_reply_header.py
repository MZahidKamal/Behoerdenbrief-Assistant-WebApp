"""Tests with saved letters: which header a reply uses (PRD R-03, T-417).

No route uses it yet, so the tests call the function after real requests.
All texts are invented (SECURITY §16a).
"""

from uuid import UUID, uuid4

import allure
import pytest

from app.core.database import create_session_factory
from app.features.replies.exceptions import (
    HeaderNotConfirmedError,
    RecipientAddressMissingError,
)
from app.features.replies.reply_header_service import ReplyHeader, read_reply_header
from tests.support.case_requests import (
    NO_SENDER,
    CaseTestUser,
    build_header,
    build_number,
)
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS

pytestmark = [allure.feature("replies")]

HEADER_STORY = "PRD R-03"
SENDER = NO_SENDER | {"address": "Amtsweg 2\n10115 Berlin"}


async def _read(
    user: CaseTestUser, letter_id: UUID, user_id: UUID | None = None
) -> ReplyHeader:
    async with create_session_factory(user.engine)() as session:
        return await read_reply_header(
            session,
            user_id=user_id or user.user_id,
            letter_id=letter_id,
            encryption_keys=TEST_ENCRYPTION_KEYS,
        )


async def test_reply_uses_the_newest_header_after_a_correction(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(HEADER_STORY)
    user = case_test_user
    letter_id = await user.save_confirmed_letter(
        build_header(build_number("AZ 1"), sender=SENDER)
    )
    new_sender = NO_SENDER | {"address": "Neuer Weg 3\n20095 Hamburg"}
    corrected_header = build_header(
        build_number("V 9", "other", "Vorgang"),
        build_number("AZ 2"),
        sender=new_sender,
        letter_date="2026-11-13",
    )
    response = await user.correct_header(letter_id, corrected_header)
    assert response.status_code == 201

    reply_header = await _read(user, letter_id)

    assert str(reply_header.header_version_id) == response.json().get("id")
    assert reply_header.recipient_address == new_sender["address"]
    assert reply_header.reference_lines == ("Vorgang: V 9", "Aktenzeichen: AZ 2")
    assert reply_header.reference_numbers == ("V 9", "AZ 2")
    assert reply_header.letter_date_line == "Ihr Schreiben vom 13.11.2026"


async def test_uploaded_letter_must_be_confirmed_first(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story(HEADER_STORY)
    user = case_test_user
    letter_id = await user.save_letter_with_header(build_header(sender=SENDER))

    with pytest.raises(HeaderNotConfirmedError):
        await _read(user, letter_id)

    assert (await user.confirm_header(letter_id)).status_code == 200
    assert (await _read(user, letter_id)).recipient_address == SENDER["address"]


async def test_header_of_another_user_is_never_read(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("API_DESIGN §2.3")
    user = case_test_user
    letter_id = await user.save_confirmed_letter(build_header(sender=SENDER))

    with pytest.raises(HeaderNotConfirmedError):
        await _read(user, letter_id, uuid4())


async def test_composed_letter_replies_to_the_contact_of_its_case(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("PRD C-04")
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"), sender=SENDER)
    letter_id = UUID((await user.compose_letter(case_id)).json()["id"])

    reply_header = await _read(user, letter_id)

    assert reply_header.recipient_address == SENDER["address"]
    assert reply_header.reference_lines == ("Aktenzeichen: AZ 1",)
    assert reply_header.letter_date_line is None

    # A date in a corrected header of an own letter names no letter of the
    # authority, so it changes nothing here.
    corrected_header = build_header(build_number("AZ 1"), sender=SENDER)
    response = await user.correct_header(letter_id, corrected_header)
    assert response.status_code == 201
    assert (await _read(user, letter_id)).letter_date_line is None


async def test_composed_letter_without_a_contact_has_no_recipient(
    case_test_user: CaseTestUser,
) -> None:
    allure.dynamic.story("PRD C-04")
    user = case_test_user
    case_id = await user.save_case(build_number("AZ 1"), officer_name=None)
    letter_id = UUID((await user.compose_letter(case_id)).json()["id"])

    with pytest.raises(RecipientAddressMissingError):
        await _read(user, letter_id)
