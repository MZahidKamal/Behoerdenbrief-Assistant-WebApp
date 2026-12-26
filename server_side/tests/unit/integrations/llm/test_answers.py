"""Unit tests for the form check of a model answer (RAG §8.1)."""

import json

import allure
import pytest
from pydantic import Field

from app.integrations.llm.answers import (
    MAX_ANSWER_CHARACTERS,
    LlmAnswer,
    LlmAnswerInvalidError,
    LlmAnswerProblem,
    build_answer_json_schema,
    parse_llm_answer,
    restore_answer_brackets,
)
from app.integrations.llm.base import LlmAnswerEndReason, LlmResult, LlmToolCall

pytestmark = [allure.feature("server")]

ANSWER_STORY = "RAG §8.1"

MARKED_WORD = "Geheimwort"


class InnerAnswer(LlmAnswer):
    """The inner part."""

    title: str = Field(description="An invented title.")


class ExampleAnswer(LlmAnswer):
    """The example form."""

    text: str = Field(description="An invented text.")
    inner: InnerAnswer = Field(description="The part inside.")
    items: list[InnerAnswer] = Field(default_factory=list, description="More parts.")
    note: str | None = Field(default=None, description="A note, or null.")


VALID_TEXT = '{"text": "a", "inner": {"title": "b"}}'


def _parse(
    answer_text: str, end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE
) -> ExampleAnswer:
    tool_calls = (
        (LlmToolCall(call_id="1", tool_name="invented", tool_input={}),)
        if end_reason == LlmAnswerEndReason.TOOL_CALLS_REQUESTED
        else ()
    )
    llm_result = LlmResult(
        text=answer_text,
        input_tokens=1,
        output_tokens=1,
        end_reason=end_reason,
        tool_calls=tool_calls,
    )
    return parse_llm_answer(llm_result, ExampleAnswer)


def _find_problem(
    answer_text: str, end_reason: LlmAnswerEndReason = LlmAnswerEndReason.COMPLETE
) -> LlmAnswerProblem | None:
    try:
        _parse(answer_text, end_reason)
    except LlmAnswerInvalidError as error:
        return error.problem
    return None


def test_parse_answer_returns_the_fields_and_ignores_unknown_ones() -> None:
    allure.dynamic.story(ANSWER_STORY)

    answer = _parse('{"text": "a", "inner": {"title": "b"}, "unknown": 1}')

    assert (answer.text, answer.inner.title) == ("a", "b")
    assert (answer.items, answer.note) == ([], None)


