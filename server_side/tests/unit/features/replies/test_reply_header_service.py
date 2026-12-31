"""Unit tests: what a reply takes from the header of its letter (PRD R-03).

All texts are invented (SECURITY §16a).
"""

from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import allure
import pytest

from app.features.letters.constants import ReferenceNumberKind
from app.features.letters.current_header_service import ConfirmedLetterHeader
from app.features.letters.schemas import (
    LetterHeader,
    LetterHeaderReceiver,
    LetterHeaderReferenceNumber,
    LetterHeaderSender,
)
from app.features.replies import reply_header_service
from app.features.replies.exceptions import (
    HeaderNotConfirmedError,
    RecipientAddressMissingError,
)
from app.features.replies.reply_header_service import ReplyHeader, read_reply_header
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS

pytestmark = [allure.feature("replies")]

HEADER_STORY = "PRD R-03"
ADDRESS = "Amtsweg 2\n10115 Berlin"


def _build_number(
    label: str, value: str, kind: str = "aktenzeichen"
) -> LetterHeaderReferenceNumber:
    return LetterHeaderReferenceNumber(
        kind=ReferenceNumberKind(kind), label=label, value=value
    )


def _build_header(
    *numbers: LetterHeaderReferenceNumber,
    address: str | None = ADDRESS,
    letter_date: date | None = date(2026, 3, 5),
) -> LetterHeader:
    return LetterHeader(
        sender=LetterHeaderSender(
            department="Team 4",
            officer_name="Frau Beispiel",
            phone=None,
            email=None,
            address=address,
        ),
        receiver=LetterHeaderReceiver(name="Rahima Begum", address="Altweg 1"),
        letter_date=letter_date,
        deadlines=(),
        reference_numbers=numbers,
    )


async def _read(
    monkeypatch: pytest.MonkeyPatch,
    header: LetterHeader | None,
    *,
    is_uploaded: bool = True,
) -> tuple[ReplyHeader, AsyncMock]:
    confirmed_header = (
        None
        if header is None
        else ConfirmedLetterHeader(
            header_version_id=uuid4(),
            is_uploaded=is_uploaded,
            authority_id=uuid4(),
            header=header,
        )
    )
    find_header = AsyncMock(return_value=confirmed_header)
    monkeypatch.setattr(reply_header_service, "find_confirmed_header", find_header)
    reply_header = await read_reply_header(
        AsyncMock(),
        user_id=uuid4(),
        letter_id=uuid4(),
        encryption_keys=TEST_ENCRYPTION_KEYS,
    )
    return reply_header, find_header


async def test_reply_gets_every_number_in_the_order_of_the_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(HEADER_STORY)
    header = _build_header(
        _build_number("Vorgang", "V 9", "other"),
        _build_number("Aktenzeichen", "AZ 1"),
        _build_number("Kundennummer", "KD 7", "kundennummer"),
    )

    reply_header, find_header = await _read(monkeypatch, header)

    assert reply_header.recipient_address == ADDRESS
    assert reply_header.reference_lines == (
        "Vorgang: V 9",
        "Aktenzeichen: AZ 1",
        "Kundennummer: KD 7",
    )
    assert reply_header.letter_date_line == "Ihr Schreiben vom 05.03.2026"
    # The check of the German letter gets the values of the same version.
    assert reply_header.reference_numbers == ("V 9", "AZ 1", "KD 7")
    assert find_header.await_count == 1


async def test_reply_without_numbers_and_date_has_no_such_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(HEADER_STORY)

    reply_header, _ = await _read(monkeypatch, _build_header(letter_date=None))

    assert reply_header.reference_lines == ()
    assert reply_header.reference_numbers == ()
    assert reply_header.letter_date_line is None


async def test_letter_from_a_case_never_has_a_date_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("RAG §7.6")

    # The user has written a date into the header of the own letter.
    reply_header, _ = await _read(monkeypatch, _build_header(), is_uploaded=False)

    assert reply_header.letter_date_line is None


@pytest.mark.parametrize("label", ["Zeichen", "Zeichen:", "Zeichen :"])
async def test_label_line_has_exactly_one_colon(
    label: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story("RAG §7.6")

    reply_header, _ = await _read(
        monkeypatch, _build_header(_build_number(label, "A:1"))
    )

    assert reply_header.reference_lines == ("Zeichen: A:1",)


async def test_nothing_is_escaped_for_html(monkeypatch: pytest.MonkeyPatch) -> None:
    allure.dynamic.story("SECURITY §9.1")

    reply_header, _ = await _read(
        monkeypatch,
        _build_header(_build_number("A & B", "<1>"), address="Weg <2> & Co"),
    )

    assert reply_header.recipient_address == "Weg <2> & Co"
    assert reply_header.reference_lines == ("A & B: <1>",)


async def test_header_that_is_not_confirmed_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story(HEADER_STORY)

    with pytest.raises(HeaderNotConfirmedError) as error_information:
        await _read(monkeypatch, None)

    error = error_information.value
    assert (error.code, error.status) == ("header_not_confirmed", 422)


@pytest.mark.parametrize("address", [None, "", " \n "], ids=["none", "empty", "blank"])
async def test_header_without_an_address_is_refused(
    address: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    allure.dynamic.story(HEADER_STORY)

    with pytest.raises(RecipientAddressMissingError) as error_information:
        await _read(monkeypatch, _build_header(address=address))

    error = error_information.value
    assert (error.code, error.status) == ("recipient_address_missing", 422)
    # The error has no value of the header.
    assert "Beispiel" not in f"{error!r} {error}"


async def test_reply_header_never_shows_its_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §15")

    reply_header, _ = await _read(
        monkeypatch, _build_header(_build_number("Aktenzeichen", "AZ 1"))
    )

    shown_text = f"{reply_header!r} {reply_header}"
    for hidden_value in ("Amtsweg", "AZ 1", "05.03.2026"):
        assert hidden_value not in shown_text
