"""Compare the checks of an explanation with a simple model on random answers.

The generator knows which dates it printed and which sources it sent. So the
model needs no search in the letter.
"""

import random
from collections import Counter
from collections.abc import Sequence
from datetime import date, timedelta
from uuid import UUID

import allure

from tests.support.letter_step_answers import build_explanation_answer, read_explanation

pytestmark = [allure.feature("letters")]

EXPLANATION_COUNT = 1_500
LETTER_DATE = date(2026, 11, 2)
SPACES = [" ", "  ", "\n", "\u00a0"]
MONTH_NAMES = {10: "Oktober", 11: "November", 12: "Dezember", 1: "Januar"}
# From some days before the letter to three months after it, and two days that
# are a year later.
DAY_DISTANCES = [-3, -1, 0, 1, 14, 30, 60, 365, 380]

# A printed day, and whether the letter prints its year.
type PrintedDay = tuple[date, bool]


def _print_day(generator: random.Random, day: date, has_year: bool) -> str:
    space = generator.choice(SPACES)
    if generator.random() < 0.5:
        text = f"{day:%d.%m.}"
    else:
        text = f"{day.day}.{space}{MONTH_NAMES[day.month]}"
        if has_year:
            text += space
    return text + (str(day.year) if has_year else "")


def _is_proven(
    day: date, printed_days: Sequence[PrintedDay], letter_date: date | None
) -> bool:
    if letter_date is not None and day < letter_date:
        return False
    for printed_day, has_year in printed_days:
        if (printed_day.month, printed_day.day) != (day.month, day.day):
            continue
        if has_year and printed_day.year == day.year:
            return True
        # Without a year, the day is less than 12 months after the letter.
        if not has_year and (
            letter_date is None or day < letter_date.replace(year=letter_date.year + 1)
        ):
            return True
    return False


async def test_random_explanations_give_the_result_of_the_simple_model() -> None:
    allure.dynamic.story("RAG §8.1")
    generator = random.Random(228)  # noqa: S311  (test data, no secret)
    cases: Counter[str] = Counter()

    for explanation_number in range(EXPLANATION_COUNT):
        # The first one is empty: no date, no action, no source, no deadline.
        is_first = explanation_number == 0
        letter_date = generator.choice([LETTER_DATE, LETTER_DATE, None])
        printed_days = [
            (
                LETTER_DATE + timedelta(days=generator.choice(DAY_DISTANCES)),
                generator.random() < 0.6,
            )
            for _ in range(0 if is_first else generator.randint(0, 4))
        ]
        # The number makes each sentence different from all others.
        sentences = [
            f"({number}) Bitte bis {_print_day(generator, day, has_year)} schicken;"
            for number, (day, has_year) in enumerate(printed_days)
        ]
        letter_text = "\n".join(sentences)

        # The deadline: none, one of the letter, or one with another day.
        deadline: dict[str, object] | None = None
        expected_deadline: date | None = None
        if sentences and generator.random() < 0.7:
            index = generator.randrange(len(sentences))
            day = printed_days[index][0]
            if generator.random() < 0.3:
                day += timedelta(days=1)
            deadline = {
                "date": day.isoformat(),
                "quote": sentences[index].replace("\n", " "),
            }
            # Only its own quote proves a deadline, not the whole letter.
            if _is_proven(day, [printed_days[index]], letter_date):
                expected_deadline = day
        is_deadline_dropped = deadline is not None and expected_deadline is None

        # The actions, some without a text and some with a wrong date.
        actions: list[dict[str, object]] = []
        expected_dates: list[date | None] = []
        expected_dropped_count = 0
        action_limits = [0, 3, 3, 3, 26]
        for _ in range(0 if is_first else generator.choice(action_limits)):
            has_text = generator.random() < 0.85
            due_date: date | None = None
            if generator.random() < 0.7:
                due_date = LETTER_DATE + timedelta(
                    days=generator.choice(DAY_DISTANCES) + generator.choice([0, 0, 7])
                )
            actions.append(
                {
                    "action": "লিখুন" if has_text else generator.choice([None, " "]),
                    "needed_documents": [],
                    "due_date": due_date.isoformat() if due_date else None,
                }
            )
            if not has_text:
                cases["action without a text"] += 1
                continue
            if len(expected_dates) == 20:
                cases["action after the twentieth"] += 1
                expected_dates.append(None)
                continue
            if len(expected_dates) > 20:
                continue
            if due_date is None:
                cases["action without a date"] += 1
                expected_dates.append(None)
            elif _is_proven(due_date, printed_days, letter_date):
                cases["due date kept"] += 1
                expected_dates.append(due_date)
            else:
                cases["due date dropped"] += 1
                expected_dates.append(None)
                expected_dropped_count += 1
        has_too_many_actions = len(expected_dates) > 20

        # The sources: known ones, unknown ones and doubles in any order.
        sent_ids = [
            UUID(int=generator.getrandbits(128))
            for _ in range(0 if is_first else generator.choice([0, 1, 6]))
        ]
        known_ids = generator.sample(sent_ids, generator.randint(0, len(sent_ids)))
        unknown_ids = [
            str(UUID(int=generator.getrandbits(128)))
            for _ in range(0 if is_first else generator.choice([0, 0, 2]))
        ]
        named_ids = [
            generator.choice([str(known_id), str(known_id).upper()])
            for known_id in known_ids * generator.choice([1, 2])
        ] + unknown_ids
        generator.shuffle(named_ids)
        has_only_unknown_ids = bool(unknown_ids) and not known_ids

        confidence_level = generator.choice(["high", "medium", "low"])
        reasons = {
            "deadline dropped": is_deadline_dropped,
            "too many actions": has_too_many_actions,
            "only unknown sources": has_only_unknown_ids,
        }

        result = await read_explanation(
            build_explanation_answer(
                required_actions=actions,
                deadline=deadline,
                confidence_level=confidence_level,
                used_knowledge_ids=named_ids,
            ),
            letter_text,
            letter_date,
            sent_ids,
        )

        kept_deadline = result.deadline.date if result.deadline else None
        assert kept_deadline == expected_deadline, explanation_number
        assert result.is_deadline_dropped == is_deadline_dropped, explanation_number
        kept_dates = [action.due_date for action in result.required_actions]
        assert kept_dates == expected_dates[:20], explanation_number
        assert result.dropped_due_date_count == expected_dropped_count
        assert list(result.used_knowledge_ids) == [
            sent_id for sent_id in sent_ids if sent_id in known_ids
        ]
        expected_level = "low" if any(reasons.values()) else confidence_level
        assert result.confidence_level.value == expected_level, explanation_number

        cases["empty letter"] += not letter_text
        cases["deadline kept"] += expected_deadline is not None
        cases["no letter date"] += letter_date is None
        for name, is_true in reasons.items():
            # Each reason must also occur alone, or another one could hide it.
            cases[name] += is_true
            cases[f"{name}, alone"] += (
                is_true and sum(reasons.values()) == 1 and confidence_level != "low"
            )

    # Without this, a rare case could be missing and nobody would see it.
    assert {name: count for name, count in cases.items() if count < 30} == {}
    # Five cases of actions, three of the letter and three reasons twice.
    assert len(cases) == 14
