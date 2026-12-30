"""Unit tests: the two authority tools with a fake service (RAG §7.8)."""

from datetime import datetime
from uuid import UUID

import allure
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.authorities import service
from app.features.authorities.exceptions import AuthorityNotFoundError
from app.features.authorities.service import ActiveAuthority, ActiveAuthorityDetails
from app.features.authorities.tools import (
    GET_AUTHORITY_DETAILS_TOOL,
    LIST_AUTHORITIES_TOOL,
    AuthoritySource,
    GetAuthorityDetailsToolOutput,
    ListAuthoritiesToolOutput,
    ListedAuthority,
)
from app.features.knowledge.searchable_source_service import SearchableSource
from app.integrations.llm.tools import ToolErrorCode, ToolRunResult, run_tool
from tests.support.dummy_tools import (
    INVENTED_AUTHORITY_ID,
    INVENTED_LETTER_ID,
    TOOL_TIME,
    create_resources,
    create_scope,
)

pytestmark = [allure.feature("authorities")]

TOOL_STORY = "RAG §7.8"
INPUT_STORY = "SECURITY §10a.1"

INVALID_INPUT = ToolRunResult(output=None, error_code=ToolErrorCode.INVALID_TOOL_INPUT)


@pytest.fixture
def asked_authority_ids(monkeypatch: pytest.MonkeyPatch) -> list[UUID]:
    """Replace the service and give the list of ids that it was asked for."""
    asked_ids: list[UUID] = []

    async def list_one_authority(
        database_session: AsyncSession,
    ) -> list[ActiveAuthority]:
        return [
            ActiveAuthority(
                id=INVENTED_AUTHORITY_ID,
                display_name="Jobcenter",
                alternative_names=("Arbeitsagentur",),
                description="Erfunden",
            )
        ]

    async def get_details(
        database_session: AsyncSession,
        authority_id: UUID,
        *,
        embedding_model_name: str,
        now: datetime,
    ) -> ActiveAuthorityDetails:
        # Both values must come from the resources.
        assert (embedding_model_name, now) == ("fake/search-model", TOOL_TIME)
        asked_ids.append(authority_id)
        if authority_id != INVENTED_AUTHORITY_ID:
            raise AuthorityNotFoundError
        return ActiveAuthorityDetails(
            display_name="Jobcenter",
            alternative_names=("Arbeitsagentur",),
            description=None,
            searchable_sources=(
                SearchableSource(
                    title="Merkblatt", source_url=None, last_indexed_at=None
                ),
            ),
        )

    monkeypatch.setattr(service, "list_active_authorities", list_one_authority)
    monkeypatch.setattr(service, "get_active_authority_details", get_details)
    return asked_ids


async def test_list_authorities_gives_each_authority_with_its_names(
    asked_authority_ids: list[UUID],
) -> None:
    allure.dynamic.story(TOOL_STORY)

    result = await run_tool(
        LIST_AUTHORITIES_TOOL, {}, create_scope(), create_resources()
    )

    assert result == ToolRunResult(
        output=ListAuthoritiesToolOutput(
            authorities=(
                ListedAuthority(
                    id=INVENTED_AUTHORITY_ID,
                    display_name="Jobcenter",
                    alternative_names=("Arbeitsagentur",),
                    description="Erfunden",
                ),
            )
        ),
        error_code=None,
    )


async def test_list_authorities_refuses_an_unknown_field(
    asked_authority_ids: list[UUID],
) -> None:
    allure.dynamic.story(INPUT_STORY)

    result = await run_tool(
        LIST_AUTHORITIES_TOOL,
        {"is_active": False},
        create_scope(),
        create_resources(),
    )

    assert result == INVALID_INPUT


async def test_get_authority_details_gives_names_and_sources(
    asked_authority_ids: list[UUID],
) -> None:
    allure.dynamic.story(TOOL_STORY)

    # The scope has no authority: this tool takes the id from its input.
    result = await run_tool(
        GET_AUTHORITY_DETAILS_TOOL,
        {"authority_id": str(INVENTED_AUTHORITY_ID)},
        create_scope(authority_id=None),
        create_resources(),
    )

    assert asked_authority_ids == [INVENTED_AUTHORITY_ID]
    assert result == ToolRunResult(
        output=GetAuthorityDetailsToolOutput(
            display_name="Jobcenter",
            alternative_names=("Arbeitsagentur",),
            description=None,
            sources=(AuthoritySource(title="Merkblatt", source_url=None),),
        ),
        error_code=None,
    )


async def test_get_authority_details_turns_a_missing_authority_into_a_code(
    asked_authority_ids: list[UUID],
) -> None:
    allure.dynamic.story(TOOL_STORY)

    result = await run_tool(
        GET_AUTHORITY_DETAILS_TOOL,
        {"authority_id": str(INVENTED_LETTER_ID)},
        create_scope(),
        create_resources(),
    )

    assert result == ToolRunResult(output=None, error_code=ToolErrorCode.NOT_FOUND)


@pytest.mark.parametrize(
    "tool_input",
    [
        pytest.param({}, id="no id"),
        pytest.param({"authority_id": "Jobcenter"}, id="no UUID"),
        pytest.param(
            {"authority_id": str(INVENTED_AUTHORITY_ID), "letter_id": "1"},
            id="unknown field",
        ),
    ],
)
async def test_get_authority_details_refuses_a_wrong_input(
    asked_authority_ids: list[UUID], tool_input: dict[str, object]
) -> None:
    allure.dynamic.story(INPUT_STORY)

    result = await run_tool(
        GET_AUTHORITY_DETAILS_TOOL, tool_input, create_scope(), create_resources()
    )

    assert result == INVALID_INPUT
    assert asked_authority_ids == []
