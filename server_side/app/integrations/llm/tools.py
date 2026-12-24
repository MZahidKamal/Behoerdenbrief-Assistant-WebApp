"""The format of an AI tool, and the one function that runs a tool.

A tool is a small function that a model can ask for, for example "search the
official sources". A feature defines it in its `tools.py`. The tool-calling
loop and the MCP server run every tool with `run_tool`, so both have the same
checks (ARCHITECTURE §7.11, §7.12).

The model chooses only the tool and its input. For whom the tool works comes
from the `ToolScope`, and only our code fills it (SECURITY §10a.1).

Inputs and results can hold text of a user. They never stand in a log line, in
an error text or in `repr` (SECURITY §15).
"""

import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.llm.base import LlmToolDefinition
from app.integrations.llm.prompt_building import build_tool_result_text

MAX_TOOL_NAME_CHARACTERS: Final = 64

_SNAKE_CASE: Final = re.compile("[a-z][a-z0-9]*(_[a-z0-9]+)*")

# The model must never choose for whom a tool works (SECURITY §10a.1).
_SCOPE_FIELD_NAMES: Final = frozenset({"user_id", "letter_id"})


class ToolExposure(StrEnum):
    """Who can use a tool."""

    # Only public official information: our own steps and the MCP server.
    PUBLIC = "public"
    # Works on the letter of one user: only our own steps, never MCP.
    USER_SCOPED = "user_scoped"


class ToolErrorCode(StrEnum):
    """Why a tool gave no result. The model gets this code (RAG §7.8).

    `llm_tool_calls` stores the code, so its CHECK has the same values
    (DATA_MODEL §3.4).
    """

    INVALID_TOOL_INPUT = "invalid_tool_input"
    # The step does not have this tool. `run_tool` never returns this code,
    # because it always gets a tool that was found.
    UNKNOWN_TOOL = "unknown_tool"
    NOT_FOUND = "not_found"


class ToolScopeMissingError(Exception):
    """A user-scoped tool was started without a user or a letter.

    This is a mistake in our code, never of the model. So it is no result.
    """


class _HiddenValuesModel(BaseModel):
    # Without this, `repr` and `str` would print every value.
    def __repr_args__(self) -> Iterable[tuple[str | None, Any]]:
        return ()


