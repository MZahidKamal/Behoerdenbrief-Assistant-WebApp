"""The format of an AI tool, and the one function that runs a tool.

A tool is a small function that a model can ask for, for example "search the
official sources". A feature defines it in its `tools.py`. The tool-calling
loop and the MCP server run every tool with `run_tool`, so both have the same
checks (ARCHITECTURE §7.11, §7.12).

The model chooses only the tool and its input. For whom the tool works and who
pays comes from the `ToolScope`, and with what it works from the
`ToolResources`. Only our code fills both (SECURITY §10a.1, MEMORY D-333).

Inputs and results can hold text of a user. They never stand in a log line, in
an error text or in `repr` (SECURITY §15).
"""

import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.date_and_time import Clock
from app.core.encryption import EncryptionKeys
from app.core.hidden_values_model import HiddenValuesModel
from app.core.reply_preview_holder import ReplyPreviewHolder
from app.core.search_rules import SearchRules
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.answers import build_simple_json_schema
from app.integrations.llm.base import LlmToolDefinition
from app.integrations.llm.prompt_building import build_tool_result_text

MAX_TOOL_NAME_CHARACTERS: Final = 64

_SNAKE_CASE: Final = re.compile("[a-z][a-z0-9]*(_[a-z0-9]+)*")

# The model must never choose for whom a tool works (SECURITY §10a.1).
_SCOPE_FIELD_NAMES: Final = frozenset({"user_id", "letter_id"})
_AUTHORITY_FIELD_NAME: Final = "authority_id"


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
    """A tool was started without the user, letter or authority that it needs.

    This is a mistake in our code, never of the model. So it is no result.
    """


class ToolResourceMissingError(Exception):
    """A tool was started without a resource that it needs.

    This is a mistake in our code too.
    """


class ToolResourceOfOtherLetterError(Exception):
    """The resources and the scope of a tool belong to two different letters.

    This is a mistake in our code. Without this check, the text of one letter could
    be changed for another one.
    """


class ToolInput(HiddenValuesModel):
    """The base of every tool input. Its fields are what the model can choose."""

    model_config = ConfigDict(extra="forbid")


# Marks a field of a tool output that only our own code reads, for example
# `new_text: Annotated[str, HIDDEN_FROM_MODEL]`. Pydantic leaves it out of every
# JSON, so no model and no MCP client gets it. Use it for no other purpose.
HIDDEN_FROM_MODEL: Final = Field(exclude=True)


class ToolOutput(HiddenValuesModel):
    """The base of every tool output: what the model needs.

    A field with `HIDDEN_FROM_MODEL` is only for our own code.
    """


@dataclass(frozen=True, kw_only=True)
class TransactionTokenPayer:
    """The tokens of a tool belong to the transaction of a letter.

    Attributes:
        transaction_id: The transaction. It is never empty: a chat without its
            transaction is an error and must not look like an MCP request.
    """

    transaction_id: UUID

    def __post_init__(self) -> None:
        if not isinstance(self.transaction_id, UUID):
            raise TypeError("The tokens of a letter need a transaction.")


@dataclass(frozen=True, kw_only=True)
class McpTokenPayer:
    """The tokens of a tool belong to an MCP request.

    Attributes:
        mcp_access_token_id: The access token of a request over HTTP; `None`
            for the local MCP command, which has no access token.
    """

    mcp_access_token_id: UUID | None


# Exactly these two forms. The caller names one, and nothing guesses it from
# ids that are missing (MEMORY D-333).
type TokenPayer = TransactionTokenPayer | McpTokenPayer


@dataclass(frozen=True, kw_only=True)
class ToolScope:
    """For whom a tool works. The caller sets it, never the model.

    Nothing has a default, so the caller must decide about each value.

    Attributes:
        user_id: The user, or `None` when there is none (MCP).
        letter_id: The letter of this user, or `None`.
        authority_id: The authority of the letter, or the one that an MCP
            client has named, or `None`. `repr` does not show it, because a
            client can send anything (SECURITY §15).
        token_payer: To whom the tokens belong that the tool uses.
    """

    user_id: UUID | None
    letter_id: UUID | None
    authority_id: UUID | None = field(repr=False)
    token_payer: TokenPayer

    def __post_init__(self) -> None:
        if not isinstance(self.token_payer, TransactionTokenPayer | McpTokenPayer):
            raise TypeError("The scope of a tool needs a payer for the tokens.")
        # MCP never works on a letter (SECURITY §10a.2).
        if self.letter_id is not None and isinstance(self.token_payer, McpTokenPayer):
            raise ValueError("The tokens of a letter cannot belong to MCP.")

    def require_authority_id(self) -> UUID:
        """Give the authority to a tool that needs one.

        Returns:
            The authority id.

        Raises:
            ToolScopeMissingError: The scope has no authority.
        """
        if self.authority_id is None:
            raise ToolScopeMissingError("The scope of the tool has no authority.")
        return self.authority_id

    def require_user_and_letter_ids(self) -> tuple[UUID, UUID]:
        """Give the user and the letter to a tool that works on a letter.

        Returns:
            The user id and the letter id, in this order.

        Raises:
            ToolScopeMissingError: The scope has no user or no letter.
        """
        if self.user_id is None or self.letter_id is None:
            raise ToolScopeMissingError("The scope of the tool has no letter.")
        return self.user_id, self.letter_id


