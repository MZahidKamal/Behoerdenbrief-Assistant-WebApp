"""The Gemini models on Google Cloud, for text and for images (RAG §2).

The provider translates our request into the form of Google and the answer back
into our form. The JSON schema and the tool definitions go to the model exactly
as our code builds them.

One request is one paid call. The Google package could do more by itself: run
tools, or go on writing when the limit is reached. Both are turned off.
"""

import logging
from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import Final
from uuid import uuid4

from google import genai
from google.genai import types

from app.integrations.google_cloud import (
    describe_failure,
    is_free_failure,
    is_temporary_failure,
)
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmAssistantMessage,
    LlmImagePart,
    LlmMessage,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmRequestRefusedError,
    LlmResult,
    LlmTextPart,
    LlmThinkingEffort,
    LlmToolCall,
    LlmToolResult,
    LlmUserMessage,
)

THINKING_LEVEL_BY_EFFORT: Final[Mapping[LlmThinkingEffort, types.ThinkingLevel]] = (
    MappingProxyType(
        {
            LlmThinkingEffort.LOW: types.ThinkingLevel.LOW,
            LlmThinkingEffort.MEDIUM: types.ThinkingLevel.MEDIUM,
        }
    )
)

# The answer is there, but its end is missing.
LIMIT_FINISH_REASONS: Final = frozenset(
    {types.FinishReason.MAX_TOKENS, types.FinishReason.CONTINUATION}
)

# A filter of the provider stopped the answer because of its content.
REFUSED_FINISH_REASONS: Final = frozenset(
    {
        types.FinishReason.SAFETY,
        types.FinishReason.RECITATION,
        types.FinishReason.LANGUAGE,
        types.FinishReason.BLOCKLIST,
        types.FinishReason.PROHIBITED_CONTENT,
        types.FinishReason.SPII,
        types.FinishReason.ESCALATION,
        types.FinishReason.MODEL_ARMOR,
    }
)

logger = logging.getLogger(__name__)


class VertexGeminiLlmProvider:
    """The real provider. It has the method of the interface."""

    def __init__(self, get_client: Callable[[], genai.Client]) -> None:
        """Create the provider.

        Args:
            get_client: Gives the client of the running event loop. A client
                cannot be used in two loops.
        """
        self._get_client = get_client

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        """Send one request to a Gemini model and wait for its answer.

        It has no time limit of its own: `LlmClient` stops a slow call.

        Args:
            request: The instructions, the data and the settings.
            model_name: The Gemini model.

        Returns:
            The answer with its token counts, also when nobody can use it.

        Raises:
            LlmProviderUnavailableError: The provider cannot answer now.
            LlmRequestRefusedError: The provider does not accept the request.
        """
        # Our error is raised outside the `except`. So the first error, which
        # can hold a part of the letter or the project id, is not tied to it.
        try:
            response = await self._get_client().aio.models.generate_content(
                model=model_name,
                contents=[_build_content(message) for message in request.messages],
                config=_build_config(request),
            )
        except Exception as error:
            is_temporary = is_temporary_failure(error)
            is_free = is_free_failure(error)
            failure = describe_failure(error)
        else:
            return _read_response(response, request)

        if is_temporary:
            raise LlmProviderUnavailableError(
                f"The AI provider cannot answer now ({failure}).", is_free=is_free
            )
        raise LlmRequestRefusedError(
            f"The AI provider refused the request ({failure}).", is_free=is_free
        )


def _build_content(message: LlmMessage) -> types.Content:
    if isinstance(message, LlmUserMessage):
        return types.Content(
            role="user", parts=[_build_user_part(part) for part in message.parts]
        )
    if isinstance(message, LlmAssistantMessage):
        text_parts = [types.Part(text=message.text)] if message.text else []
        return types.Content(
            role="model",
            parts=text_parts + [_build_call_part(call) for call in message.tool_calls],
        )
    return types.Content(
        role="user", parts=[_build_result_part(item) for item in message.tool_results]
    )


def _build_user_part(part: LlmTextPart | LlmImagePart) -> types.Part:
    if isinstance(part, LlmTextPart):
        return types.Part(text=part.text)
    return types.Part(
        inline_data=types.Blob(data=part.image_content, mime_type=part.image_type.value)
    )


def _build_call_part(tool_call: LlmToolCall) -> types.Part:
    # Gemini refuses the next round when its own signature is missing.
    return types.Part(
        function_call=types.FunctionCall(
            id=tool_call.call_id,
            name=tool_call.tool_name,
            args=dict(tool_call.tool_input),
        ),
        thought_signature=tool_call.provider_signature,
    )


def _build_result_part(tool_result: LlmToolResult) -> types.Part:
    # Google names these two keys: "output" for a result, "error" for a failure.
    result_key = "error" if tool_result.is_error else "output"
    return types.Part(
        function_response=types.FunctionResponse(
            id=tool_result.call_id,
            name=tool_result.tool_name,
            response={result_key: tool_result.content},
        )
    )


