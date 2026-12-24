"""Unit tests: where a German sentence starts (RAG §5.1). Invented sentences."""

import allure
import pytest

from app.features.knowledge.german_sentences import find_sentence_starts

pytestmark = [allure.feature("knowledge")]

SENTENCE_STORY = "RAG §5.1"


def _split(text: str) -> list[str]:
    borders = [0, *find_sentence_starts(text), len(text)]
    return [
        text[start:end].strip()
        for start, end in zip(borders, borders[1:], strict=False)
    ]


@pytest.mark.parametrize(
    "sentences",
    [
        ["Das gilt.", "Der Antrag ist kurz."],
        ["Gilt das?", "Ja!", "Es gilt."],
        ["Er sagt: „Ja.“", "Dann geht er."],
        ["Das gilt (siehe oben).", "Danach nicht."],
        ["Das gilt.", "„Nein“ sagt er."],
        ["Das gilt.", "§ 5 bleibt."],
        ["Das gilt.", "3 Monate reichen."],
        ["Das gilt bis 2026.", "Danach nicht."],
        ["Es sind 1.200.", "Danach mehr."],
        ["Es sind 12,50.", "Danach mehr."],
        ["Es sind 65%.", "Danach mehr."],
        ["Seit dem 01.01.2026.", "Danach nicht."],
        # A new line is a border too.
        ["Mo: 8 Uhr", "Di: 9 Uhr"],
    ],
)
def test_sentence_starts_after_the_end_of_another(sentences: list[str]) -> None:
    allure.dynamic.story(SENTENCE_STORY)

    separator = "\n" if "Uhr" in sentences[0] else " "

    assert _split(separator.join(sentences)) == sentences


@pytest.mark.parametrize(
    "sentence",
    [
        "Nach § 10 Abs. 1 Nr. 2 gilt Art. 6 des Gesetzes.",
        "Das sind z. B. Kinder, d. h. Personen unter 18.",
        "Das sind z.B. Kinder, u.a. Enkel.",
        "Miete bzw. Pacht, ggf. Zinsen und evtl. Kosten.",
        "Bis zum 18. Geburtstag, am 1. Januar und am 24.12. Danach.",
        "Der 3. Abschnitt und Teil II. Abschnitt 2.",
        "Frau Dr. Muster, Tel. 0800 und Str. 5.",
        "Das gilt (vgl. Anlage) weiter.",
        "Er kam. dann ging er.",
        "Und so weiter ... – Ende.",
        "Eine Frist von Dez. 2026 an.",
        "Punkt . Danach.",
        "Ohne Ende",
        "",
    ],
)
def test_sentence_does_not_end_when_it_is_not_sure(sentence: str) -> None:
    allure.dynamic.story(SENTENCE_STORY)

    assert find_sentence_starts(sentence) == []


def test_sentence_starts_are_positions_in_their_order() -> None:
    allure.dynamic.story(SENTENCE_STORY)

    text = "Eins gilt.  Zwei gilt.\n\nDrei gilt."

    assert [text[start:][:4] for start in find_sentence_starts(text)] == [
        "Zwei",
        "Drei",
    ]


def test_sentence_starts_of_a_hostile_text_are_found_quickly() -> None:
    allure.dynamic.story("SECURITY §10")

    # Signs without spaces would make a careless pattern very slow.
    assert find_sentence_starts('."' * 500_000) == []
    assert find_sentence_starts("a" * 1_000_000) == []
