"""Compare the checks of a translation with a simple model on random answers.

The generator knows which number it printed and how many letters each segment
has. So the model needs no search in a text and no test of a letter.
"""

import random
from collections import Counter
from dataclasses import dataclass, field

import allure

from app.integrations.llm.answers import LlmAnswerInvalidError
from tests.support.letter_step_answers import build_segment, read_translation

pytestmark = [allure.feature("letters")]

TRANSLATION_COUNT = 1_500
SPACES = [" ", "  ", "\n", "\u00a0"]
# One Bengali letter each, some with a vowel sign or a joiner.
BENGALI_PIECES = ["ক", "কি", "ক্\u200c", "র\u200d", "ঠা"]
SEGMENT_KINDS = [
    "bengali",
    "bengali",
    "german",
    "german",
    "space",
    "empty",
    "number right",
    "number right",
    "number with a wrong mark",
    "number without a mark",
]


@dataclass
class ExpectedTranslation:
    """What the checks must give for one random answer."""

    paragraphs: list[list[tuple[str, bool]]] = field(default_factory=list)
    has_invented_number: bool = False
    bengali_letter_count: int = 0
    other_letter_count: int = 0

    def find_problem(self) -> str | None:
        """Name the first problem, or `None` for a good translation."""
        if self.has_invented_number:
            return "invented_value"
        if not self.paragraphs:
            return "missing_text"
        letter_count = self.bengali_letter_count + self.other_letter_count
        if letter_count == 0 or self.bengali_letter_count / letter_count < 0.2:
            return "not_bengali"
        return None


def _print_number(generator: random.Random, number: str) -> str:
    # No space before the last sign (known limit, MEMORY D-334).
    return (
        "".join(
            sign + (generator.choice(SPACES) if generator.random() < 0.2 else "")
            for sign in number[:-2]
        )
        + number[-2:]
    )


def _add_segment(
    generator: random.Random,
    kind: str,
    numbers: list[str],
    expected: ExpectedTranslation,
) -> tuple[dict[str, object], tuple[str, bool] | None, bool]:
    # Gives the segment of the answer, what stays of it, and if one can see it.
    if kind == "bengali":
        piece_count = generator.randint(1, 6)
        text = "".join(generator.choices(BENGALI_PIECES, k=piece_count)) + " "
        expected.bengali_letter_count += piece_count
        return build_segment(text), (text, False), True
    if kind == "german":
        letter_count = generator.randint(1, 12)
        text = "a" * letter_count + generator.choice(["", " ", ". 12 "])
        expected.other_letter_count += letter_count
        return build_segment(text), (text, False), True
    if kind == "space":
        text = generator.choice(SPACES)
        return build_segment(text), (text, False), False
    if kind == "empty" or not numbers:
        return build_segment(""), None, False

    # Every number has exactly one letter.
    number = generator.choice(numbers)
    text = _print_number(generator, number)
    if kind == "number right":
        return build_segment(text, _print_number(generator, number)), (text, True), True
    expected.other_letter_count += 1
    if kind == "number with a wrong mark":
        return build_segment(f"{text}.", number), (f"{text}.", False), True
    return build_segment(text), (text, False), True


async def test_random_translations_give_the_result_of_the_simple_model() -> None:
    allure.dynamic.story("RAG §8.1")
    generator = random.Random(406)  # noqa: S311  (test data, no secret)
    cases: Counter[str] = Counter()

    for translation_number in range(TRANSLATION_COUNT):
        # The first one is empty: no letter, no paragraph.
        is_first = translation_number == 0
        numbers = [
            f"{first_letter}{generator.randint(1000, 9999)}/{generator.randint(10, 99)}"
            for first_letter in "BCDEF"[: generator.choice([0, 1, 5])]
        ]
        letter_text = "\n".join(
            f"Nummer: {_print_number(generator, number)};" for number in numbers
        )
        expected = ExpectedTranslation()
        answer_paragraphs: list[list[dict[str, object]]] = []
        for _ in range(0 if is_first else generator.randint(0, 4)):
            answer_segments: list[dict[str, object]] = []
            kept_segments: list[tuple[str, bool]] = []
            is_visible_paragraph = False
            letters_before = (
                expected.bengali_letter_count,
                expected.other_letter_count,
            )
            for _ in range(generator.randint(0, 5)):
                kind = generator.choice(SEGMENT_KINDS)
                cases[kind] += 1
                segment, kept_segment, is_visible = _add_segment(
                    generator, kind, numbers, expected
                )
                if generator.random() < 0.02:
                    # No printed number starts with this letter.
                    segment["reference_value"] = "Z1234/56"
                    expected.has_invented_number = True
                answer_segments.append(segment)
                kept_segments += [kept_segment] if kept_segment else []
                is_visible_paragraph |= is_visible
            answer_paragraphs.append(answer_segments)
            if is_visible_paragraph:
                expected.paragraphs.append(kept_segments)
            else:
                # A paragraph without anything to see has no letters.
                assert letters_before == (
                    expected.bengali_letter_count,
                    expected.other_letter_count,
                )
                cases["paragraph dropped"] += 1

        problem = None
        try:
            result = await read_translation(answer_paragraphs, letter_text)
        except LlmAnswerInvalidError as error:
            problem = error.problem.value

        assert problem == expected.find_problem(), translation_number
        cases[problem or "translation kept"] += 1
        if problem is None:
            assert [
                [
                    (segment.text, segment.reference_value is not None)
                    for segment in paragraph.segments
                ]
                for paragraph in result.paragraphs
            ] == expected.paragraphs, translation_number

    # Without this, a rare case could be missing and nobody would see it.
    assert {name: count for name, count in cases.items() if count < 50} == {}
    # Seven kinds of segments, the dropped paragraph and four results.
    assert len(cases) == 12
