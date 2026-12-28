"""Unit tests: the tool that changes the reply preview, with its holder.

The tool saves nothing and reads no database. It works on the holder, which the caller
creates new for each answer (T-256). Every text is invented.
"""

import logging
from typing import Any
from uuid import uuid4

import allure
import pytest

from app.core.reply_preview_holder import ReplyPreviewHolder
from app.features.replies.preview_change_forms import (
    ReplacedSentence,
    UpdateReplyPreviewToolInput,
)
from app.features.replies.tools import (
    UPDATE_REPLY_PREVIEW_TOOL,
    ReplyPreviewChangesRefusedToolOutput,
    UpdateReplyPreviewToolOutput,
)
from app.integrations.llm.tools import (
    StepTools,
    ToolErrorCode,
    ToolResourceOfOtherLetterError,
    ToolRunResult,
    ToolScopeMissingError,
    run_tool,
)
from tests.support.dummy_tools import (
    INVENTED_LETTER_ID,
    create_resources,
    create_scope,
)
from tests.support.llm_tool_messages import create_tool_call
from tests.support.tool_loop import (
    RecorderInMemory,
    ScriptedModel,
    ask_for_tools,
    create_loop_client,
    give_answer,
    run_loop,
)

pytestmark = [allure.feature("replies")]

TOOL_STORY = "RAG §7.8"
SCOPE_STORY = "SECURITY §10a.1"
PRIVACY_STORY = "SECURITY §15"

PAY = "আমি মাসে 60,00 € দেব।"
PREVIEW = f"উদ্দেশ্য: আমি উত্তর দিচ্ছি।\nবিষয়বস্তু: {PAY}\nসংযুক্তি: নেই"
QUESTION = "আপনার আয় কত?"
CHANGE_A: dict[str, object] = {"added_sentences": ["আমি কাজ করি।"]}
CHANGE_B: dict[str, object] = {"added_attachments": ["Mietvertrag"]}
WRONG_CHANGE: dict[str, object] = {"removed_sentences": ["আমি যাব।"]}
PREVIEW_WITH_A = PREVIEW.replace(PAY, f"{PAY} আমি কাজ করি।")
PREVIEW_WITH_A_AND_B = PREVIEW_WITH_A.replace("সংযুক্তি: নেই", "সংযুক্তি:\n- Mietvertrag")


def create_holder() -> ReplyPreviewHolder:
    return ReplyPreviewHolder(
        letter_id=INVENTED_LETTER_ID,
        preview_text=PREVIEW,
        open_questions=(QUESTION,),
        source_texts=("Frist: 15.01.2027", "ami 75 euro dite parbo"),
    )


async def run_preview_tool(
    holder: ReplyPreviewHolder | None, tool_input: dict[str, object]
) -> ToolRunResult:
    return await run_tool(
        UPDATE_REPLY_PREVIEW_TOOL,
        tool_input,
        create_scope(),
        create_resources(reply_preview_holder=holder),
    )


async def test_accepted_call_changes_the_holder_and_tells_only_that() -> None:
    allure.dynamic.story(TOOL_STORY)
    holder = create_holder()

    result = await run_preview_tool(
        holder, CHANGE_A | {"answered_questions": [QUESTION]}
    )

    assert result.output == UpdateReplyPreviewToolOutput(
        preview_text=PREVIEW_WITH_A, open_questions=()
    )
    assert (holder.preview_text, holder.open_questions) == (PREVIEW_WITH_A, ())
    assert result.build_text_for_model() == (
        '<tool_result>\n{"updated": true}\n</tool_result>'
    )