@dataclass(frozen=True, kw_only=True, repr=False)
class ToolResources:
    """With what a tool works: everything that our own code provides.

    Nothing has a default, so a test can replace each part and no caller can
    forget one. `repr` shows no value at all.

    Attributes:
        database_session: The session of the caller, only for reading. Its
            transaction belongs to the caller, so a tool must not wait for a
            provider while it uses it.
        session_factory: Opens sessions for short transactions of the tool. The
            caller must hold no lock and have no uncommitted transaction row
            while a tool runs (MEMORY D-333).
        clock: Tells the current time.
        build_embedding_model: Builds the current embedding model. It raises an
            error when the settings name no usable provider.
        search_rules: The numbers of the search in the official sources.
        search_results_limit: How many chunks a search gives at most.
        encryption_keys: Reads the texts of the letter; `None` for MCP, which
            never works on a letter.
        reply_preview_holder: The preview that the model got, with the changes of
            this answer. The caller creates it new for each answer; `None` for a
            letter without a finished preview and for MCP.
    """

    database_session: AsyncSession
    session_factory: async_sessionmaker[AsyncSession]
    clock: Clock
    build_embedding_model: Callable[[], EmbeddingModel]
    search_rules: SearchRules
    search_results_limit: int
    encryption_keys: EncryptionKeys | None
    reply_preview_holder: ReplyPreviewHolder | None

    def find_reply_preview_holder(self, letter_id: UUID) -> ReplyPreviewHolder | None:
        """Give the preview to the tool that changes it.

        Args:
            letter_id: The letter of the scope.

        Returns:
            The holder; `None` when the letter has no finished preview.

        Raises:
            ToolResourceOfOtherLetterError: The holder has another letter.
        """
        holder = self.reply_preview_holder
        if holder is not None and holder.letter_id != letter_id:
            raise ToolResourceOfOtherLetterError(
                "The preview belongs to another letter than the scope of the tool."
            )
        return holder

    def require_encryption_keys(self) -> EncryptionKeys:
        """Give the keys to a tool that reads the texts of a letter.

        Returns:
            The encryption keys.

        Raises:
            ToolResourceMissingError: The caller gave no keys.
        """
        if self.encryption_keys is None:
            raise ToolResourceMissingError("The tool needs the encryption keys.")
        return self.encryption_keys


# A handler gets the checked input, for whom it works and with what. It calls
# the service of its own feature. "Not found" is a normal answer.
type ToolHandler[InputType: ToolInput] = Callable[
    [InputType, ToolScope, ToolResources],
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
        needs_authority: Whether the tool works for the authority of the scope.
            `run_tool` then refuses a scope without one, and the input must
            have no field for it.
        runs_again_when_repeated: Whether the loop runs the same call again. Only
            for a tool whose result depends on its earlier calls. Every other one
            gives the same result, so the model hears that it already has it.
        handler: The function that does the work. It has the name of the tool.
    """

    name: str
    description: str
    input_class: type[InputType]
    exposure: ToolExposure
    needs_authority: bool
    runs_again_when_repeated: bool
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

        input_field_names = _collect_input_field_names(self.input_class)
        if _SCOPE_FIELD_NAMES & input_field_names:
            raise ValueError(
                f"The input of the tool {self.name} must not have a field for a user "
                "or letter. Both come from the scope."
            )
        # Two authorities, one from the scope and one from the model, would
        # leave open which one counts.
        if self.needs_authority and _AUTHORITY_FIELD_NAME in input_field_names:
            raise ValueError(
                f"The input of the tool {self.name} must not have a field for an "
                "authority. It comes from the scope."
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
                input_json_schema=build_simple_json_schema(tool.input_class),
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
    resources: ToolResources,
) -> ToolRunResult:
    """Check scope and input, then run the tool. The only way to run a tool.

    An unexpected error of the handler is not turned into a result. It must
    reach the error handling of the caller (RULES §7).

    Args:
        tool: The tool, found in the list of the step or of the MCP server.
        tool_input: The input from the model or the MCP client, not checked.
        scope: For whom the tool works, set by our code.
        resources: With what the tool works, set by our code.

    Returns:
        The output, or the error code for a wrong input or a missing row.

    Raises:
        ToolScopeMissingError: The tool is user-scoped, but the scope has no
            user or no letter. Or the tool needs an authority, and the scope
            has none.
    """
    # Before everything else, so no handler can run without its scope.
    if tool.exposure == ToolExposure.USER_SCOPED and (
        scope.user_id is None or scope.letter_id is None
    ):
        raise ToolScopeMissingError(
            f"The tool {tool.name} needs a user and a letter in its scope."
        )
    if tool.needs_authority and scope.authority_id is None:
        raise ToolScopeMissingError(
            f"The tool {tool.name} needs an authority in its scope."
        )

    # The details stay here: they could repeat a field name of the model.
    try:
        checked_input = tool.input_class.model_validate(dict(tool_input))
    except ValidationError:
        return ToolRunResult(output=None, error_code=ToolErrorCode.INVALID_TOOL_INPUT)

    # Outside the `try`: a broken value in our own code is no wrong input.
    output = await tool.handler(checked_input, scope, resources)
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
