"""Unit tests: a letter claims no attachment that the preview does not have (T-465).

All sentences are invented. Some have the form that the real model wrote.
"""

import random
from collections import Counter
from typing import Any

import allure
import pytest

from app.features.replies.attachment_claims import (
    claims_attachment,
    count_preview_attachments,
)
from app.integrations.llm.answers import LlmAnswerProblem
from tests.support.german_letter_answers import read_german_letter
from tests.support.reply_step_answers import find_answer_problem

pytestmark = [allure.feature("replies")]

CHECK_STORY = "RAG §8.1"

PREVIEW_START = "উদ্দেশ্য: চিঠির উত্তর।\nবিষয়বস্তু: চিঠিতে নথি চাওয়া হয়েছে।\n"
PREVIEW_WITHOUT_ATTACHMENT = f"{PREVIEW_START}সংযুক্তি: নেই"

CLAIMS = [
    "Anbei erhalten Sie meine Unterlagen.",
    "Die Kopie meines Mietvertrags liegt bei.",
    "Die Nachweise liegen diesem Schreiben bei.",
    "Der Mietvertrag ist beigefügt.",
    "Der Mietvertrag ist beigefuegt.",
    "Die beigefügten Nachweise zeigen mein Einkommen.",
    "Ich habe die Kontoauszüge beigelegt.",
    "Beiliegend finden Sie den Nachweis.",
    "Anliegend übersende ich den Fragebogen.",
    "In der Anlage finden Sie den Mietvertrag.",
    "Den Nachweis erhalten Sie als Anlage.",
    "Den Nachweis finden Sie im Anhang.",
    "Siehe Anlage.",
    "Anlagen: Mietvertrag",
    "Ich füge die Kontoauszüge bei.",
    "Diesem Schreiben füge ich eine Kopie bei, damit Sie alles prüfen können.",
    "Ich hänge die Kopie an.",
    "Hiermit sende ich Ihnen die Unterlagen.",
    "Die Unterlagen sende ich Ihnen mit diesem Schreiben zu.",
    "Mit diesem Schreiben reiche ich die von Ihnen erbetenen Unterlagen sowie die "
    "ausgefüllte Erklärung ein.",
    "Ich schicke Ihnen den Nachweis über meine Miete.",
    "Ich übermittle Ihnen die Bescheinigung meiner Krankenkasse.",
    "Ich lege Ihnen meinen Ausweis vor.",
    "Mit diesem Schreiben erhalten Sie die Kontoauszüge.",
    "Ich sende Ihnen den unterschriebenen Antrag.",
    "Die Erklärung ist ausgefüllt, unterschrieben und beigefügt.",
    # A claim in the second sentence, also behind a date.
    "Ihr Schreiben ist vom 21.12.2026. Anbei sende ich den Vertrag.",
    # The authority stands in the same sentence as the claim.
    "Sie haben mich um den Vertrag gebeten, er ist beigefügt.",
    "Sie bitten mich, den Vertrag einzureichen, und ich füge ihn bei.",
    "Zu Ihrem Schreiben liegt der Vertrag bei.",
    "Aus dem beigefügten Nachweis sehen Sie mein Einkommen.",
    # A paper that is refused hides no other paper.
    "Ein Foto habe ich nicht, der Vertrag ist beigefügt.",
    # A short word can end a sentence, so "later" does not reach the next one.
    "Die Verdienstbescheinigung sende ich Ihnen später zu. Ich reiche die "
    "Bescheinigung ein.",
    "Den Ausweis hole ich morgen ab. Ich sende Ihnen eine Kopie.",
    "Wenn etwas fehlt, rufen Sie mich an! Ich sende Ihnen den Vertrag.",
    "Später ziehe ich um. Ich sende Ihnen den Vertrag.",
]

