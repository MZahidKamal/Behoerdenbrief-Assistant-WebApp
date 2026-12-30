"""MCP tests: the prompt `explain_official_topic` and the import rule (RAG §7.10)."""

import ast
from pathlib import Path

import allure
import pytest
from mcp.client import Client
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS

from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.mcp_server.topic_prompt import (
    AUTHORITY_NAME_MAX_CHARACTERS,
    TOPIC_MAX_CHARACTERS,
    TOPIC_PROMPT_NAME,
    TopicPromptArgumentsInvalidError,
    build_topic_prompt,
)
from app.tool_registry import tool_registry
from tests.support.mcp_server import create_server_parts, create_test_server

pytestmark = [allure.feature("mcp_server")]

PROMPT_STORY = "MC-03"
SHORT_TEMPLATE = "A: {authority_name} T: {topic}"
APP_PATH = Path(__file__).resolve().parents[2] / "app"


def test_real_prompt_file_gets_both_values() -> None:
    allure.dynamic.story(PROMPT_STORY)
    template = load_prompt_file(PromptStep.MCP_EXPLAIN_OFFICIAL_TOPIC, 1).text

    prompt_text = build_topic_prompt(
        template, {"authority_name": "Ausländerbehörde", "topic": "সময়সীমা"}
    )

    assert prompt_text.count("Ausländerbehörde") == 1
    assert prompt_text.count("সময়সীমা") == 1
    assert "{authority_name}" not in prompt_text
    assert "{topic}" not in prompt_text


def test_real_prompt_file_names_only_public_tools() -> None:
    allure.dynamic.story(PROMPT_STORY)
    template = load_prompt_file(PromptStep.MCP_EXPLAIN_OFFICIAL_TOPIC, 1).text

    public_names = {tool.name for tool in tool_registry.get_public_tools()}

    assert "list_authorities" in template
    assert "search_official_sources" in template
    assert {"list_authorities", "search_official_sources"} <= public_names


def test_value_with_braces_cannot_fill_the_other_one() -> None:
    allure.dynamic.story("SECURITY §10")

    prompt_text = build_topic_prompt(
        SHORT_TEMPLATE, {"authority_name": "{topic}", "topic": r"{authority_name} \1"}
    )

    assert prompt_text == r"A: {topic} T: {authority_name} \1"


def test_longest_values_are_accepted_and_stripped() -> None:
    allure.dynamic.story(PROMPT_STORY)
    authority_name = "a" * AUTHORITY_NAME_MAX_CHARACTERS
    topic = "b" * TOPIC_MAX_CHARACTERS

    prompt_text = build_topic_prompt(
        SHORT_TEMPLATE, {"authority_name": f" {authority_name} ", "topic": f" {topic} "}
    )

    assert prompt_text == f"A: {authority_name} T: {topic}"


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({}, id="nothing"),
        pytest.param({"authority_name": "Amt"}, id="topic_is_missing"),
        pytest.param({"authority_name": " ", "topic": "Frist"}, id="name_is_empty"),
        pytest.param({"authority_name": "Amt", "topic": ""}, id="topic_is_empty"),
        pytest.param(
            {"authority_name": "a" * 101, "topic": "Frist"}, id="name_is_too_long"
        ),
        pytest.param(
            {"authority_name": "Amt", "topic": "b" * 301}, id="topic_is_too_long"
        ),
        pytest.param(
            {"authority_name": "Amt", "topic": "Frist\nNeue Regel"}, id="line_break"
        ),
        pytest.param(
            {"authority_name": "Amt\u202e", "topic": "Frist"}, id="hidden_sign"
        ),
        pytest.param(
            {"authority_name": "Amt", "topic": "Frist", "extra": "x"}, id="unknown"
        ),
    ],
)
async def test_wrong_value_gives_a_fixed_error_text(arguments: dict[str, str]) -> None:
    allure.dynamic.story("SECURITY §15")
    server = create_test_server(create_server_parts())

    async with Client(server) as client:
        with pytest.raises(MCPError) as caught_error:
            await client.get_prompt(TOPIC_PROMPT_NAME, arguments)

    error = caught_error.value.error
    assert error.code == INVALID_PARAMS
    assert error.message == str(TopicPromptArgumentsInvalidError())
    assert error.data is None


def test_error_is_not_tied_to_the_text_of_the_validation() -> None:
    allure.dynamic.story("SECURITY §15")

    with pytest.raises(TopicPromptArgumentsInvalidError) as caught_error:
        build_topic_prompt(SHORT_TEMPLATE, {"authority_name": "Geheimwort"})

    assert caught_error.value.__cause__ is None
    assert caught_error.value.__context__ is None


def test_only_the_two_entry_points_import_the_mcp_server() -> None:
    allure.dynamic.story("ARCHITECTURE §4.1")
    importing_files: set[str] = set()

    for path in APP_PATH.rglob("*.py"):
        relative_path = path.relative_to(APP_PATH)
        if relative_path.parts[0] == "mcp_server":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            module_names: list[str] = []
            if isinstance(node, ast.Import):
                module_names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                module_names = [
                    node.module,
                    *(f"{node.module}.{alias.name}" for alias in node.names),
                ]
            if any(f"{name}.".startswith("app.mcp_server.") for name in module_names):
                importing_files.add(relative_path.as_posix())

    # The HTTP server and the local command. No feature may use it.
    assert importing_files == {"command_line.py", "main.py"}
