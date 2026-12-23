"""Two invented AI tools for tests: one public, one user-scoped (MEMORY D-178).

Each handler writes down what it received, so a test can check the input, the
scope and the database session.
"""

from typing import Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.llm.tools import (
    ToolDefinition,
    ToolErrorCode,
    ToolExposure,
    ToolInput,
    ToolOutput,
    ToolScope,
)

INVENTED_USER_ID = UUID("0b8f6a52-3c1d-4e7f-9a2b-5d6c7e8f9a0b")
INVENTED_LETTER_ID = UUID("1c9f7b63-4d2e-4f80-8b3c-6e7d8f9a0b1c")
INVENTED_AUTHORITY_ID = UUID("2d0a8c74-5e3f-4a91-9c4d-7f8e9a0b1c2d")

type ReceivedCall = tuple[ToolInput, ToolScope, AsyncSession]


class LookUpTopicToolInput(ToolInput):
    """The input of the public dummy tool."""

    topic: str = Field(max_length=100)


class ReadOwnNoteToolInput(ToolInput):
    """The input of the user-scoped dummy tool. It has no field."""


class DummyToolOutput(ToolOutput):
    """The output of both dummy tools."""

    text: str


def create_scope(
    *,
    user_id: UUID | None = INVENTED_USER_ID,
    letter_id: UUID | None = INVENTED_LETTER_ID,
    authority_id: UUID | None = INVENTED_AUTHORITY_ID,
) -> ToolScope:
    """Create the scope of an invented user with an invented letter."""
    return ToolScope(user_id=user_id, letter_id=letter_id, authority_id=authority_id)


def create_look_up_topic_tool(
    *,
    output: ToolOutput | Literal[ToolErrorCode.NOT_FOUND] | None = None,
    error: Exception | None = None,
    received_calls: list[ReceivedCall] | None = None,
) -> ToolDefinition[LookUpTopicToolInput]:
    """Create the public dummy tool.

    Args:
        output: What the handler returns; `None` for an invented text.
        error: An error that the handler raises instead.
        received_calls: The list to which the handler adds each call.

    Returns:
        A new definition with the name `look_up_topic`.
    """

    async def look_up_topic(
        tool_input: LookUpTopicToolInput,
        scope: ToolScope,
        database_session: AsyncSession,
    ) -> ToolOutput | Literal[ToolErrorCode.NOT_FOUND]:
        if received_calls is not None:
            received_calls.append((tool_input, scope, database_session))
        if error is not None:
            raise error
        return DummyToolOutput(text="Invented rule") if output is None else output

    return ToolDefinition(
        name="look_up_topic",
        description="Look up an invented topic.",
        input_class=LookUpTopicToolInput,
        exposure=ToolExposure.PUBLIC,
        handler=look_up_topic,
    )


def create_read_own_note_tool(
    received_calls: list[ReceivedCall] | None = None,
) -> ToolDefinition[ReadOwnNoteToolInput]:
    """Create the user-scoped dummy tool with the name `read_own_note`.

    Args:
        received_calls: The list to which the handler adds each call.

    Returns:
        A new definition.
    """

    async def read_own_note(
        tool_input: ReadOwnNoteToolInput,
        scope: ToolScope,
        database_session: AsyncSession,
    ) -> DummyToolOutput:
        if received_calls is not None:
            received_calls.append((tool_input, scope, database_session))
        return DummyToolOutput(text="Invented note")

    return ToolDefinition(
        name="read_own_note",
        description="Read the invented note of the user.",
        input_class=ReadOwnNoteToolInput,
        exposure=ToolExposure.USER_SCOPED,
        handler=read_own_note,
    )
