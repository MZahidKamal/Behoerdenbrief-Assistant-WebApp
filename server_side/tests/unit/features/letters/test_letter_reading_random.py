"""Compare the checks of a letter answer with a simple model on random letters.

The generator builds a letter from facts that it knows. So the model knows
without any text search which answers are true and which are invented.
"""

import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

import allure

from tests.support.letter_answers import build_letter_answer, read_answer

pytestmark = [allure.feature("letters")]

LETTER_COUNT = 400
LETTER_DATE = date(2026, 11, 2)
SPACES = [" ", "  ", "\n", "\u00a0", " \n", "\n\n"]
QUOTE_WORDS = ["Bitte", "Unterlagen", "für", "Nachweise", "schicken", "bis"]
# Only the months that the invented deadlines use.
MONTH_NAMES = {10: "Oktober", 11: "November", 12: "Dezember", 1: "Januar"}


@dataclass
class InventedLetter:
    """A letter and what the checks must keep of its answers."""

    text: str = ""
    deadline_answers: list[dict[str, object]] = field(default_factory=list)
    number_answers: list[dict[str, object]] = field(default_factory=list)
    kept_deadlines: list[tuple[date, str]] = field(default_factory=list)
    kept_numbers: list[tuple[str, str]] = field(default_factory=list)
    dropped_deadline_count: int = 0
    dropped_number_count: int = 0


def _print_words(generator: random.Random, words: list[str]) -> str:
    # Print the words like a letter: any space, and sometimes a split word.
    printed_words = []
    for word in words:
        if word.isalpha() and len(word) > 5 and generator.random() < 0.3:
            position = generator.randint(2, len(word) - 2)
            word = f"{word[:position]}-\n{word[position:]}"  # noqa: PLW2901
        printed_words.append(word)
    return "".join(word + generator.choice(SPACES) for word in printed_words)


def _print_number(generator: random.Random, number: str) -> str:
    # No space before the last sign: "12 3" can be one number or two, so a cut
    # "12" would be found there. This is a known limit (MEMORY D-334).
    return (
        "".join(
            sign + (" " if generator.random() < 0.2 else "") for sign in number[:-2]
        )
        + number[-2:]
    )


def _write_date(generator: random.Random, day: date) -> list[str]:
    # The words of a date, in one of the forms that a letter prints.
    month_name = MONTH_NAMES[day.month]
    return generator.choice(
        [
            [f"{day:%d.%m.%Y}"],
            [f"{day.day}.", f"{day.month}.", f"{day.year}"],
            [f"{day.day}.", month_name, f"{day.year}"],
            [f"{day.day}.", month_name],
        ]
    )


def _add_deadlines(
    generator: random.Random, letter: InventedLetter, cases: Counter[str]
) -> None:
    facts: list[tuple[date, list[str], list[str]]] = []
    for number in range(generator.randint(0, 4)):
        # The number makes each sentence different from all others.
        day = LETTER_DATE + timedelta(days=generator.choice([-3, -1, 0, 1, 14, 60]))
        words = [f"({number})", *generator.sample(QUOTE_WORDS, 3)]
        facts.append((day, words, _write_date(generator, day)))
    letter.text += "".join(
        _print_words(generator, words + date_words) for _, words, date_words in facts
    )

    known_facts: set[int] = set()
    for _ in range(generator.randint(0, 6)):
        case = generator.choice(
            ["true", "true", "wrong date", "other date", "other word", "no day"]
        )
        if case in ("true", "wrong date") and facts:
            index = generator.randrange(len(facts))
            day, words, date_words = facts[index]
            quote = _print_words(generator, words + date_words)
            if case == "wrong date":
                wrong_day = generator.choice(
                    [
                        day + timedelta(days=1),
                        day + timedelta(days=31),
                        # One year later can be right when no year is printed.
                        day.replace(year=day.year + 2),
                    ]
                )
                letter.deadline_answers.append(
                    {"date": wrong_day.isoformat(), "quote": quote}
                )
                cases["deadline with a wrong date"] += 1
                letter.dropped_deadline_count += 1
                continue
            letter.deadline_answers.append({"date": day.isoformat(), "quote": quote})
            if day < LETTER_DATE:
                cases["deadline before the letter"] += 1
                letter.dropped_deadline_count += 1
            elif index in known_facts:
                cases["deadline twice"] += 1
            else:
                cases["deadline on the day of the letter"] += day == LETTER_DATE
                cases["deadline kept"] += 1
                known_facts.add(index)
                letter.kept_deadlines.append((day, " ".join(quote.split())))
            continue
        day, words, date_words = (
            facts[0] if facts else (LETTER_DATE, ["Bitte"], ["02.11.2026"])
        )
        if case == "no day":
            answer = {"date": "2026-02-30", "quote": " ".join(words + date_words)}
        elif case == "other word":
            # The date is right, so only the text of the letter shows the error.
            answer = {
                "date": day.isoformat(),
                "quote": " ".join([*words, "sofort", *date_words]),
            }
        else:
            answer = {"date": "2090-01-01", "quote": " ".join([*words, "01.01.2090"])}
        cases["deadline invented"] += 1
        letter.dropped_deadline_count += 1
        letter.deadline_answers.append(dict(answer))


