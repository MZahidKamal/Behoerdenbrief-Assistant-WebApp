"""API tests: every accepted header can be saved with its cases (MEMORY D-252).

Many invented headers with strange signs and the largest lengths go through the
real API, one part as input of a user and one part as answer of the AI. The seeds
are fixed, so each run has the same headers.
"""

import json
import random
from datetime import timedelta
from typing import Any, Final

import allure
import pytest

from app.features.cases.models import (
    CaseContactVersion,
    CaseReferenceNumber,
    LetterCase,
    UserAuthorityCase,
)
from app.features.letters.letter_reading import build_stored_header
from tests.support.case_requests import (
    NO_SENDER,
    CaseTestUser,
    build_header,
    build_number,
    count_saved_rows,
)
from tests.support.letter_answers import build_letter_answer, read_answer_text
from tests.support.manual_clock import ManualClock

pytestmark = [allure.feature("letters")]

STORY = "MEMORY D-252"
CASE_MODELS = (UserAuthorityCase, LetterCase, CaseReferenceNumber, CaseContactVersion)

KINDS: Final = (
    "aktenzeichen",
    "kundennummer",
    "bg_nummer",
    "versichertennummer",
    "other",
)
NORMAL_SIGNS: Final = "AZaz059ßÄéক৪٣-/. "
# Other spaces, signs without a width, control signs, separators, a sign that
# gets longer in its normal form, and a sign of four bytes.
STRANGE_SIGNS: Final = (
    "\u00a0\u2003\u202f\u3000\t\n\r\x1c\x85\u2028\u2029"
    "\u200b\u200c\u200d\u2060\ufeff\u00ad\u202e\x00\x07\x7f"
    "\u0301\ufb03\u2167\U0001f600"
)
# A half of a character cannot be saved as UTF-8.
HALF_SIGN: Final = "\ud83d"

LARGEST_HEADER: Final = build_header(
    *(
        build_number(f"{position}" + "\U0001d7d8" * 49, kind, "\U0001f600" * 50)
        for position, kind in enumerate(KINDS * 2)
    ),
    sender={
        "department": "\U0001f600" * 100,
        "officer_name": "\U0001f600" * 100,
        "phone": "\U0001f600" * 30,
        "email": f"{'a' * 64}@{'b' * 63}.{'c' * 63}.{'d' * 58}.de",
        "address": "\n".join(["\U0001f600" * 32] * 6),
    },
    receiver={"name": "\U0001f600" * 100, "address": "\n".join(["ß" * 32] * 6)},
)


def _build_text(source: random.Random, longest_text: int) -> str:
    # Most texts are good. A header with one bad text is refused as a whole, so
    # too many bad ones would leave nothing to save.
    if source.random() < 0.85:
        length = source.choice((5, 12, longest_text - 2))
        # The joiner and the other space inside a text are allowed.
        signs = NORMAL_SIGNS + "\u200d\u00a0\U0001f600"
        return "A" + "".join(source.choice(signs) for _ in range(length)) + "9"
    signs = source.choice(
        (NORMAL_SIGNS, NORMAL_SIGNS + STRANGE_SIGNS, STRANGE_SIGNS, HALF_SIGN)
    )
    length = source.choice((0, 1, 2, 5, 12, longest_text, longest_text + 1))
    return "".join(source.choice(signs) for _ in range(length))


def _build_optional_text(source: random.Random, longest_text: int) -> str | None:
    return None if source.random() < 0.6 else _build_text(source, longest_text)


def _build_invented_header(source: random.Random) -> dict[str, Any]:
    numbers = [
        build_number(
            _build_text(source, 50),
            source.choice(KINDS),
            "Zeichen" if source.random() < 0.6 else _build_text(source, 50),
        )
        for _ in range(source.choice((0, 1, 1, 2, 3)))
    ]
    return build_header(
        *numbers,
        letter_date=source.choice((None, "2000-01-01", "2026-02-28", "2100-12-31")),
        sender={
            "department": _build_optional_text(source, 100),
            "officer_name": _build_optional_text(source, 100),
            "phone": _build_optional_text(source, 30),
            "email": source.choice(
                (None, None, "amt@musteramt.example", "a\u200bb@musteramt.example")
            ),
            "address": _build_optional_text(source, 200),
        },
        receiver={
            "name": _build_optional_text(source, 100),
            "address": _build_optional_text(source, 200),
        },
    )


