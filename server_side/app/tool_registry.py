"""The registry: all AI tools of the app, and which step can use which tool.

A feature defines its tools in its `tools.py`. A task that adds a tool does two
things here: it adds the module to `TOOL_MODULES`, and it adds the tool name to
its step in `TOOL_NAMES_BY_STEP`. Every mistake stops the start of the app.

A service never imports this file. This file imports the `tools.py` files, and
they import their services, so the imports would run in a circle. The Celery
task takes the tools of its step from here and passes them to the service. The
MCP server takes the public tools from here (ARCHITECTURE §7.11, §7.12).
"""

from collections.abc import Iterable, Mapping
from types import ModuleType
from typing import Final

from app.features.authorities import tools as authorities_tools
from app.features.knowledge import tools as knowledge_tools
from app.features.letters import tools as letters_tools
from app.features.replies import tools as replies_tools
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.tools import (
    AnyToolDefinition,
    StepTools,
    ToolDefinition,
    ToolExposure,
    check_tool_names_are_unique,
)

# The `tools.py` of every feature with tools. A test finds a missing one.
TOOL_MODULES: Final[tuple[ModuleType, ...]] = (
    authorities_tools,
    knowledge_tools,
    letters_tools,
    replies_tools,
)

# The tools of each step (SECURITY §10a.1). A step that is not here has none.
TOOL_NAMES_BY_STEP: Final[Mapping[PromptStep, tuple[str, ...]]] = {
    PromptStep.AUTHORITY_RECOGNITION: ("list_authorities", "get_authority_details"),
    PromptStep.REPLY_CHAT_ANSWER: (
        "search_official_sources",
        "get_letter_details",
        "update_reply_preview",
    ),
    PromptStep.EXPLANATION_CHAT: ("search_official_sources", "get_letter_details"),
}


class ToolRegistry:
    """All tools, the tools of each step and the public tools for MCP."""

    def __init__(
        self,
        *,
        tools: Iterable[AnyToolDefinition],
        tool_names_by_step: Mapping[PromptStep, tuple[str, ...]],
    ) -> None:
        self._tools = tuple(tools)
        check_tool_names_are_unique(self._tools)
        tools_by_name = {tool.name: tool for tool in self._tools}

        # Build every step now, so a wrong name is found at the start and not
        # in the middle of a letter.
        self._step_tools: dict[PromptStep, StepTools] = {}
        for prompt_step, tool_names in tool_names_by_step.items():
            unknown_names = [name for name in tool_names if name not in tools_by_name]
            if unknown_names:
                raise ValueError(
                    f"The step {prompt_step} has unknown tools: "
                    + ", ".join(unknown_names)
                )
            self._step_tools[prompt_step] = StepTools(
                tools=tuple(tools_by_name[name] for name in tool_names)
            )

    def get_step_tools(self, prompt_step: PromptStep) -> StepTools:
        """Give the tools of one step.

        Args:
            prompt_step: The step that calls the model.

        Returns:
            Only the tools of this step; an empty list for a step without any.
        """
        return self._step_tools.get(prompt_step, StepTools(tools=()))

    def get_public_tools(self) -> tuple[AnyToolDefinition, ...]:
        """Give the tools for the MCP server.

        The mark of each tool decides. There is no second list of names that
        could be wrong (SECURITY §10a.2).

        Returns:
            Every public tool, never a user-scoped one.
        """
        return tuple(
            tool for tool in self._tools if tool.exposure == ToolExposure.PUBLIC
        )


def collect_tools(tool_modules: Iterable[ModuleType]) -> tuple[AnyToolDefinition, ...]:
    """Find every tool definition in the given modules.

    Args:
        tool_modules: The `tools.py` modules of the features.

    Returns:
        All tools. A tool needs no list in its own module, so nobody can
        forget to add it there.
    """
    return tuple(
        value
        for tool_module in tool_modules
        for value in vars(tool_module).values()
        if isinstance(value, ToolDefinition)
    )


tool_registry: Final = ToolRegistry(
    tools=collect_tools(TOOL_MODULES), tool_names_by_step=TOOL_NAMES_BY_STEP
)