NO_CLAIMS = [
    # The letter repeats what the authority wants.
    "Sie bitten mich, den Nachweis beizufügen.",
    "Sie bitten mich, die Kontoauszüge bis zum 11.01.2027 einzureichen.",
    "Sie fordern mich auf, eine Kopie als Anlage zu senden.",
    "In Ihrem Schreiben bitten Sie mich, den Fragebogen beigefügt zu senden.",
    # What came with the letter of the authority.
    "Ich habe Ihren beigefügten Fragebogen erhalten.",
    "Sie haben Ihrem Schreiben ein Formular beigefügt.",
    "Das Formular in der Anlage Ihres Schreibens habe ich gelesen.",
    "Ihrem Schreiben liegt ein Fragebogen bei.",
    "Das Formular, das Sie Ihrem Schreiben beigefügt haben, habe ich gelesen.",
    "Das Ihrem Schreiben vom 21.12.2026 beigefügte Formular habe ich gelesen.",
    "Das von Ihnen beigefügte Formular habe ich gelesen.",
    # A document follows later.
    "Den Nachweis reiche ich nach.",
    "Die Kontoauszüge sende ich Ihnen später.",
    "Die Bescheinigung schicke ich Ihnen, sobald ich sie habe.",
    "Ich werde Ihnen den Mietvertrag senden.",
    "Ich sende Ihnen die Unterlagen bis zum 11.01.2027.",
    # Nothing is enclosed.
    "Diesem Schreiben ist kein Nachweis beigefügt.",
    "Die Unterlagen sind nicht beigefügt.",
    "Ich füge keine Unterlagen bei.",
    "Ich sende Ihnen heute keine Unterlagen.",
    # Sent before, or no paper at all.
    "Den Mietvertrag habe ich am 02.12.2026 übersandt.",
    "Ich sende Ihnen diese Antwort auf Ihr Schreiben.",
    "Hiermit reiche ich Widerspruch gegen Ihren Bescheid ein.",
    "Gegen Ihren Bescheid vom 14.12.2026 lege ich Widerspruch ein.",
    "Zu Ihrem Fragebogen sende ich Ihnen folgende Angaben.",
    "Bitte teilen Sie mir mit, wohin ich die Unterlagen sende.",
    # The same words with another meaning.
    "Meine Miete liegt bei 450 €.",
    "Die Verantwortung liegt bei mir.",
    "Die Fragen in der Anlage KdU habe ich gelesen.",
    "Ich habe Ihre Mahnung vom 21.12.2026 erhalten.",
    "Bitte bestätigen Sie mir den Eingang dieses Schreibens.",
    "Bitte senden Sie mir eine Kopie des Bescheids.",
    # The dot of a short form or of a date ends no sentence.
    "Später, z. B. im Januar, sende ich Ihnen den Vertrag.",
    "Sobald ich die Nr. habe, sende ich Ihnen den Vertrag.",
    "Später, in ca. 3 Wochen, sende ich Ihnen den Vertrag.",
    "Bis zum 11. Januar sende ich Ihnen den Vertrag.",
    "Den Vertrag sende ich Ihnen später zu.",
]


@pytest.mark.parametrize("sentence", CLAIMS)
def test_claim_of_an_attachment_is_found(sentence: str) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert claims_attachment(sentence) is True


@pytest.mark.parametrize("sentence", NO_CLAIMS)
def test_sentence_without_an_attachment_is_no_claim(sentence: str) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert claims_attachment(sentence) is False


@pytest.mark.parametrize(
    ("subject", "is_claim"),
    [
        ("Einreichung der angeforderten Unterlagen", True),
        ("Ihr Schreiben vom 21.12.2026 – Übersendung des Mietvertrags", True),
        ("Unterlagen zu meinem Antrag", False),
        ("Ihre Aufforderung zur Einreichung von Unterlagen", False),
        ("Widerspruch gegen Ihren Bescheid vom 14.12.2026", False),
        ("Rückmeldung zu Ihrem Fragebogen", False),
    ],
)
def test_subject_can_claim_an_attachment_with_a_noun(
    subject: str, *, is_claim: bool
) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert claims_attachment(subject, is_subject=True) is is_claim


def test_noun_of_sending_counts_only_in_the_subject() -> None:
    allure.dynamic.story(CHECK_STORY)

    assert claims_attachment("Einreichung der Unterlagen") is False


@pytest.mark.parametrize(
    ("attachment_section", "expected_count"),
    [
        ("", 0),
        ("সংযুক্তি: নেই", 0),
        ("সংযুক্তি: নেই।", 0),
        ("**সংযুক্তি:** নেই", 0),
        ("সংযুক্তি:\n- নেই", 0),
        ("সংযুক্তি:", 0),
        ("সংযুক্তি:\n", 0),
        ("সংযুক্তি: কোনো সংযুক্তি নেই", 0),
        ("সংযুক্তি: এখনও কিছু নেই", 0),
        ("সংযুক্তি: ভাড়ার চুক্তি (Mietvertrag)", 1),
        ("সংযুক্তি:\n- ভাড়ার চুক্তি\n- বেতনের কাগজ", 2),
        ("সংযুক্তি: ভাড়ার চুক্তি, বেতনের কাগজ এবং পাসপোর্ট", 3),
        ("সংযুক্তি: ১,২০০ € এর রসিদ", 1),
        # A document whose name says that something is missing is a document.
        ("সংযুক্তি: আয় নেই এমন প্রমাণপত্র", 1),
    ],
)
def test_attachments_of_the_preview_are_counted(
    attachment_section: str, expected_count: int
) -> None:
    allure.dynamic.story(CHECK_STORY)

    assert count_preview_attachments(PREVIEW_START + attachment_section) == (
        expected_count
    )


