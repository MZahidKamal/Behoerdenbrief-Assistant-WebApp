"""Unit tests for tool definitions, tool calls and tool results in LLM messages."""

import allure
import pytest

from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmAssistantMessage,
    LlmMessage,
    LlmRequest,
    LlmResult,
    LlmToolCall,
    LlmToolResult,
    LlmToolResultsMessage,
)
from tests.support.llm_tool_messages import (
    create_message_pair,
    create_tool_call,
    create_tool_definition,
    create_tool_request,
    create_tool_result,
    create_user_message,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
FLOW_STORY = "ARCHITECTURE §7.11"
PRIVACY_STORY = "SECURITY §15"

INVENTED_TEXT = "Invented letter to Erika Beispiel"

FIRST_CALLS, FIRST_RESULTS = create_message_pair("call-1", "call-2")
SECOND_CALLS, SECOND_RESULTS = create_message_pair("call-3")


def _create_result(
    *, end_reason: LlmAnswerEndReason, tool_calls: tuple[LlmToolCall, ...]
) -> LlmResult:
    return LlmResult(
        text="",
        input_tokens=12,
        output_tokens=34,
        end_reason=end_reason,
        tool_calls=tool_calls,
    )


def test_request_accepts_pairs_of_tool_calls_and_results() -> None:
    allure.dynamic.story(FLOW_STORY)

    request = create_tool_request(
        FIRST_CALLS, FIRST_RESULTS, SECOND_CALLS, SECOND_RESULTS
    )

    assert request.messages[1:] == (
        FIRST_CALLS,
        FIRST_RESULTS,
        SECOND_CALLS,
        SECOND_RESULTS,
    )


@pytest.mark.parametrize(
    "later_messages",
    [
        pytest.param((FIRST_CALLS,), id="calls without results"),
        pytest.param((FIRST_RESULTS,), id="results without calls"),
        pytest.param((FIRST_RESULTS, FIRST_CALLS), id="results before calls"),
        pytest.param((FIRST_CALLS, SECOND_CALLS), id="calls after calls"),
        pytest.param(
            (FIRST_CALLS, FIRST_RESULTS, SECOND_CALLS), id="last calls without results"
        ),
    ],
)
def test_request_refuses_messages_that_are_no_pairs(
    later_messages: tuple[LlmMessage, ...],
) -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="pairs of tool calls and tool results"):
        create_tool_request(*later_messages)


@pytest.mark.parametrize(
    "later_messages",
    [
        pytest.param((create_user_message(),), id="directly after the first"),
        pytest.param(
            (FIRST_CALLS, FIRST_RESULTS, create_user_message()), id="after a pair"
        ),
        pytest.param((FIRST_CALLS, create_user_message()), id="in place of results"),
    ],
)
def test_request_refuses_a_second_user_message(
    later_messages: tuple[LlmMessage, ...],
) -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="exactly one user message"):
        create_tool_request(*later_messages)


def test_request_refuses_a_user_message_that_is_not_the_first() -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="as the first one"):
        LlmRequest(
            system_prompt="Invented instructions",
            messages=(FIRST_CALLS, FIRST_RESULTS, create_user_message()),
            answer_json_schema=None,
            temperature=0.2,
            max_output_tokens=1000,
            tools=(create_tool_definition(),),
            tool_calls_allowed=True,
        )


@pytest.mark.parametrize(
    "tool_results",
    [
        pytest.param(
            (create_tool_result("call-2"), create_tool_result("call-1")),
            id="other order",
        ),
        pytest.param(
            (create_tool_result("call-1"), create_tool_result("call-9")),
            id="other id",
        ),
        pytest.param(
            (
                create_tool_result("call-1"),
                create_tool_result("call-2", tool_name="other_tool"),
            ),
            id="other name",
        ),
        pytest.param((create_tool_result("call-1"),), id="one result is missing"),
        pytest.param(
            (
                create_tool_result("call-1"),
                create_tool_result("call-2"),
                create_tool_result("call-3"),
            ),
            id="one result too many",
        ),
    ],
)
def test_request_refuses_results_that_do_not_fit_the_calls(
    tool_results: tuple[LlmToolResult, ...],
) -> None:
    allure.dynamic.story(FLOW_STORY)
    results_message = LlmToolResultsMessage(tool_results=tool_results)

    with pytest.raises(ValueError, match="must fit the tool calls before them"):
        create_tool_request(FIRST_CALLS, results_message)


@pytest.mark.parametrize(
    "later_messages",
    [
        pytest.param(create_message_pair("call-1", "call-1"), id="in one message"),
        pytest.param(
            (*create_message_pair("call-1"), *create_message_pair("call-1")),
            id="in two messages",
        ),
    ],
)
def test_request_refuses_the_same_call_id_twice(
    later_messages: tuple[LlmMessage, ...],
) -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="call id can be used only once"):
        create_tool_request(*later_messages)


