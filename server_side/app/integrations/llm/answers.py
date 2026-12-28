"""Read the JSON answer of a model into the form of its step (RAG §8.1).

This is only the first check: is the answer complete, is it JSON, and does each
field have the right type? Whether a value is true is a second check, and the
feature of the step does it.

An answer can hold text of a letter. So the error here has only a fixed reason,
never a part of the answer and never the error of the JSON reader or of
Pydantic (SECURITY §15).
"""

import json
import re
from collections.abc import Callable, Mapping
from enum import StrEnum
from typing import Any, Final, NoReturn

from pydantic import ConfigDict

from app.core.hidden_values_model import HiddenValuesModel
from app.integrations.llm.base import LlmAnswerEndReason, LlmResult
from app.integrations.llm.prompt_building import (
    remove_dangerous_characters,
    restore_angle_brackets,
)

# Far more than any step needs: the largest answer is a letter with 10 pages.
# A longer one is not even read, because reading costs time and memory.
MAX_ANSWER_CHARACTERS: Final = 1_000_000

_CODE_FENCE: Final = "```"

# Half of a character that needs two codes. No database text can hold it.
_SURROGATES: Final = re.compile("[\ud800-\udfff]")
# Without this step, a page break would vanish and join two words.
_OTHER_LINE_BREAKS: Final = re.compile("[\v\f\x1c-\x1e\x85\u2028\u2029]")


class LlmAnswerProblem(StrEnum):
    """Why an answer cannot be used. The value is safe for a log line."""

    # The model stopped too early or did not want to answer.
    NOT_COMPLETE = "not_complete"
    TOO_LONG = "too_long"
    NOT_JSON = "not_json"
    WRONG_FORM = "wrong_form"
    # The next ones come from the check of the values, in the feature of a step.
    MISSING_TEXT = "missing_text"
    NOT_BENGALI = "not_bengali"
    TOO_MANY_VALUES = "too_many_values"
    # A number or an id that was not in the data of the step.
    INVENTED_VALUE = "invented_value"
    # The model guessed without the tool that has the facts.
    TOOL_NOT_USED = "tool_not_used"
    # A chat answer that does not say what it is based on, or names no real source.
    UNKNOWN_BASIS = "unknown_basis"
    MISSING_SOURCE = "missing_source"
    # The next ones make a German letter wrong. The user may not be able to see it.
    HAS_BENGALI = "has_bengali"
    WRONG_PLACEHOLDER = "wrong_placeholder"
    HAS_REFERENCE_NUMBER = "has_reference_number"
    INVENTED_DATE = "invented_date"
    INVENTED_AMOUNT = "invented_amount"
    # The letter names or claims an enclosed document that the preview does not have.
    INVENTED_ATTACHMENT = "invented_attachment"


class LlmAnswerInvalidError(Exception):
    """The answer of a model does not have the form or the facts of its step.

    The service tries again, then uses the fallback model, and then the step
    fails with `invalid_llm_output` (RAG §8.1).

    Attributes:
        problem: The reason, without any text of the answer.
    """

    def __init__(self, problem: LlmAnswerProblem) -> None:
        super().__init__(f"The answer of the model cannot be used: {problem.value}.")
        self.problem = problem


class LlmAnswer(HiddenValuesModel):
    """The base of every answer form.

    A number is never taken as a text (`strict`). An unknown field is ignored,
    because it changes nothing in the fields that we know.
    """

    model_config = ConfigDict(strict=True, extra="ignore")


def parse_llm_answer[AnswerType: LlmAnswer](
    llm_result: LlmResult, answer_class: type[AnswerType]
) -> AnswerType:
    """Read the text of a result into the form of its step.

    All texts are cleaned first: control characters and halves of characters
    are removed, and every line break becomes a normal one.

    Args:
        llm_result: What the model gave back.
        answer_class: The form of the step.

    Returns:
        The answer with the right types. Nobody has checked its values yet.

    Raises:
        LlmAnswerInvalidError: The answer is not complete, too long, no JSON
            or has a wrong form.
    """
    # A cut answer can look like valid JSON and still miss the last page.
    if llm_result.end_reason != LlmAnswerEndReason.COMPLETE:
        raise LlmAnswerInvalidError(LlmAnswerProblem.NOT_COMPLETE)
    if len(llm_result.text) > MAX_ANSWER_CHARACTERS:
        raise LlmAnswerInvalidError(LlmAnswerProblem.TOO_LONG)

    # `ValidationError` is a `ValueError` too. Very deep JSON gives a
    # `RecursionError`.
    answer: AnswerType | None = None
    problem = LlmAnswerProblem.NOT_JSON
    try:
        json_value = _read_json(_remove_code_fence(llm_result.text))
        problem = LlmAnswerProblem.WRONG_FORM
        answer = answer_class.model_validate(
            _change_texts(json_value, clean_model_text)
        )
    except ValueError, RecursionError:
        answer = None

    # Raised outside of the `except` block, so the first error, which can hold
    # the answer, is not attached to ours.
    if answer is None:
        raise LlmAnswerInvalidError(problem)
    return answer


