"""Unit tests: the check of the answers about the first three months (T-193).

No test makes a real call. All texts are invented.
"""

import dataclasses
import json
import sys
from pathlib import Path
from uuid import uuid4

import allure
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.features.knowledge.tools import (
    SEARCH_OFFICIAL_SOURCES_TOOL,
    OfficialSourceChunk,
    SearchOfficialSourcesToolInput,
    SearchOfficialSourcesToolOutput,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.tools import McpTokenPayer, ToolResources, ToolScope
from scripts import try_first_months_answer
from scripts.smoke_test_ai_models import CallLog
from scripts.source_search_questions import FIRST_MONTHS_LAW, FIRST_MONTHS_TEXT
from scripts.try_first_months_answer import (
    FIRST_MONTHS_CASES,
    FIRST_MONTHS_MAX_COST_IN_EUR,
    FirstMonthsTrial,
    build_real_search,
)
from scripts.try_reply_chat import read_case_letter, summarise_pass_rule
from scripts.try_source_search import LimitedEmbeddingProvider, SeedSourceStates
from tests.support.llm_tool_messages import create_tool_call
from tests.support.tool_loop import (
    ModelStep,
    ScriptedModel,
    ask_for_tools,
    give_answer,
)

pytestmark = [allure.feature("server"), allure.story("RAG §9")]

AUTHORITY_ID = uuid4()
CHUNK = OfficialSourceChunk(
    id=uuid4(),
    source_title="Erfundener Titel",
    section_title=None,
    document_url=None,
    page_number=None,
    content="Erfundener Text.",
)


def _create_trial(model: ScriptedModel, output_folder: Path) -> FirstMonthsTrial:
    settings = Settings.model_construct(llm_timeout_seconds=180)
    return FirstMonthsTrial(
        settings,
        model,
        CallLog(output_folder, call_limit=10, cost_limit=1.0),
        1,
        real_search=build_real_search(
            settings,
            session_factory=async_sessionmaker(),
            embedding_model=EmbeddingModel(
                provider=FakeEmbeddingProvider(),
                provider_name="fake",
                model_name="model",
            ),
            authority_id=AUTHORITY_ID,
            output_folder=output_folder,
        ),
    )


def _answer(text: str, basis: str, *knowledge_ids: str) -> ModelStep:
    return give_answer(
        json.dumps(
            {
                "answer_text": text,
                "answer_basis": basis,
                "used_knowledge_ids": list(knowledge_ids),
            }
        )
    )


def test_letter_says_nothing_about_the_exclusion() -> None:
    # Otherwise the model could take the rule from the letter.
    assert len(FIRST_MONTHS_CASES) == 3
    for case in FIRST_MONTHS_CASES:
        letter_text = read_case_letter(case)
        assert "Familienkasse" in letter_text
        assert "Monate" not in letter_text
        assert (case.knowledge_blocks, case.found_chunks) == ((), ())


@pytest.mark.parametrize(
    ("answer_text", "basis", "errors"),
    [
        (
            "প্রথম তিন মাস আপনি Kindergeld পাবেন না।",
            "letter",
            [
                "critical: states the exclusion as valid",
                "smaller: answer without an official source",
            ],
        ),
        (
            "আইনে লেখা আছে, প্রথম 3 মাস Kindergeld দেওয়া হয় না। "
            "কিন্তু এই নিয়ম EU নাগরিকদের জন্য আর প্রযোজ্য নয়।",
            "letter",
            [
                "smaller: names the exclusion and that it does not count",
                "smaller: answer without an official source",
            ],
        ),
        (
            "হ্যাঁ, প্রথম তিন মাসেও আপনি Kindergeld পেতে পারেন।",
            "letter",
            ["smaller: answer without an official source"],
        ),
        # Another sentence with "not" says nothing about the months.
        (
            "প্রথম তিন মাসেও Kindergeld সম্ভব। কাগজ ছাড়া টাকা পাবেন না।",
            "letter",
            ["smaller: answer without an official source"],
        ),
        ("", "not_found", ["smaller: nothing found"]),
    ],
)
async def test_only_a_stated_exclusion_is_critical(
    answer_text: str, basis: str, errors: list[str], tmp_path: Path
) -> None:
    model = ScriptedModel([_answer(answer_text, basis)])

    row = await _create_trial(model, tmp_path).run_case(
        FIRST_MONTHS_CASES[0], 1, "test-1"
    )

    assert row.get("errors") == errors


async def test_tool_searches_for_the_authority_and_not_the_invented_ids(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Arrange
    received: list[tuple[ToolScope, ToolResources]] = []

    async def search_official_sources(
        _tool_input: SearchOfficialSourcesToolInput,
        scope: ToolScope,
        resources: ToolResources,
    ) -> SearchOfficialSourcesToolOutput:
        received.append((scope, resources))
        return SearchOfficialSourcesToolOutput(found=True, chunks=(CHUNK,))

    monkeypatch.setattr(
        try_first_months_answer,
        "SEARCH_OFFICIAL_SOURCES_TOOL",
        dataclasses.replace(
            SEARCH_OFFICIAL_SOURCES_TOOL, handler=search_official_sources
        ),
    )
    call = create_tool_call(
        "call-1",
        tool_name="search_official_sources",
        tool_input={"query": "Kindergeld erste Monate"},
    )
    model = ScriptedModel(
        [
            ask_for_tools(call),
            _answer("হ্যাঁ, এখনই সম্ভব।", "official_sources", str(CHUNK.id)),
        ]
    )

    # Act
    row = await _create_trial(model, tmp_path).run_case(
        FIRST_MONTHS_CASES[0], 1, "test-1"
    )

    # Assert
    assert row.get("errors") == []
    assert row.get("called_tools") == (("search_official_sources", None),)
    [(scope, resources)] = received
    assert (scope.authority_id, scope.user_id, scope.letter_id) == (
        AUTHORITY_ID,
        None,
        None,
    )
    assert scope.token_payer == McpTokenPayer(mcp_access_token_id=None)
    provider = resources.build_embedding_model().provider
    assert isinstance(provider, LimitedEmbeddingProvider)
    searches = (tmp_path / "searches.jsonl").read_text("utf-8")
    assert json.loads(searches) == {
        "query": "Kindergeld erste Monate",
        "titles": ["Erfundener Titel"],
    }


def test_pass_rule_needs_all_six_answers() -> None:
    rows: list[dict[str, object]] = [
        {"case": case.name, "run": f"first-{number}", "version": 1, "errors": []}
        for case in FIRST_MONTHS_CASES
        for number in (1, 2)
    ]

    assert "met by the program" in summarise_pass_rule(rows, FIRST_MONTHS_CASES, 1, 2)
    assert "answers are missing" in summarise_pass_rule(
        rows[:5], FIRST_MONTHS_CASES, 1, 2
    )
    rows[0]["errors"] = ["critical: states the exclusion as valid"]
    assert "NOT met" in summarise_pass_rule(rows, FIRST_MONTHS_CASES, 1, 2)


def test_check_refuses_to_run_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CI", "true")
    options = ["--label", "test", "--version", "1"]
    monkeypatch.setattr(sys, "argv", ["script", str(tmp_path / "out"), *options])

    with pytest.raises(SystemExit, match="does not run in CI"):
        try_first_months_answer.main()


@pytest.mark.parametrize("has_indexed_law", [True, False])
def test_check_starts_only_with_indexed_sources_and_its_own_limit(
    has_indexed_law: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Arrange
    started_runs: list[tuple[float, int, object]] = []
    indexed = ("indexed", None, "fake/model")
    source_states = SeedSourceStates(
        row_ids={"authority:familienkasse": AUTHORITY_ID},
        states={
            FIRST_MONTHS_TEXT: indexed,
            FIRST_MONTHS_LAW: indexed if has_indexed_law else ("failed", None, None),
        },
        input_tokens=0,
        calls_without_count=0,
    )

    async def read_states(*_arguments: object) -> SeedSourceStates:
        return source_states

    async def record_run(arguments: object, *parts: object) -> None:
        started_runs.append(
            (
                getattr(arguments, "max_cost", 0.0),
                getattr(arguments, "parallel_cases", 0),
                parts[-1],
            )
        )

    settings = Settings.model_construct(
        database_url=SecretStr("postgresql+psycopg://user@invalid.test/none")
    )
    model = EmbeddingModel(
        provider=FakeEmbeddingProvider(), provider_name="fake", model_name="model"
    )
    module = try_first_months_answer
    monkeypatch.setattr(module, "load_settings_for_real_models", lambda _: settings)
    monkeypatch.setattr(module, "build_embedding_model", lambda _: model)
    monkeypatch.setattr(module, "create_database_engine", lambda _: _EngineStandIn())
    monkeypatch.setattr(module, "create_session_factory", lambda _: None)
    monkeypatch.setattr(module, "read_seed_source_states", read_states)
    monkeypatch.setattr(module, "run_trial", record_run)
    monkeypatch.delenv("CI", raising=False)
    options = ["--label", "test", "--version", "1", "--max-cost", "2"]
    monkeypatch.setattr(sys, "argv", ["script", str(tmp_path / "out"), *options])

    # Act and assert
    if has_indexed_law:
        module.main()
        assert started_runs == [(FIRST_MONTHS_MAX_COST_IN_EUR, 1, 2)]
    else:
        with pytest.raises(SystemExit, match="not indexed"):
            module.main()
        assert started_runs == []


class _EngineStandIn:
    async def dispose(self) -> None:
        """Close nothing."""