def test_request_accepts_a_call_of_a_tool_that_it_does_not_have() -> None:
    allure.dynamic.story(FLOW_STORY)
    # The model can invent a name. It gets an error result, so both messages
    # must be possible.
    tool_call = create_tool_call(tool_name="invented_tool")
    tool_result = LlmToolResult(
        call_id="call-1", tool_name="invented_tool", content="error", is_error=True
    )

    request = create_tool_request(
        LlmAssistantMessage(text="", tool_calls=(tool_call,)),
        LlmToolResultsMessage(tool_results=(tool_result,)),
    )

    assert len(request.messages) == 3


def test_request_can_forbid_tool_calls_in_the_last_round() -> None:
    allure.dynamic.story(FLOW_STORY)

    request = create_tool_request(FIRST_CALLS, FIRST_RESULTS, tool_calls_allowed=False)

    # The model still sees the tools, because its earlier calls name them.
    assert request.tools == (create_tool_definition(),)
    assert request.tool_calls_allowed is False


def test_request_refuses_allowed_tool_calls_without_tools() -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="allowed only with tools"):
        create_tool_request(tools=(), tool_calls_allowed=True)


def test_request_refuses_tool_messages_without_tools() -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="tool messages needs tools"):
        create_tool_request(
            FIRST_CALLS, FIRST_RESULTS, tools=(), tool_calls_allowed=False
        )


def test_request_refuses_two_tools_with_one_name() -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="tool name can be used only once"):
        create_tool_request(tools=(create_tool_definition(), create_tool_definition()))


def test_assistant_message_refuses_no_tool_call() -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="at least one tool call"):
        LlmAssistantMessage(text="Invented text", tool_calls=())


def test_result_with_tool_calls_keeps_them_in_order() -> None:
    allure.dynamic.story(FLOW_STORY)
    tool_calls = (create_tool_call("call-1"), create_tool_call("call-2"))

    result = _create_result(
        end_reason=LlmAnswerEndReason.TOOL_CALLS_REQUESTED, tool_calls=tool_calls
    )

    assert result.tool_calls == tool_calls


@pytest.mark.parametrize(
    "end_reason",
    [
        LlmAnswerEndReason.COMPLETE,
        LlmAnswerEndReason.OUTPUT_LIMIT_REACHED,
        LlmAnswerEndReason.REFUSED,
    ],
)
def test_result_refuses_tool_calls_with_another_end_reason(
    end_reason: LlmAnswerEndReason,
) -> None:
    allure.dynamic.story(FLOW_STORY)

    # So a call that the output limit cut off can never be run.
    with pytest.raises(ValueError, match="exactly with the end reason"):
        _create_result(end_reason=end_reason, tool_calls=(create_tool_call(),))


def test_result_refuses_requested_tool_calls_that_are_missing() -> None:
    allure.dynamic.story(FLOW_STORY)

    with pytest.raises(ValueError, match="exactly with the end reason"):
        _create_result(
            end_reason=LlmAnswerEndReason.TOOL_CALLS_REQUESTED, tool_calls=()
        )


def test_printed_tool_messages_show_no_content() -> None:
    allure.dynamic.story(PRIVACY_STORY)
    # The model writes the id, the name and the input, so each one can hold
    # text of a letter.
    tool_call = create_tool_call(
        INVENTED_TEXT, tool_name=INVENTED_TEXT, tool_input={"topic": INVENTED_TEXT}
    )
    tool_result = LlmToolResult(
        call_id=tool_call.call_id,
        tool_name=tool_call.tool_name,
        content=INVENTED_TEXT,
        is_error=False,
    )
    request = create_tool_request(
        LlmAssistantMessage(text=INVENTED_TEXT, tool_calls=(tool_call,)),
        LlmToolResultsMessage(tool_results=(tool_result,)),
    )
    result = _create_result(
        end_reason=LlmAnswerEndReason.TOOL_CALLS_REQUESTED, tool_calls=(tool_call,)
    )

    printed_objects = repr((request, result))

    assert INVENTED_TEXT not in printed_objects
    # The harmless values stay visible, so an error is still easy to find.
    assert "LlmToolCall()" in printed_objects
    assert "LlmToolResult(is_error=False)" in printed_objects


@pytest.mark.parametrize(
    ("result_call_ids", "expected_error"),
    [
        pytest.param([INVENTED_TEXT], "must fit the tool calls", id="missing result"),
        pytest.param([INVENTED_TEXT] * 2, "used only once", id="same call id twice"),
    ],
)
def test_refused_tool_messages_show_no_text_of_the_model_in_the_error(
    result_call_ids: list[str], expected_error: str
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    # Two calls with one invented id and one invented name.
    tool_calls = (create_tool_call(INVENTED_TEXT, tool_name=INVENTED_TEXT),) * 2
    tool_results = tuple(
        create_tool_result(call_id, tool_name=INVENTED_TEXT)
        for call_id in result_call_ids
    )

    with pytest.raises(ValueError, match=expected_error) as raised:
        create_tool_request(
            LlmAssistantMessage(text="", tool_calls=tool_calls),
            LlmToolResultsMessage(tool_results=tool_results),
        )

    assert INVENTED_TEXT not in str(raised.value)