def _build_config(request: LlmRequest) -> types.GenerateContentConfig:
    config = types.GenerateContentConfig(
        system_instruction=request.system_prompt,
        temperature=request.temperature,
        max_output_tokens=request.max_output_tokens,
        thinking_config=types.ThinkingConfig(
            thinking_level=THINKING_LEVEL_BY_EFFORT[request.thinking_effort]
        ),
        automatic_continuation=False,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    if request.answer_json_schema is not None:
        config.response_mime_type = "application/json"
        config.response_json_schema = request.answer_json_schema
    if request.tools:
        config.tools = [
            types.Tool(
                function_declarations=[
                    types.FunctionDeclaration(
                        name=tool.name,
                        description=tool.description,
                        parameters_json_schema=tool.input_json_schema,
                    )
                    for tool in request.tools
                ]
            )
        ]
        mode = types.FunctionCallingConfigMode
        config.tool_config = types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(
                mode=mode.AUTO if request.tool_calls_allowed else mode.NONE
            )
        )
    return config


def _read_response(
    response: types.GenerateContentResponse, request: LlmRequest
) -> LlmResult:
    # We asked for one answer, so there is at most one candidate.
    candidate = response.candidates[0] if response.candidates else None
    content = candidate.content if candidate else None
    parts = (content.parts if content else None) or []

    # The hidden thinking is never a part of the answer.
    text = "".join(part.text or "" for part in parts if not part.thought)
    tool_calls = _read_tool_calls(parts)
    if candidate is None:
        end_reason = _read_end_without_answer(response.prompt_feedback)
    else:
        end_reason = _read_end_reason(
            candidate.finish_reason,
            has_text=bool(text.strip()),
            # A call that nobody allowed, or a call without a name, is broken.
            has_tool_calls=bool(tool_calls) and request.tool_calls_allowed,
            has_broken_tool_calls=tool_calls is None
            or (bool(tool_calls) and not request.tool_calls_allowed),
        )
    if end_reason == LlmAnswerEndReason.UNUSABLE:
        logger.warning(
            "The AI model gave an answer that cannot be used",
            extra={"finish_reason": _name_finish_reason(candidate)},
        )

    input_tokens, output_tokens, are_counts_complete = _read_token_counts(
        response.usage_metadata
    )
    return LlmResult(
        text=text,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        end_reason=end_reason,
        tool_calls=(
            tuple(tool_calls or ())
            if end_reason == LlmAnswerEndReason.TOOL_CALLS_REQUESTED
            else ()
        ),
        token_counts_complete=are_counts_complete,
    )


def _read_tool_calls(parts: list[types.Part]) -> list[LlmToolCall] | None:
    # `None` means that a call has no name, so nobody knows what to run.
    tool_calls = []
    for part in parts:
        if part.function_call is None:
            continue
        if not part.function_call.name:
            return None
        tool_calls.append(
            LlmToolCall(
                # The id connects the call with its result, so it must be there.
                call_id=part.function_call.id or f"call_{uuid4().hex}",
                tool_name=part.function_call.name,
                tool_input=part.function_call.args or {},
                provider_signature=part.thought_signature,
            )
        )
    return tool_calls


def _read_end_without_answer(
    prompt_feedback: types.GenerateContentResponsePromptFeedback | None,
) -> LlmAnswerEndReason:
    # A block reason means that a filter stopped our request before the model.
    if prompt_feedback is not None and prompt_feedback.block_reason is not None:
        return LlmAnswerEndReason.REFUSED
    return LlmAnswerEndReason.UNUSABLE


def _read_end_reason(
    finish_reason: types.FinishReason | None,
    *,
    has_text: bool,
    has_tool_calls: bool,
    has_broken_tool_calls: bool,
) -> LlmAnswerEndReason:
    if finish_reason in LIMIT_FINISH_REASONS:
        return LlmAnswerEndReason.OUTPUT_LIMIT_REACHED
    if finish_reason in REFUSED_FINISH_REASONS:
        return LlmAnswerEndReason.REFUSED
    # Every other reason, also a new one that we do not know, is no good end.
    if finish_reason != types.FinishReason.STOP or has_broken_tool_calls:
        return LlmAnswerEndReason.UNUSABLE
    if has_tool_calls:
        return LlmAnswerEndReason.TOOL_CALLS_REQUESTED
    return LlmAnswerEndReason.COMPLETE if has_text else LlmAnswerEndReason.UNUSABLE


def _name_finish_reason(candidate: types.Candidate | None) -> str:
    # Only a name that we know goes into a log line, never a text of the provider.
    if candidate is None:
        return "no candidate"
    known_names = types.FinishReason.__members__
    name = candidate.finish_reason.name if candidate.finish_reason else "missing"
    return name if name in {*known_names, "missing"} else "unknown"


def _read_token_counts(
    usage: types.GenerateContentResponseUsageMetadata | None,
) -> tuple[int, int, bool]:
    if usage is None:
        return 0, 0, False
    input_tokens = usage.prompt_token_count or 0
    # The hidden thinking has a count of its own, and we pay for it too.
    output_tokens = (usage.candidates_token_count or 0) + (
        usage.thoughts_token_count or 0
    )
    # The provider leaves out a count of 0. So only its total shows whether a
    # count is really missing.
    are_counts_complete = (
        usage.prompt_token_count is not None
        and usage.total_token_count == input_tokens + output_tokens
    )
    return input_tokens, output_tokens, are_counts_complete
