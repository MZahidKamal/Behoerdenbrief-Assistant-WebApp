"""Unit tests: the values that `add_llm_tool_call` works out itself (T-158).

The database also refuses a wrong combination of these values. These tests need
no database, so they show that the repository itself writes the right ones.
"""

from typing import cast

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.transactions.constants import ToolCallerType
from app.features.transactions.models import LlmToolCall
from app.features.transactions.repository import NewLlmToolCall, add_llm_tool_call
from app.integrations.llm.tools import ToolErrorCode

pytestmark = [allure.feature("transactions")]


class _RecordingSession:
    # Takes the place of the session and sends nothing to a database.
    async def flush(self) -> None:
        pass

    def add(self, row: object) -> None:
        pass


async def _add_local_mcp_call(
    *, tool_name: str | None, error_code: ToolErrorCode | None
) -> LlmToolCall:
    return await add_llm_tool_call(
        cast(AsyncSession, _RecordingSession()),
        NewLlmToolCall(
            caller_type=ToolCallerType.MCP_LOCAL,
            transaction_id=None,
            mcp_access_token_id=None,
            operation_type=None,
            tool_name=tool_name,
            round_number=None,
            error_code=error_code,
            duration_milliseconds=5,
        ),
    )


async def test_add_llm_tool_call_writes_unknown_tool_when_name_is_none() -> None:
    allure.dynamic.story("SECURITY §10a.1")

    llm_tool_call = await _add_local_mcp_call(
        tool_name=None, error_code=ToolErrorCode.UNKNOWN_TOOL
    )

    assert llm_tool_call.tool_name == "unknown_tool"


async def test_add_llm_tool_call_keeps_the_name_of_a_known_tool() -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    llm_tool_call = await _add_local_mcp_call(
        tool_name="look_up_topic", error_code=ToolErrorCode.NOT_FOUND
    )

    assert llm_tool_call.tool_name == "look_up_topic"


async def test_add_llm_tool_call_sets_succeeded_when_there_is_no_error() -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    llm_tool_call = await _add_local_mcp_call(
        tool_name="look_up_topic", error_code=None
    )

    assert llm_tool_call.succeeded is True


@pytest.mark.parametrize("error_code", list(ToolErrorCode))
async def test_add_llm_tool_call_sets_not_succeeded_when_there_is_an_error(
    error_code: ToolErrorCode,
) -> None:
    allure.dynamic.story("DATA_MODEL §3.4")

    llm_tool_call = await _add_local_mcp_call(tool_name=None, error_code=error_code)

    assert llm_tool_call.succeeded is False