@pytest.mark.parametrize("seed", range(6))
async def test_accepted_header_of_a_user_is_saved_with_its_cases(
    seed: int, case_test_user: CaseTestUser, application_clock: ManualClock
) -> None:
    allure.dynamic.story(STORY)
    source = random.Random(seed)  # noqa: S311  # Invented test data, no secret.
    letter_id = await case_test_user.save_letter_with_header(build_header())
    no_values = build_header(
        letter_date=None, sender=NO_SENDER, receiver={"name": None, "address": None}
    )
    headers = [no_values, LARGEST_HEADER]
    headers += [_build_invented_header(source) for _ in range(90)]

    statuses = []
    case_counts = []
    for header in headers:
        # The limit of requests for one minute is not the topic here.
        application_clock.move_forward(timedelta(seconds=5))
        response = await case_test_user.correct_header(letter_id, header)
        statuses.append(response.status_code)
        if response.status_code == 201:
            # The user can save again what the answer shows.
            saved_header = response.json()["header"]
            del saved_header["deadlines"]
            assert (await case_test_user.list_cases()).status_code == 200
            case_counts.append(
                await count_saved_rows(case_test_user.engine, [UserAuthorityCase])
            )

    # Never a 500: a header is refused, or it is saved with all its cases.
    assert set(statuses) == {201, 422}
    assert statuses[:2] == [201, 201]
    assert case_counts[:2] == [0, 8]
    # Without these counts the test could pass with headers of one kind only.
    assert statuses.count(201) >= 15
    assert statuses.count(422) >= 15
    assert sum(count > 0 for count in case_counts) >= 5
    # Every number and the contact can be read again.
    await case_test_user.read_case_values()


async def _save_header_of_the_ai(user: CaseTestUser, header: dict[str, Any]) -> int:
    # Reads the header like a real answer. Returns the number of its numbers.
    numbers = header["reference_numbers"]
    answer = build_letter_answer(
        header={
            "letter_date": header["letter_date"],
            "reference_numbers": numbers,
            "deadlines": [],
        },
        sender=header["sender"],
        receiver=header["receiver"],
        extracted_text="Brief\n" + "\n".join(number["value"] for number in numbers),
    )
    result = await read_answer_text(json.dumps(answer))
    stored_header = build_stored_header(result)
    letter_id = await user.save_letter_with_header(stored_header)

    confirmation = await user.confirm_header(letter_id)
    # The page sends the same header again when the user changes one value.
    sent_header = {
        name: value for name, value in stored_header.items() if name != "deadlines"
    }
    correction = await user.correct_header(letter_id, sent_header)

    assert (confirmation.status_code, correction.status_code) == (200, 201)
    return len(result.header.reference_numbers)


@pytest.mark.parametrize("seed", range(4))
async def test_every_header_of_the_ai_can_be_confirmed_and_saved_again(
    seed: int, case_test_user: CaseTestUser, application_clock: ManualClock
) -> None:
    allure.dynamic.story(STORY)
    source = random.Random(seed)  # noqa: S311  # Invented test data, no secret.
    no_values = build_header(
        letter_date=None, sender=NO_SENDER, receiver={"name": None, "address": None}
    )
    headers = [no_values, LARGEST_HEADER]
    headers += [_build_invented_header(source) for _ in range(40)]

    number_counts = []
    for header in headers:
        # The limit of requests for one minute is not the topic here.
        application_clock.move_forward(timedelta(seconds=5))
        number_counts.append(await _save_header_of_the_ai(case_test_user, header))

    assert number_counts[0] == 0
    assert number_counts[1] == 10
    assert sum(count > 0 for count in number_counts) >= 5
    assert (await case_test_user.list_cases()).status_code == 200
    assert await count_saved_rows(case_test_user.engine, CASE_MODELS) > 0