def test_text_below_another_heading_is_no_attachment() -> None:
    allure.dynamic.story(CHECK_STORY)

    preview = "সংযুক্তি: নেই\nউদ্দেশ্য: উত্তর\nবিষয়বস্তু:\n- এক\n- দুই"

    assert count_preview_attachments(preview) == 0


async def _find_problem(
    reply_preview: str, attachments: list[str], **values: object
) -> LlmAnswerProblem | None:
    # `Any`: the helper has parameters of its own types.
    all_values: dict[str, Any] = {"attachments": attachments, **values}
    return await find_answer_problem(
        read_german_letter(reply_preview=reply_preview, **all_values)
    )


@pytest.mark.parametrize(
    ("known_documents", "attachments", "is_refused"),
    [
        ([], [], False),
        ([], ["Mietvertrag"], True),
        (["ভাড়ার চুক্তি"], ["Mietvertrag"], False),
        (["ভাড়ার চুক্তি"], [], False),
        (["ভাড়ার চুক্তি"], ["Mietvertrag", "Ausweis"], True),
        # An attachment without a visible text is dropped before the check.
        (["ভাড়ার চুক্তি"], ["Mietvertrag", " "], False),
    ],
)
async def test_letter_never_has_more_attachments_than_the_preview(
    known_documents: list[str], attachments: list[str], *, is_refused: bool
) -> None:
    allure.dynamic.story(CHECK_STORY)
    lines = "".join(f"\n- {document}" for document in known_documents) or " নেই"

    problem = await _find_problem(
        f"{PREVIEW_START}সংযুক্তি:{lines}",
        attachments,
        body_paragraphs=["Ich habe Ihr Schreiben erhalten."],
    )

    assert problem == (LlmAnswerProblem.INVENTED_ATTACHMENT if is_refused else None)


@pytest.mark.parametrize(
    "values",
    [
        {"subject": "Einreichung der Unterlagen"},
        {"body_paragraphs": ["Guter Satz.", "Der Vertrag ist beigefügt."]},
        {"body_paragraphs": ["Guter Satz.\nDer Vertrag ist beigefügt."]},
        # An invisible sign inside the word hides nothing.
        {"body_paragraphs": ["Der Vertrag ist beige\u00adfügt."]},
    ],
    ids=["subject", "second_paragraph", "second_line", "invisible_sign"],
)
async def test_claim_is_refused_only_without_a_known_attachment(
    values: dict[str, object],
) -> None:
    allure.dynamic.story(CHECK_STORY)
    texts = {"body_paragraphs": ["Guter Satz."], **values}

    without_document = await _find_problem(PREVIEW_WITHOUT_ATTACHMENT, [], **texts)
    with_document = await _find_problem(f"{PREVIEW_START}সংযুক্তি: ভাড়ার চুক্তি", [], **texts)

    assert without_document == LlmAnswerProblem.INVENTED_ATTACHMENT
    assert with_document is None


async def test_random_letters_are_refused_like_in_a_simple_model() -> None:
    allure.dynamic.story(CHECK_STORY)
    outcomes: Counter[str] = Counter()

    for seed in range(400):
        generator = random.Random(seed)  # noqa: S311  (no secret)
        known_count = generator.choice([0, 0, 1, 2, 3])
        attachment_count = generator.choice([0, 0, 0, 1, 2, 3])
        claims = generator.sample(CLAIMS, generator.choice([0, 0, 1, 2]))
        sentences = claims + generator.sample(NO_CLAIMS, generator.randint(1, 4))
        generator.shuffle(sentences)
        paragraph_length = generator.randint(1, len(sentences))
        paragraphs = [
            " ".join(sentences[start : start + paragraph_length])
            for start in range(0, len(sentences), paragraph_length)
        ]
        lines = "".join(f"\n- নথি {number}" for number in range(known_count))

        problem = await _find_problem(
            f"{PREVIEW_START}সংযুক্তি:{lines or ' নেই'}",
            [f"Dokument {'ABC'[number]}" for number in range(attachment_count)],
            subject="Ihr Schreiben",
            body_paragraphs=paragraphs,
            letter_text="11.01.2027 21.12.2026 02.12.2026 14.12.2026 450 €",
        )

        # The simple model: count the documents, and with none allow no claim.
        is_refused = attachment_count > known_count or (known_count == 0 and claims)
        expected = LlmAnswerProblem.INVENTED_ATTACHMENT if is_refused else None
        assert problem == expected, (seed, paragraphs)
        outcomes["refused" if is_refused else "accepted"] += 1
        outcomes["claim only"] += bool(claims) and attachment_count == known_count == 0

    # Each case really occurs.
    assert min(outcomes[name] for name in ("refused", "accepted", "claim only")) >= 25
