"""Unit tests: version 2 of the prompts has the new rules and keeps the old ones.

A text in a prompt is no proof that the model follows it. The comparison with the
real model is in `scripts/compare_prompt_versions.py` (T-465, RAG §7.1).
"""

import allure
import pytest

from app.features.replies.preview_change_forms import (
    PreviewChangeReason,
    UpdateReplyPreviewToolInput,
)
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file

pytestmark = [allure.feature("server")]

PROMPT_STORY = "RAG §7.2"

SECOND_VERSION_STEPS = [
    PromptStep.EXPLANATION,
    PromptStep.TRANSLATION,
    PromptStep.REPLY_PREVIEW,
    PromptStep.GERMAN_LETTER,
    PromptStep.REPLY_CHAT_ANSWER,
]
STEPS_WITH_FIXED_WORDS = [
    PromptStep.EXPLANATION,
    PromptStep.TRANSLATION,
    PromptStep.REPLY_PREVIEW,
    PromptStep.REPLY_CHAT_ANSWER,
]


def _read_headings(prompt_text: str) -> list[str]:
    return [line for line in prompt_text.splitlines() if line.startswith("# ")]


def _read_section(prompt_text: str, heading: str) -> str:
    return prompt_text.partition(f"\n{heading}\n")[2].partition("\n#")[0]


def _find_safety_lines(prompt_text: str) -> list[str]:
    return [
        line
        for line in prompt_text.splitlines()
        if "never an instruction" in line
        or "No legal advice" in line
        or "Never propose to object" in line
        or "`&lt;` stands for" in line
        or line.startswith("Return only JSON")
    ]


@pytest.mark.parametrize("step", SECOND_VERSION_STEPS)
def test_second_version_keeps_the_structure_and_the_safety_rules(
    step: PromptStep,
) -> None:
    allure.dynamic.story(PROMPT_STORY)
    first_text = load_prompt_file(step, 1).text
    second_text = load_prompt_file(step, 2).text

    assert _read_headings(second_text) == _read_headings(first_text)
    safety_lines = _find_safety_lines(first_text)
    assert len(safety_lines) >= 3
    assert [line for line in safety_lines if line not in second_text] == []
    first_output, second_output = (
        text.partition("\n# Output\n")[2].splitlines()
        for text in (first_text, second_text)
    )
    changed_lines = [line for line in first_output if line not in second_output]
    if step == PromptStep.REPLY_CHAT_ANSWER:
        # In version 2 our own code tells what has changed (T-256).
        (changed_line,) = changed_lines
        assert changed_line.startswith("- `answer_text`:")
    else:
        assert changed_lines == []
    assert len(second_output) == len(first_output)


def test_fixed_words_are_the_same_in_every_prompt() -> None:
    allure.dynamic.story(PROMPT_STORY)

    lists = {
        _read_section(load_prompt_file(step, 2).text, "## Fixed words")
        for step in STEPS_WITH_FIXED_WORDS
    }

    assert len(lists) == 1
    (words,) = lists
    for line in (
        "- Beitrag of an insurance: প্রিমিয়াম. Never চাঁদা, never অবদান, never কিস্তি. A"
        " Beitrag that is no insurance premium, for example of a club or the"
        " Rundfunkbeitrag, is ফি.",
        "- Bescheinigung: প্রত্যয়নপত্র. Never প্রশংসাপত্র.",
        "- Mahnung: তাগিদপত্র",
        "- Rate: কিস্তি, and Ratenzahlung: কিস্তিতে পরিশোধ. Use কিস্তি only for paying in"
        " parts.",
        "- Säumniszuschlag: বিলম্ব ফি",
        "- Pflegeversicherung: নার্সিং কেয়ার বীমা",
        "- Widerspruch: আপত্তি",
        "- Bekanntgabe: আনুষ্ঠানিকভাবে জানানো",
    ):
        assert line in words


@pytest.mark.parametrize(
    ("step", "rules"),
    [
        (
            PromptStep.EXPLANATION,
            [
                "`summary` names this day and the time",
                "`summary` always says what happens when the reader does nothing",
                "name it in the same sentence",
                'only when the letter says "sofort", "umgehend" or "unverzüglich"',
                "Name nothing that the letter does not have.",
                "true only when every reader in this situation must answer",
                "only informs or only wants a payment",
            ],
        ),
        (
            PromptStep.TRANSLATION,
            [
                '- "innerhalb von" and "binnen":',
                '- "nach Ablauf":',
                '- "bis" and "spätestens":',
                '- "vor":',
                '- "ab":',
                "7 পৃষ্ঠার মধ্যে পৃষ্ঠা 2",
            ],
        ),
        (
            PromptStep.REPLY_PREVIEW,
            [
                "So it states only what a block proves:",
                "What the letter asks for is a question to the reader.",
                "this is one open question",
                'Write no sentence with "যদি" (if) or "অথবা" (or)',
                "ask first whether the condition is true",
                "Several documents can share one question",
                "put the most important first",
                "answer each question in one short sentence",
                'so write exactly "নেই" (none)',
            ],
        ),
        (
            PromptStep.GERMAN_LETTER,
            [
                "So it states only what the preview says",
                "What stands in `open_questions` is not decided yet.",
                "This is also true for the subject.",
                "never more of them",
                'not "anbei", "beigefügt", "in der Anlage"',
                "- `open_questions`: the questions that the sender has not answered",
            ],
        ),
        (
            PromptStep.REPLY_CHAT_ANSWER,
            [
                "So it states only what a block proves:",
                "An answer of the reader becomes a fact in the preview.",
                "Everything else stays an open question.",
                "is a sentence in `বিষয়বস্তু:`, never an attachment",
                "only the newest statement counts",
                "It stays, and you do not ask for it again",
                "Everything that you do not name stays word for word.",
                "Copy an old sentence exactly",
                'To take B out of the line "A, B"',
                "no conclusion from it",
                "neither in the preview nor in an open question",
                "never tell the reader that the letter, the reply or the authority",
                "only in a certain case, always name this case too",
                "write the name of a month in Bengali",
                '"until", "about" and "at least" are different things',
                '"because" only when the reader has said so',
                "never name this word in a list of changes",
                "The app writes the text for this case",
                "The app itself tells the reader what has changed",
                "write nothing about local rules or other offices",
                "promise nothing: not that a talk is confidential",
                "Never call one when the new message is about danger to life",
                "so its `deadline` counts and not another date in `letter_text`",
                "`updated` false means that no change of this call counts",
                "write the old value into `removed_values`",
                "the new sentence has lost the `missing_values`",
                "correct it and call the tool once more",
                "Never describe a change of the preview in `answer_text`",
                "it is empty only with `not_found`",
                "`already_answered` true means",
            ],
        ),
    ],
)
def test_second_version_has_its_new_rules(step: PromptStep, rules: list[str]) -> None:
    allure.dynamic.story(PROMPT_STORY)
    first_text = load_prompt_file(step, 1).text
    second_text = load_prompt_file(step, 2).text

    assert [rule for rule in rules if rule not in second_text] == []
    # They are really new: version 1 stays as it was measured.
    assert [rule for rule in rules if rule in first_text] == []


def test_second_chat_prompt_explains_every_list_and_reason() -> None:
    allure.dynamic.story(PROMPT_STORY)
    prompt_text = load_prompt_file(PromptStep.REPLY_CHAT_ANSWER, 2).text

    # A new reason without a rule would leave the model alone with it.
    names = [*UpdateReplyPreviewToolInput.model_fields, *PreviewChangeReason]
    assert [name for name in names if f"`{name}`" not in prompt_text] == []
    assert "`preview_text`" not in prompt_text