@pytest.mark.parametrize(
    "end_reason",
    [
        LlmAnswerEndReason.OUTPUT_LIMIT_REACHED,
        LlmAnswerEndReason.REFUSED,
        LlmAnswerEndReason.TOOL_CALLS_REQUESTED,
    ],
)
def test_parse_answer_refuses_valid_json_when_the_answer_is_not_complete(
    end_reason: LlmAnswerEndReason,
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    assert _find_problem(VALID_TEXT, end_reason) == LlmAnswerProblem.NOT_COMPLETE


@pytest.mark.parametrize(
    "answer_text",
    [
        f"```json\n{VALID_TEXT}\n```",
        f"```\n{VALID_TEXT}\n```",
        f"  ```JSON  \r\n{VALID_TEXT}```\n",
    ],
    ids=["json_fence", "plain_fence", "fence_with_spaces"],
)
def test_parse_answer_accepts_a_code_fence_around_the_whole_json(
    answer_text: str,
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    assert _parse(answer_text).text == "a"


@pytest.mark.parametrize(
    "answer_text",
    [
        f"Here it is: {VALID_TEXT}",
        f"{VALID_TEXT} Done.",
        f"Here it is:\n```json\n{VALID_TEXT}\n```",
        f"```json\n{VALID_TEXT}\n```\nDone.",
        f"```python\n{VALID_TEXT}\n```",
        f"```json {VALID_TEXT}```",
        "``````",
        "```",
        "",
        VALID_TEXT[:-1],
        '{"text": NaN, "inner": {"title": "b"}}',
        '{"text": "a", "inner": {"title": "b"}, "unknown": Infinity}',
        '{"text": "a", "text": "c", "inner": {"title": "b"}}',
        '{"text": "a", "inner": {"title": "b", "title": "b"}}',
        "9" * 5000,
    ],
    ids=[
        "text_before",
        "text_after",
        "text_before_fence",
        "text_after_fence",
        "fence_of_another_language",
        "fence_on_one_line",
        "empty_fence",
        "half_fence",
        "empty_text",
        "cut_json",
        "not_a_number",
        "infinity",
        "name_twice",
        "inner_name_twice",
        "huge_number",
    ],
)
def test_parse_answer_refuses_a_text_that_is_not_exactly_one_json(
    answer_text: str,
) -> None:
    allure.dynamic.story(ANSWER_STORY)

    assert _find_problem(answer_text) == LlmAnswerProblem.NOT_JSON


@pytest.mark.parametrize(
    "answer_text",
    [
        "[]",
        "null",
        '"text"',
        '{"inner": {"title": "b"}}',
        '{"text": null, "inner": {"title": "b"}}',
        '{"text": 123, "inner": {"title": "b"}}',
        '{"text": true, "inner": {"title": "b"}}',
        '{"text": "a", "inner": null}',
        '{"text": "a", "inner": "b"}',
        '{"text": "a", "inner": {"title": "b"}, "items": {}}',
        '{"text": "a", "inner": {"title": "b"}, "items": [{"title": 1}]}',
    ],
    ids=[
        "list",
        "null",
        "only_text",
        "missing_field",
        "null_field",
        "number_as_text",
        "boolean_as_text",
        "null_object",
        "text_as_object",
        "object_as_list",
        "number_in_list",
    ],
)
def test_parse_answer_refuses_a_wrong_form(answer_text: str) -> None:
    allure.dynamic.story(ANSWER_STORY)

    assert _find_problem(answer_text) == LlmAnswerProblem.WRONG_FORM


def test_parse_answer_accepts_the_longest_answer_and_no_longer_one() -> None:
    allure.dynamic.story(ANSWER_STORY)
    longest_text = VALID_TEXT.ljust(MAX_ANSWER_CHARACTERS)

    assert _find_problem(longest_text) is None
    assert _find_problem(longest_text + " ") == LlmAnswerProblem.TOO_LONG


def test_parse_answer_refuses_very_long_or_very_deep_answers() -> None:
    allure.dynamic.story(ANSWER_STORY)

    problems = [
        _find_problem("[" * MAX_ANSWER_CHARACTERS),
        _find_problem('{"text":' * 100_000),
        _find_problem("[" * 400_000 + "]" * 400_000),
        _find_problem("x" * 10_000_000),
        _find_problem("```json\n" + " " * 900_000 + "x"),
    ]

    assert problems == [
        LlmAnswerProblem.NOT_JSON,
        LlmAnswerProblem.NOT_JSON,
        LlmAnswerProblem.NOT_JSON,
        LlmAnswerProblem.TOO_LONG,
        LlmAnswerProblem.NOT_JSON,
    ]


def test_parse_answer_refuses_json_that_is_deep_but_still_readable() -> None:
    allure.dynamic.story(ANSWER_STORY)

    # Every depth ends with our own error, never with a `RecursionError`.
    for depth in (10, 200, 900, 2_000, 20_000):
        answer_text = '{"text": ' + "[" * depth + "]" * depth + "}"
        assert _find_problem(answer_text) in {
            LlmAnswerProblem.NOT_JSON,
            LlmAnswerProblem.WRONG_FORM,
        }


def test_parse_answer_cleans_every_text_before_the_check() -> None:
    allure.dynamic.story(ANSWER_STORY)
    # A page break joins no words. A half of a character and a control
    # character vanish, and a whole character of two codes stays.
    text = "one\x0ctwo\r\nthree\x00\ud800 \U0001f600\ttab\x85end\u2028last"

    answer = _parse(
        json.dumps({"text": text, "inner": {"title": "b"}, "items": [{"title": text}]})
    )

    cleaned_text = "one\ntwo\nthree \U0001f600\ttab\nend\nlast"
    assert answer.text == cleaned_text
    assert answer.items[0].title == cleaned_text


@pytest.mark.parametrize(
    "answer_text",
    [
        f'{{"text": "{MARKED_WORD}"',
        f'{{"text": 1, "inner": {{"title": "{MARKED_WORD}"}}}}',
        f'{{"text": ["{MARKED_WORD}"], "inner": {{"title": "b"}}}}',
        f'{{"{MARKED_WORD}": 1, "{MARKED_WORD}": 2}}',
        MARKED_WORD,
    ],
    ids=["cut_json", "wrong_type", "list_as_text", "name_twice", "no_json"],
)
def test_parse_answer_error_repeats_nothing_of_the_answer(answer_text: str) -> None:
    allure.dynamic.story("SECURITY §15")

    with pytest.raises(LlmAnswerInvalidError) as raised:
        _parse(answer_text)

    # The first error would hold the answer, so it must not hang on ours.
    assert raised.value.__context__ is None
    assert raised.value.__cause__ is None
    assert MARKED_WORD not in f"{raised.value} {raised.value!r}"


def test_answer_hides_its_values_when_printed() -> None:
    allure.dynamic.story("SECURITY §15")

    answer = _parse(f'{{"text": "{MARKED_WORD}", "inner": {{"title": "b"}}}}')

    assert MARKED_WORD not in f"{answer} {answer!r}"


def test_brackets_come_back_in_every_text_of_an_answer() -> None:
    allure.dynamic.story("MEMORY D-075")
    escaped_text = "&lt;a&gt; &amp;lt; &LT; & <b>"
    answer = _parse(
        json.dumps(
            {
                "text": escaped_text,
                "inner": {"title": escaped_text},
                "items": [{"title": "a"}, {"title": escaped_text}],
            }
        )
    )

    restored_answer = restore_answer_brackets(answer)

    # Only our own two codes change. `&` was never escaped.
    restored_text = "<a> &amp;lt; &LT; & <b>"
    assert restored_answer.model_dump() == {
        "text": restored_text,
        "inner": {"title": restored_text},
        "items": [{"title": "a"}, {"title": restored_text}],
        "note": None,
    }
    # Without the function, an answer keeps the codes.
    assert answer.text == escaped_text


def test_json_schema_resolves_an_object_that_can_be_null() -> None:
    allure.dynamic.story("RAG §7.5")

    class AnswerWithOptionalPart(LlmAnswer):
        """An example form."""

        part: InnerAnswer | None = Field(description="The part, or null.")

    schema = build_answer_json_schema(AnswerWithOptionalPart)

    assert schema.get("properties") == {
        "part": {
            "description": "The part, or null.",
            "anyOf": [
                {
                    "description": "The inner part.",
                    "properties": {
                        "title": {"description": "An invented title.", "type": "string"}
                    },
                    "required": ["title"],
                    "additionalProperties": False,
                    "type": "object",
                },
                {"type": "null"},
            ],
        }
    }
    assert "$ref" not in json.dumps(schema)


def test_json_schema_has_no_references_and_requires_every_field() -> None:
    allure.dynamic.story("RAG §7.5")

    inner_schema = {
        "properties": {
            "title": {"description": "An invented title.", "type": "string"}
        },
        "required": ["title"],
        "additionalProperties": False,
        "type": "object",
    }
    assert build_answer_json_schema(ExampleAnswer) == {
        "description": "The example form.",
        "properties": {
            "text": {"description": "An invented text.", "type": "string"},
            "inner": {"description": "The part inside.", **inner_schema},
            "items": {
                "description": "More parts.",
                "items": {"description": "The inner part.", **inner_schema},
                "type": "array",
            },
            "note": {
                "anyOf": [{"type": "string"}, {"type": "null"}],
                "description": "A note, or null.",
            },
        },
        "required": ["text", "inner", "items", "note"],
        "additionalProperties": False,
        "type": "object",
    }
