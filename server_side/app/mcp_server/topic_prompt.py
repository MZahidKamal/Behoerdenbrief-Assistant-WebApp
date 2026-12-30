"""The prompt that the MCP server offers to its clients (RAG §7.10).

It asks the model of the client to explain an official topic in simple Bengali.
Our server only fills in two values and calls no model.

Both values come from outside. They never stand in an error text or in a log
line (SECURITY §15).
"""

import re
from collections.abc import Mapping
from typing import Annotated, Final

from pydantic import (
    AfterValidator,
    ConfigDict,
    StringConstraints,
    ValidationError,
)

from app.core.hidden_values_model import HiddenValuesModel
from app.core.schema_validators import refuse_hidden_characters

TOPIC_PROMPT_NAME: Final = "explain_official_topic"

# The name of an authority has at most 100 characters too (API_DESIGN §1.12).
AUTHORITY_NAME_MAX_CHARACTERS: Final = 100
TOPIC_MAX_CHARACTERS: Final = 300

_PLACEHOLDER: Final = re.compile(r"\{(authority_name|topic)\}")


class TopicPromptArgumentsInvalidError(Exception):
    """A value for the prompt is missing, too long or has hidden characters.

    The text is the same in every case, so it repeats nothing from the client.
    """

    def __init__(self) -> None:
        super().__init__(
            f"The prompt needs authority_name (at most {AUTHORITY_NAME_MAX_CHARACTERS} "
            f"characters) and topic (at most {TOPIC_MAX_CHARACTERS} characters), each "
            "on one line and without hidden characters."
        )


class _TopicPromptArguments(HiddenValuesModel):
    model_config = ConfigDict(extra="forbid")

    # A line break is a hidden character here, so a value cannot add a line of
    # its own to the instructions.
    authority_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=AUTHORITY_NAME_MAX_CHARACTERS
        ),
        AfterValidator(refuse_hidden_characters),
    ]
    topic: Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=TOPIC_MAX_CHARACTERS),
        AfterValidator(refuse_hidden_characters),
    ]


def build_topic_prompt(template: str, arguments: Mapping[str, str]) -> str:
    """Check the two values and put them into the prompt.

    Args:
        template: The text of the prompt file, with both placeholders.
        arguments: The values from the MCP client, not checked.

    Returns:
        The text for the model of the client.

    Raises:
        TopicPromptArgumentsInvalidError: A value is missing, unknown, too
            long, empty or has a hidden character.
    """
    checked_arguments: _TopicPromptArguments | None = None
    try:
        checked_arguments = _TopicPromptArguments.model_validate(dict(arguments))
    except ValidationError:
        checked_arguments = None
    # Outside the `except`, so the error of Pydantic is not tied to ours.
    if checked_arguments is None:
        raise TopicPromptArgumentsInvalidError

    # One pass over the template. A value with `{topic}` in it stays as it is,
    # because the pass never looks at a value that it has put in.
    values = checked_arguments.model_dump()
    return _PLACEHOLDER.sub(lambda match: values[match[1]], template)