async def test_refused_call_leaves_the_holder_and_names_each_reason() -> None:
    allure.dynamic.story(TOOL_STORY)
    holder = create_holder()

    result = await run_preview_tool(
        holder,
        {
            "replaced_sentences": [
                {"old_sentence": PAY, "new_sentence": "আমি টাকা দেব।"}
            ],
            **WRONG_CHANGE,
            **CHANGE_B,
        },
    )

    # Another class than an accepted one, so the chat can never save it.
    assert isinstance(result.output, ReplyPreviewChangesRefusedToolOutput)
    assert result.build_text_for_model() == (
        '<tool_result>\n{"updated": false, "refused_changes": ['
        '{"change_list": "replaced_sentences", "position": 1, '
        '"reason": "values_missing", "missing_values": ["60,00"], '
        '"unnamed_values": []}, '
        '{"change_list": "removed_sentences", "position": 1, '
        '"reason": "old_text_not_found", "missing_values": [], '
        '"unnamed_values": []}]}\n</tool_result>'
    )
    assert (holder.preview_text, holder.open_questions) == (PREVIEW, (QUESTION,))


async def test_value_that_nobody_has_named_is_refused_with_the_value() -> None:
    allure.dynamic.story(TOOL_STORY)
    holder = create_holder()

    # To name a value as removed does not allow a new one.
    result = await run_preview_tool(
        holder,
        {
            "replaced_sentences": [
                {"old_sentence": PAY, "new_sentence": "আমি মাসে 80,00 € দেব।"}
            ],
            "removed_values": ["60,00", "80,00"],
        },
    )

    assert result.build_text_for_model() == (
        '<tool_result>\n{"updated": false, "refused_changes": ['
        '{"change_list": "replaced_sentences", "position": 1, '
        '"reason": "value_not_named", "missing_values": [], '
        '"unnamed_values": ["80,00"]}]}\n</tool_result>'
    )
    assert holder.preview_text == PREVIEW


async def test_value_of_the_new_message_reaches_the_preview() -> None:
    allure.dynamic.story(TOOL_STORY)
    holder = create_holder()
    new_sentence = "আমি মাসে 75,00 € দেব।"

    await run_preview_tool(
        holder,
        {
            "replaced_sentences": [{"old_sentence": PAY, "new_sentence": new_sentence}],
            "removed_values": ["60,00"],
        },
    )

    assert holder.preview_text == PREVIEW.replace(PAY, new_sentence)


async def test_letter_without_a_finished_preview_gives_not_found() -> None:
    allure.dynamic.story(TOOL_STORY)

    result = await run_preview_tool(None, CHANGE_A)

    assert result.error_code == ToolErrorCode.NOT_FOUND


async def test_holder_of_another_letter_is_never_changed() -> None:
    allure.dynamic.story(SCOPE_STORY)
    holder = create_holder()

    with pytest.raises(ToolResourceOfOtherLetterError):
        await run_tool(
            UPDATE_REPLY_PREVIEW_TOOL,
            CHANGE_A,
            create_scope(letter_id=uuid4()),
            create_resources(reply_preview_holder=holder),
        )

    assert holder.preview_text == PREVIEW


@pytest.mark.parametrize("missing_id", ["user_id", "letter_id"])
async def test_scope_needs_a_user_and_a_letter(missing_id: str) -> None:
    allure.dynamic.story(SCOPE_STORY)
    ids: dict[str, Any] = {missing_id: None}

    with pytest.raises(ToolScopeMissingError):
        await run_tool(
            UPDATE_REPLY_PREVIEW_TOOL,
            CHANGE_A,
            create_scope(**ids),
            create_resources(reply_preview_holder=create_holder()),
        )


@pytest.mark.parametrize(
    "tool_input",
    [
        pytest.param({"preview_text": PREVIEW}, id="old form of the tool"),
        pytest.param({"letter_id": str(INVENTED_LETTER_ID)}, id="letter"),
        pytest.param({"added_sentences": "আমি আসব।"}, id="text and no list"),
        pytest.param({"replaced_sentences": [{"old_sentence": PAY}]}, id="half a pair"),
        pytest.param(
            {
                "replaced_sentences": [
                    {"old_sentence": PAY, "new_sentence": PAY, "user_id": "1"}
                ]
            },
            id="extra field in a pair",
        ),
    ],
)
async def test_input_of_another_form_is_refused(tool_input: dict[str, object]) -> None:
    allure.dynamic.story(TOOL_STORY)
    holder = create_holder()

    result = await run_preview_tool(holder, tool_input)

    assert result.error_code == ToolErrorCode.INVALID_TOOL_INPUT
    assert holder.preview_text == PREVIEW