class ToolInput(_HiddenValuesModel):
    """The base of every tool input. Its fields are what the model can choose."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ToolOutput(_HiddenValuesModel):
    """The base of every tool output. It has only what the model needs."""

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)


@dataclass(frozen=True, kw_only=True)
class ToolScope:
    """For whom a tool works. The caller sets it, never the model.

    No id has a default, so the caller must decide about each one.

    Attributes:
        user_id: The user, or `None` when there is none (MCP).
        letter_id: The letter of this user, or `None`.
        authority_id: The authority of the letter, or `None`.
    """

    user_id: UUID | None
    letter_id: UUID | None
    authority_id: UUID | None


# A handler gets the checked input, the scope and the database session. It
# calls the service of its own feature. "Not found" is a normal answer.
type ToolHandler[InputType: ToolInput] = Callable[
    [InputType, ToolScope, AsyncSession],
    Awaitable[ToolOutput | Literal[ToolErrorCode.NOT_FOUND]],
]


@dataclass(frozen=True, kw_only=True)
class ToolDefinition[InputType: ToolInput]:
    """One AI tool. Every wrong definition is refused at the start of the app.

    Attributes:
        name: The name for the model, a verb phrase in snake_case.
        description: What the tool does, for the model.
        input_class: The form of the input, with the name `<ToolName>ToolInput`.
        exposure: Who can use the tool.
        handler: The function that does the work. It has the name of the tool.
    """

    name: str
    description: str
    input_class: type[InputType]
    exposure: ToolExposure
    handler: ToolHandler[InputType]

    def __post_init__(self) -> None:
        # The name and the description go to the model.
        if _SNAKE_CASE.fullmatch(self.name) is None:
            raise ValueError("The name of a tool must be in snake_case.")
        if len(self.name) > MAX_TOOL_NAME_CHARACTERS:
            raise ValueError(
                f"The name of a tool can have at most {MAX_TOOL_NAME_CHARACTERS} "
                "characters."
            )
        # `llm_tool_calls` stores this name for every tool that a step does
        # not have (DATA_MODEL §3.4).
        if self.name == ToolErrorCode.UNKNOWN_TOOL:
            raise ValueError(f"A tool must not have the name {self.name}.")
        if not self.description.strip():
            raise ValueError(f"The tool {self.name} needs a description.")

        # One name for tool, input class and handler (RULES §2).
        words = self.name.split("_")
        input_class_name = "".join(word.capitalize() for word in words) + "ToolInput"
        if self.input_class.__name__ != input_class_name:
            raise ValueError(
                f"The input class of the tool {self.name} must have the name "
                f"{input_class_name}."
            )
        if getattr(self.handler, "__name__", None) != self.name:
            raise ValueError(
                f"The handler of the tool {self.name} must have the same name."
            )

        if _SCOPE_FIELD_NAMES & _collect_input_field_names(self.input_class):
            raise ValueError(
                f"The input of the tool {self.name} must not have a field for a user "
                "or letter. Both come from the scope."
            )


# Tools with different input classes stand in one list, so the class is open.
type AnyToolDefinition = ToolDefinition[Any]


@dataclass(frozen=True, kw_only=True)
class ToolRunResult:
    """What came out of one tool run: an output or an error code, never both.

    Attributes:
        output: The output of the handler; `None` after an error.
        error_code: Why there is no output; `None` when all went well.
    """

    output: ToolOutput | None = field(repr=False)
    error_code: ToolErrorCode | None

    def __post_init__(self) -> None:
        if (self.output is None) == (self.error_code is None):
            raise ValueError("A run result has either an output or an error code.")

    def build_text_for_model(self) -> str:
        """Build the text that our own model gets as the tool result.

        Returns:
            JSON inside the data block `tool_result` (RAG §7.2). An error has
            only its `error_code`.
        """
        if self.output is None:
            return build_tool_result_text({"error_code": self.error_code})
        return build_tool_result_text(self.output.model_dump(mode="json"))


@dataclass(frozen=True, kw_only=True)
class StepTools:
    """The tools of one step. A step cannot reach any other tool.

    Attributes:
        tools: The tools of the step; empty for a step without tools.
    """

    tools: tuple[AnyToolDefinition, ...]

    def __post_init__(self) -> None:
        check_tool_names_are_unique(self.tools)

    def find_tool(self, tool_name: str) -> AnyToolDefinition | None:
        """Find a tool by the name that the model gave.

        Args:
            tool_name: The name from the tool call. It can be invented.

        Returns:
            The tool; `None` when this step does not have it, also when the
            tool exists for another step.
        """
        return next((tool for tool in self.tools if tool.name == tool_name), None)

    def build_llm_tool_definitions(self) -> tuple[LlmToolDefinition, ...]:
        """Build what the model must know about the tools.

        Returns:
            One definition for each tool, in the same order.
        """
        return tuple(
            LlmToolDefinition(
                name=tool.name,
                description=tool.description,
                input_json_schema=tool.input_class.model_json_schema(),
            )
            for tool in self.tools
        )


def check_tool_names_are_unique(tools: Iterable[AnyToolDefinition]) -> None:
    """Refuse a list in which two tools have one name.

    Args:
        tools: The tools of a step or of the whole app.

    Raises:
        ValueError: A name comes twice. It is a mistake in our code.
    """
    used_names: set[str] = set()
    for tool in tools:
        if tool.name in used_names:
            raise ValueError(f"The tool name {tool.name} is used twice.")
        used_names.add(tool.name)


async def run_tool(
    tool: AnyToolDefinition,
    tool_input: Mapping[str, object],
    scope: ToolScope,
    database_session: AsyncSession,
) -> ToolRunResult:
    """Check scope and input, then run the tool. The only way to run a tool.

    An unexpected error of the handler is not turned into a result. It must
    reach the error handling of the caller (RULES §7).

    Args:
        tool: The tool, found in the list of the step or of the MCP server.
        tool_input: The input from the model or the MCP client, not checked.
        scope: For whom the tool works, set by our code.
        database_session: The session of the caller, for the handler.

    Returns:
        The output, or the error code for a wrong input or a missing row.

    Raises:
        ToolScopeMissingError: The tool is user-scoped, but the scope has no
            user or no letter.
    """
    # Before everything else, so no handler can run without its scope.
    if tool.exposure == ToolExposure.USER_SCOPED and (
        scope.user_id is None or scope.letter_id is None
    ):
        raise ToolScopeMissingError(
            f"The tool {tool.name} needs a user and a letter in its scope."
        )

    # The details stay here: they could repeat a field name of the model.
    try:
        checked_input = tool.input_class.model_validate(dict(tool_input))
    except ValidationError:
        return ToolRunResult(output=None, error_code=ToolErrorCode.INVALID_TOOL_INPUT)

    # Outside the `try`: a broken value in our own code is no wrong input.
    output = await tool.handler(checked_input, scope, database_session)
    if output is ToolErrorCode.NOT_FOUND:
        return ToolRunResult(output=None, error_code=ToolErrorCode.NOT_FOUND)
    return ToolRunResult(output=output, error_code=None)


def _collect_input_field_names(input_class: type[ToolInput]) -> set[str]:
    # The JSON schema also shows aliases and the fields of inner models.
    json_schema = input_class.model_json_schema()
    model_schemas = [json_schema, *json_schema.get("$defs", {}).values()]
    schema_names = {
        name
        for model_schema in model_schemas
        for name in model_schema.get("properties", {})
    }
    return schema_names | set(input_class.model_fields)