def restore_answer_brackets[AnswerType: LlmAnswer](answer: AnswerType) -> AnswerType:
    """Turn `&lt;` and `&gt;` back in every text of an answer (MEMORY D-075).

    Only for a step that reads the letter as text. The letter reading sees
    images, so its `&lt;` is really printed.

    Args:
        answer: The answer in its right form.

    Returns:
        The same answer with `<` and `>` in all texts, also in the inner parts.
    """
    values = _change_texts(answer.model_dump(), restore_angle_brackets)
    return type(answer).model_validate(values)


def clean_model_text(text: str) -> str:
    """Remove from a text of a model what no text may hold.

    `parse_llm_answer` does this for every answer. A tool does it itself for a
    text in its input.

    Args:
        text: The text as the model wrote it.

    Returns:
        The text without control characters and halves of characters. Every
        line break is a normal one.
    """
    text = _SURROGATES.sub("", text)
    return remove_dangerous_characters(_OTHER_LINE_BREAKS.sub("\n", text))


def build_answer_json_schema(answer_class: type[LlmAnswer]) -> Mapping[str, object]:
    """Build the JSON schema of an answer for the request to a model.

    Two providers must accept it, so it is as simple as possible: no references,
    no default values, no length limits. Every field is required, because a
    model may skip an optional one; a missing value is `null`.

    Args:
        answer_class: The form of the step.

    Returns:
        The schema with the descriptions of the fields.
    """
    return build_simple_json_schema(answer_class)


def build_simple_json_schema(model_class: type[HiddenValuesModel]) -> dict[str, object]:
    """Build the simple JSON schema of an answer or of the input of a tool.

    Args:
        model_class: The form of the answer or of the input.

    Returns:
        The schema, without references and with every field as required.
    """
    schema = model_class.model_json_schema()
    return _simplify_schema(schema, schema.get("$defs", {}))


def _remove_code_fence(answer_text: str) -> str:
    # Some models put their JSON into a code fence. When nothing stands outside
    # of it, the meaning is clear. Any other text around the JSON stays wrong.
    text = answer_text.strip()
    if not (text.startswith(_CODE_FENCE) and text.endswith(_CODE_FENCE)):
        return text
    first_line, line_break, content = (
        text.removeprefix(_CODE_FENCE).removesuffix(_CODE_FENCE).partition("\n")
    )
    has_known_start = first_line.strip().lower() in {"", "json"}
    return content if line_break and has_known_start else text


def _read_json(json_text: str) -> object:
    return json.loads(
        json_text,
        object_pairs_hook=_build_object,
        parse_constant=_refuse_constant,
    )


def _build_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    # Python would silently keep the last of two equal names. Two headers are
    # two truths, and nobody knows which one is right.
    json_object = dict(pairs)
    if len(json_object) != len(pairs):
        raise ValueError("A name stands twice in one object.")
    return json_object


def _refuse_constant(_constant: str) -> NoReturn:
    # Python reads `NaN` and `Infinity`, but they are no JSON.
    raise ValueError("The answer holds a constant that is no JSON.")


def _change_texts(json_value: object, change_text: Callable[[str], str]) -> object:
    # The names of the fields stay as they are.
    if isinstance(json_value, str):
        return change_text(json_value)
    if isinstance(json_value, list):
        return [_change_texts(item, change_text) for item in json_value]
    if isinstance(json_value, dict):
        return {
            name: _change_texts(value, change_text)
            for name, value in json_value.items()
        }
    return json_value


def _simplify_schema(
    schema: Mapping[str, Any], definitions: Mapping[str, Any]
) -> dict[str, object]:
    # A reference is replaced by the object that it names. The description next
    # to the reference is the better one, because it belongs to the field.
    if "$ref" in schema:
        definition = definitions[schema["$ref"].rpartition("/")[2]]
        field_values = {name: schema[name] for name in schema if name != "$ref"}
        return _simplify_schema({**definition, **field_values}, definitions)

    simple_schema: dict[str, object] = {}
    for name, value in schema.items():
        if name in {"$defs", "title", "default"}:
            continue
        if name == "properties":
            simple_schema[name] = {
                field_name: _simplify_schema(field_schema, definitions)
                for field_name, field_schema in value.items()
            }
            # A tool without a field has no list: an old JSON schema forbids it empty.
            if value:
                simple_schema["required"] = list(value)
            simple_schema["additionalProperties"] = False
        elif name == "items":
            simple_schema[name] = _simplify_schema(value, definitions)
        elif name == "anyOf":
            # A part that can be `null`, for example an object or nothing.
            simple_schema[name] = [
                _simplify_schema(choice, definitions) for choice in value
            ]
        elif name != "required":
            simple_schema[name] = value
    return simple_schema
