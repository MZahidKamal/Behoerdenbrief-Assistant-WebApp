"""Invented LLM requests and messages with tools (MEMORY D-178).

The default tool is `look_up_topic`. It does not exist in the app.
"""

from collections.abc import Mapping

from app.integrations.llm.base import (
    LlmAssistantMessage,
    LlmMessage,
    LlmRequest,
    LlmTextPart,
    LlmToolCall,
    LlmToolDefinition,
    LlmToolResult,
    LlmToolResultsMessage,
    LlmUserMessage,
)

TOOL_NAME = "look_up_topic"


def create_user_message(text: str = "Invented question") -> LlmUserMessage:
    """Create a user message with one text."""
    return LlmUserMessage(parts=(LlmTextPart(text=text),))


def create_tool_definition(name: str = TOOL_NAME) -> LlmToolDefinition:
    """Create the definition of an invented tool."""
    return LlmToolDefinition(
        name=name,
        description="Look up an invented topic.",
        input_json_schema={"type": "object", "properties": {}},
    )


def create_tool_call(
    call_id: str = "call-1",
    *,
    tool_name: str = TOOL_NAME,
    tool_input: Mapping[str, object] | None = None,
) -> LlmToolCall:
    """Create a tool call of the model."""
    return LlmToolCall(
        call_id=call_id,
        tool_name=tool_name,
        tool_input={"topic": "invented"} if tool_input is None else tool_input,
    )


def create_tool_result(
    call_id: str = "call-1", *, tool_name: str = TOOL_NAME
) -> LlmToolResult:
    """Create a good tool result."""
    return LlmToolResult(
        call_id=call_id, tool_name=tool_name, content="Invented result", is_error=False
    )


def create_message_pair(*call_ids: str) -> tuple[LlmMessage, LlmMessage]:
    """Create the message with these calls and the message with their results."""
    return (
        LlmAssistantMessage(
            text="", tool_calls=tuple(create_tool_call(call_id) for call_id in call_ids)
        ),
        LlmToolResultsMessage(
            tool_results=tuple(create_tool_result(call_id) for call_id in call_ids)
        ),
    )


def create_tool_request(
    *later_messages: LlmMessage,
    tools: tuple[LlmToolDefinition, ...] | None = None,
    tool_calls_allowed: bool = True,
) -> LlmRequest:
    """Create a request with one user message, then the given messages."""
    return LlmRequest(
        system_prompt="Invented instructions",
        messages=(create_user_message(), *later_messages),
        answer_json_schema=None,
        temperature=0.2,
        max_output_tokens=1000,
        tools=(create_tool_definition(),) if tools is None else tools,
        tool_calls_allowed=tool_calls_allowed,
    )
