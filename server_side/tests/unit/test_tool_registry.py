"""Unit tests for the registry of all AI tools."""

from pathlib import Path
from types import ModuleType

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.tools import run_tool
from app.tool_registry import (
    TOOL_MODULES,
    ToolRegistry,
    collect_tools,
    tool_registry,
)
from tests.support.dummy_tools import (
    create_look_up_topic_tool,
    create_read_own_note_tool,
    create_scope,
)

pytestmark = [allure.feature("server")]

# The rules these tests check (RULES §10.3).
REGISTRY_STORY = "ARCHITECTURE §7.11"
SCOPE_STORY = "SECURITY §10a.1"
MCP_STORY = "SECURITY §10a.2"

PUBLIC_TOOL = create_look_up_topic_tool()
USER_SCOPED_TOOL = create_read_own_note_tool()


def _create_registry() -> ToolRegistry:
    # The chat has both tools, the recognition has only the public one.
    return ToolRegistry(
        tools=[PUBLIC_TOOL, USER_SCOPED_TOOL],
        tool_names_by_step={
            PromptStep.REPLY_CHAT_ANSWER: ("read_own_note", "look_up_topic"),
            PromptStep.AUTHORITY_RECOGNITION: ("look_up_topic",),
        },
    )


def _find_tool_module_names(app_folder: Path) -> set[str]:
    return {
        ".".join(("app", *path.relative_to(app_folder).with_suffix("").parts))
        for path in app_folder.glob("features/*/tools.py")
    }


def test_registry_gives_a_step_its_tools_in_the_given_order() -> None:
    allure.dynamic.story(REGISTRY_STORY)

    step_tools = _create_registry().get_step_tools(PromptStep.REPLY_CHAT_ANSWER)

    assert step_tools.tools == (USER_SCOPED_TOOL, PUBLIC_TOOL)


def test_registry_gives_no_tool_to_a_step_without_tools() -> None:
    allure.dynamic.story(REGISTRY_STORY)

    step_tools = _create_registry().get_step_tools(PromptStep.EXPLANATION)

    assert step_tools.tools == ()


def test_step_does_not_find_a_tool_of_another_step() -> None:
    allure.dynamic.story(SCOPE_STORY)
    registry = _create_registry()

    recognition_tools = registry.get_step_tools(PromptStep.AUTHORITY_RECOGNITION)
    chat_tools = registry.get_step_tools(PromptStep.REPLY_CHAT_ANSWER)

    assert recognition_tools.find_tool("read_own_note") is None
    assert chat_tools.find_tool("read_own_note") is USER_SCOPED_TOOL


async def test_tool_that_a_step_found_can_be_run() -> None:
    allure.dynamic.story(REGISTRY_STORY)
    step_tools = _create_registry().get_step_tools(PromptStep.AUTHORITY_RECOGNITION)

    tool = step_tools.find_tool("look_up_topic")
    assert tool is not None
    result = await run_tool(tool, {"topic": "a"}, create_scope(), AsyncSession())

    assert result.build_text_for_model() == (
        '<tool_result>\n{"text": "Invented rule"}\n</tool_result>'
    )


def test_registry_gives_only_public_tools_for_mcp() -> None:
    allure.dynamic.story(MCP_STORY)

    assert _create_registry().get_public_tools() == (PUBLIC_TOOL,)


def test_registry_gives_a_public_tool_for_mcp_that_no_step_uses() -> None:
    allure.dynamic.story(MCP_STORY)

    # Only the mark decides, not the lists of the steps.
    registry = ToolRegistry(tools=[PUBLIC_TOOL], tool_names_by_step={})

    assert registry.get_public_tools() == (PUBLIC_TOOL,)


def test_registry_refuses_two_tools_with_one_name() -> None:
    allure.dynamic.story(REGISTRY_STORY)

    with pytest.raises(ValueError, match="look_up_topic is used twice"):
        ToolRegistry(
            tools=[PUBLIC_TOOL, create_look_up_topic_tool()], tool_names_by_step={}
        )


def test_registry_refuses_a_step_with_an_unknown_tool() -> None:
    allure.dynamic.story(REGISTRY_STORY)

    with pytest.raises(ValueError, match="reply_chat_answer.*read_own_note"):
        ToolRegistry(
            tools=[PUBLIC_TOOL],
            tool_names_by_step={PromptStep.REPLY_CHAT_ANSWER: ("read_own_note",)},
        )


def test_registry_refuses_the_same_tool_twice_in_a_step() -> None:
    allure.dynamic.story(REGISTRY_STORY)

    with pytest.raises(ValueError, match="look_up_topic is used twice"):
        ToolRegistry(
            tools=[PUBLIC_TOOL],
            tool_names_by_step={
                PromptStep.REPLY_CHAT_ANSWER: ("look_up_topic", "look_up_topic")
            },
        )


def test_collect_tools_finds_every_tool_of_every_module() -> None:
    allure.dynamic.story(REGISTRY_STORY)
    first_module = ModuleType("first_invented_module")
    second_module = ModuleType("second_invented_module")
    vars(first_module).update(public_tool=PUBLIC_TOOL, other_value="no tool")
    vars(second_module).update(user_scoped_tool=USER_SCOPED_TOOL)

    collected_tools = collect_tools((first_module, second_module))

    assert collected_tools == (PUBLIC_TOOL, USER_SCOPED_TOOL)


def test_real_registry_has_no_tool_yet() -> None:
    allure.dynamic.story(REGISTRY_STORY)

    # The task that adds the first tool replaces this test.
    assert tool_registry.get_public_tools() == ()
    assert all(tool_registry.get_step_tools(step).tools == () for step in PromptStep)


def test_registry_collects_the_tools_module_of_every_feature() -> None:
    allure.dynamic.story(REGISTRY_STORY)
    app_folder = Path(__file__).parents[2] / "app"
    assert (app_folder / "features").is_dir()

    # Act: a tool that nobody collects would be missing without any error.
    module_names = _find_tool_module_names(app_folder)

    # Assert
    assert module_names <= {module.__name__ for module in TOOL_MODULES}


def test_search_for_tools_modules_finds_a_new_file(tmp_path: Path) -> None:
    allure.dynamic.story(REGISTRY_STORY)
    # No feature has tools yet, so this proves that the test above can fail.
    tools_file = tmp_path / "features" / "invented_feature" / "tools.py"
    tools_file.parent.mkdir(parents=True)
    tools_file.touch()

    module_names = _find_tool_module_names(tmp_path)

    assert module_names == {"app.features.invented_feature.tools"}