def _add_numbers(
    generator: random.Random, letter: InventedLetter, cases: Counter[str]
) -> None:
    # The first letter is different for each number, so no number holds another.
    numbers = [
        f"{first_letter}{generator.randint(1000, 9999)}/{generator.randint(100, 999)}"
        for first_letter in "ABCDEFGHIJKLM"[: generator.choice([0, 1, 2, 5, 13])]
    ]
    for number in numbers:
        letter.text += f"\nNummer: {_print_number(generator, number)};"

    known_numbers: set[tuple[str, str]] = set()
    for _ in range(generator.choice([0, 1, 4, 30])):
        kind = generator.choice(["aktenzeichen", "other"])
        number = generator.choice(numbers) if numbers else "Z1234/567"
        printed_number = _print_number(generator, number)
        change = generator.choice(["none", "none", "none", "shorter", "other digit"])
        if change == "shorter":
            printed_number = number[:-1]
        elif change == "other digit":
            printed_number = number[:-1] + str((int(number[-1]) + 1) % 10)
        letter.number_answers.append(
            {"kind": kind, "label": "Nummer", "value": printed_number}
        )
        if change == "none" and (kind, number) in known_numbers:
            cases["number twice"] += 1
        elif change != "none" or not numbers:
            cases["number invented"] += 1
            letter.dropped_number_count += 1
        elif len(known_numbers) == 10:
            cases["number after the tenth"] += 1
            letter.dropped_number_count += 1
        else:
            cases["number kept"] += 1
            known_numbers.add((kind, number))
            letter.kept_numbers.append((kind, printed_number))


async def test_random_letters_keep_exactly_the_facts_that_are_printed() -> None:
    allure.dynamic.story("RAG §8.1")
    generator = random.Random(221)  # noqa: S311  (test data, no secret)
    cases: Counter[str] = Counter()

    for letter_number in range(LETTER_COUNT):
        letter = InventedLetter()
        # The first letter is empty: no text and no answers.
        if letter_number > 0:
            _add_deadlines(generator, letter, cases)
            _add_numbers(generator, letter, cases)
        cases["empty letter"] += not letter.text

        result = await read_answer(
            build_letter_answer(
                extracted_text=letter.text,
                header={
                    "letter_date": LETTER_DATE.isoformat(),
                    "deadlines": letter.deadline_answers,
                    "reference_numbers": letter.number_answers,
                },
            )
        )

        kept_deadlines = [
            (deadline.date, deadline.quote) for deadline in result.header.deadlines
        ]
        kept_numbers = [
            (number.kind.value, number.value)
            for number in result.header.reference_numbers
        ]
        assert kept_deadlines == letter.kept_deadlines, letter_number
        assert kept_numbers == letter.kept_numbers, letter_number
        assert result.dropped_deadline_count == letter.dropped_deadline_count
        assert result.dropped_reference_number_count == letter.dropped_number_count
        assert result.is_unreadable == (not letter.text)

    # Without this, a rare case could be missing and nobody would see it.
    rare_cases = {name: count for name, count in cases.items() if count < 10}
    assert rare_cases == {}
    # Six cases of deadlines, four of numbers, and the empty letter.
    assert len(cases) == 11