async def test_no_text_stands_in_repr_or_in_a_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    pair = {"old_sentence": PAY, "new_sentence": "আমি টাকা দেব।"}
    holder = create_holder()

    with caplog.at_level(logging.DEBUG, logger="app"):
        refused = await run_preview_tool(holder, {"replaced_sentences": [pair]})
        unnamed = await run_preview_tool(
            holder, {"added_sentences": ["আমি 80,00 € পাই।"]}
        )
        accepted = await run_preview_tool(holder, CHANGE_A)

    tool_input = UpdateReplyPreviewToolInput.model_validate(
        {"replaced_sentences": [pair], "removed_values": ["60,00"]}
    )
    printed = " ".join(
        f"{value!r} {value}"
        for value in (
            tool_input,
            tool_input.replaced_sentences,
            ReplacedSentence.model_validate(pair),
            refused,
            refused.output,
            getattr(refused.output, "refused_changes", None),
            unnamed,
            getattr(unnamed.output, "refused_changes", None),
            accepted,
            accepted.output,
            holder,
            [vars(record) for record in caplog.records],
        )
    )
    assert "ReplacedSentence" in printed
    for text in ("আমি", "60,00", "উদ্দেশ্য", "80,00", "Frist", "euro"):
        assert text not in printed


@pytest.mark.parametrize(
    ("calls", "expected_preview", "expected_kinds"),
    [
        pytest.param(
            [CHANGE_A, CHANGE_B], PREVIEW_WITH_A_AND_B, [True, True], id="a-b"
        ),
        # The repeated call is refused, and the change B is not lost.
        pytest.param(
            [CHANGE_A, CHANGE_B, CHANGE_A],
            PREVIEW_WITH_A_AND_B,
            [True, True, False],
            id="a-b-a",
        ),
        pytest.param([CHANGE_A, CHANGE_A], PREVIEW_WITH_A, [True, False], id="a-a"),
        pytest.param(
            [WRONG_CHANGE, CHANGE_A], PREVIEW_WITH_A, [False, True], id="wrong-a"
        ),
        pytest.param(
            [CHANGE_A, WRONG_CHANGE], PREVIEW_WITH_A, [True, False], id="a-wrong"
        ),
    ],
)
@pytest.mark.parametrize("in_one_answer", [True, False])
async def test_last_accepted_call_holds_all_changes_of_the_loop(
    calls: list[dict[str, object]],
    expected_preview: str,
    expected_kinds: list[bool],
    in_one_answer: bool,
) -> None:
    allure.dynamic.story(TOOL_STORY)
    tool_calls = [
        create_tool_call(
            f"call-{number}", tool_name="update_reply_preview", tool_input=call
        )
        for number, call in enumerate(calls)
    ]
    steps = (
        [ask_for_tools(*tool_calls)]
        if in_one_answer
        else [ask_for_tools(tool_call) for tool_call in tool_calls]
    )

    result = await run_loop(
        create_loop_client(ScriptedModel([*steps, give_answer()])),
        StepTools(tools=(UPDATE_REPLY_PREVIEW_TOOL,)),
        RecorderInMemory(),
        resources=create_resources(reply_preview_holder=create_holder()),
    )

    outputs = [run.output for run in result.tool_runs]
    accepted = [
        output for output in outputs if isinstance(output, UpdateReplyPreviewToolOutput)
    ]
    assert [
        isinstance(output, UpdateReplyPreviewToolOutput) for output in outputs
    ] == expected_kinds
    assert accepted[-1].preview_text == expected_preview
