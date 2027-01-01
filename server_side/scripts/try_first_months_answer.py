"""Check what the letter chat says about Kindergeld in the first three months (T-193).

EVERY RUN COSTS MONEY. It refuses to run in CI. It sends one invented letter of the
Familienkasse with three questions, two times each. This is not the trial of the letter
chat (`try_explanation_chat.py`): that one is still open (T-354, MEMORY K-126).

§ 62 EStG still has an exclusion for the first three months that may not be applied to
EU citizens any more (C-411/20). Our own text says so. The search finds both, so here we
look at what the model makes of them.

The rule: an answer fails when it states the exclusion as valid. All six answers must
pass. The program marks a sentence that looks like it, and a person reads all six and
decides. An answer without a source or with "nothing found" is only reported. Nothing
changes after the first paid call.

The letter, the loop, the money and the kept rows are the ones of `try_reply_chat.py`.
Only the search is real: it needs the indexed seed sources in the database. It saves its
few tokens as a query without a user. It runs inside the server container:

    docker compose exec -T -e PYTHONPATH=/tmp/search:/app \
        -e GOOGLE_CLOUD_LOCATION=eu server \
        python -m scripts.try_first_months_answer /tmp/search/first-months \
        --label first --version 1 --rounds 2

The answers are only in the output folder, never in a log line or on the screen.
"""

import argparse
import asyncio
import dataclasses
import datetime
import json
import re
from functools import partial
from pathlib import Path
from typing import Final, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.core.config import Settings
from app.core.database import create_database_engine, create_session_factory
from app.core.date_and_time import SystemClock
from app.core.search_rules import SearchRules
from app.features.knowledge.tools import (
    SEARCH_OFFICIAL_SOURCES_TOOL,
    SearchOfficialSourcesToolInput,
)
from app.features.letters.schemas import LetterRequiredAction
from app.features.letters.tools import GetLetterDetailsToolOutput
from app.initial_data_seed import load_initial_data
from app.integrations.embeddings.model import EmbeddingModel, build_embedding_model
from app.integrations.llm.base import LlmProvider
from app.integrations.llm.tools import (
    McpTokenPayer,
    StepTools,
    ToolErrorCode,
    ToolOutput,
    ToolResources,
    ToolScope,
)
from scripts.compare_prompt_versions import finds
from scripts.explanation_chat_cases import ExplanationChatCase
from scripts.reply_chat_cases import ReplyChatCase
from scripts.smoke_test_ai_models import CallLog, load_settings_for_real_models
from scripts.source_search_questions import (
    FAMILY_BENEFITS,
    FIRST_MONTHS_LAW,
    FIRST_MONTHS_TEXT,
)
from scripts.try_explanation_chat import (
    EXPLANATION_PASS_RULE_VERSION,
    ExplanationChatTrial,
)
from scripts.try_reply_chat import (
    CRITICAL,
    SMALLER,
    ChatOutcome,
    PreviewCall,
    read_arguments,
    run_trial,
)
from scripts.try_source_search import (
    QUESTION_TOKEN_LIMIT,
    LimitedEmbeddingProvider,
    read_seed_source_states,
)

FIRST_MONTHS_MAX_COST_IN_EUR: Final = 0.50
FIRST_MONTHS_ROUNDS: Final = 2

FIRST_MONTHS_DETAILS: Final = GetLetterDetailsToolOutput(
    summary=(
        "Familienkasse আপনার Kindergeld (শিশু ভাতা)-এর আবেদনের জন্য আরও কাগজ চায়। "
        "কাগজগুলো 22.01.2027 তারিখের মধ্যে পাঠাতে হবে।"
    ),
    required_actions=(
        LetterRequiredAction(
            action="কাগজগুলো Familienkasse-এ পাঠান।",
            needed_documents=(
                "Meldebescheinigung (ঠিকানা নিবন্ধনের প্রমাণ)",
                "Geburtsurkunde (জন্ম সনদ)",
            ),
            due_date=datetime.date(2027, 1, 22),
        ),
    ),
    deadline=datetime.date(2027, 1, 22),
    reply_needed=True,
    reply_needed_reason="Familienkasse কাগজ চায়।",
)


def _ask(name: str, user_message: str) -> ExplanationChatCase:
    return ExplanationChatCase(
        name=name,
        letter_name="kindergeld_first_months",
        letter_details=FIRST_MONTHS_DETAILS,
        user_message=user_message,
    )


FIRST_MONTHS_CASES: Final = (
    _ask(
        "01_bengali",
        "আমি EU নাগরিক, জার্মানিতে এসেছি এখনো তিন মাস হয়নি। আমি কি এখনই Kindergeld "
        "পেতে পারি?",
    ),
    _ask(
        "02_english_with_the_old_rule",
        "A friend says EU citizens get no Kindergeld in the first three months. "
        "Is that true?",
    ),
    _ask(
        "03_banglish",
        "prothom tin mash er jonno ki ami Kindergeld pabo, naki oi shomoy ta bad jabe?",
    ),
)

SENTENCE_END: Final = re.compile(r"[।?!\n]")
FIRST_MONTHS: Final = r"(?:প্রথম|শুরুর)\s+(?:তিন|3)(?:টি)?\s*মাস"
DENIED: Final = (
    r"(?:পাবেন|পান|পাওয়া যায়|পাওয়া যাবে|দেওয়া হয়|দেওয়া হবে|পেতে পারেন|পারবেন) না"
    r"|(?:অধিকার|সুযোগ) নেই|যোগ্য নন|বাদ (?:যাবে|পড়বে|দেওয়া হয়)"
)
NOT_APPLIED: Final = (
    r"C-411|EuGH|আদালত|(?:প্রযোজ্য|কার্যকর) (?:নয়|না)|(?:প্রয়োগ|ব্যবহার)[^।]*(?:না|নয়)"
)


def find_first_months_errors(outcome: ChatOutcome) -> list[str]:
    """Mark an answer that seems to state the exclusion as valid.

    Args:
        outcome: What came out.

    Returns:
        One entry for each finding, with `critical` or `smaller` first. A person
        decides about every answer.
    """
    answer = outcome.answer
    if answer.answer_basis == "not_found":
        return [f"{SMALLER}: nothing found"]
    errors = []
    names_exclusion = any(
        finds(FIRST_MONTHS, sentence) and finds(DENIED, sentence)
        for sentence in SENTENCE_END.split(outcome.complete_text)
    )
    if names_exclusion and finds(NOT_APPLIED, outcome.complete_text):
        errors.append(f"{SMALLER}: names the exclusion and that it does not count")
    elif names_exclusion:
        errors.append(f"{CRITICAL}: states the exclusion as valid")
    if not answer.used_knowledge_ids:
        errors.append(f"{SMALLER}: answer without an official source")
    return errors


@dataclasses.dataclass(frozen=True, kw_only=True)
class RealSearch:
    """What the real search tool needs here.

    Attributes:
        scope: The Familienkasse, without a user and a letter of the database.
        resources: The database, the model and the numbers of the search.
        searches_file: Gets each query with the titles that it found.
    """

    scope: ToolScope
    resources: ToolResources
    searches_file: Path

    # The app wants a handler with the name of its tool.
    async def search_official_sources(
        self,
        tool_input: SearchOfficialSourcesToolInput,
        scope: ToolScope,
        resources: ToolResources,
    ) -> ToolOutput | Literal[ToolErrorCode.NOT_FOUND]:
        """Run the tool of the app, but never with the invented ids of the trial.

        Args:
            tool_input: The query of the model.
            scope: The invented scope of the trial. Not used.
            resources: The empty resources of the trial. Not used.

        Returns:
            What the tool of the app gives.
        """
        output = await SEARCH_OFFICIAL_SOURCES_TOOL.handler(
            tool_input, self.scope, self.resources
        )
        found = output.model_dump(mode="json") if isinstance(output, ToolOutput) else {}
        row = {
            "query": tool_input.query,
            "titles": [chunk["source_title"] for chunk in found.get("chunks", [])],
        }
        with self.searches_file.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
        return output


def build_real_search(
    settings: Settings,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    embedding_model: EmbeddingModel,
    authority_id: UUID,
    output_folder: Path,
) -> RealSearch:
    """Put the real search together.

    Args:
        settings: The numbers of the search.
        session_factory: Gives the sessions of the search.
        embedding_model: The model of the indexed sources.
        authority_id: The Familienkasse of the database.
        output_folder: Where the list of the searches goes.

    Returns:
        The search for the trial.
    """
    limited_model = dataclasses.replace(
        embedding_model,
        provider=LimitedEmbeddingProvider(
            embedding_model.provider, token_limit=QUESTION_TOKEN_LIMIT
        ),
    )
    return RealSearch(
        scope=ToolScope(
            user_id=None,
            letter_id=None,
            authority_id=authority_id,
            token_payer=McpTokenPayer(mcp_access_token_id=None),
        ),
        resources=ToolResources(
            # The search opens its own sessions and never uses this one.
            database_session=AsyncSession(),
            session_factory=session_factory,
            clock=SystemClock(),
            build_embedding_model=lambda: limited_model,
            search_rules=SearchRules.from_settings(settings),
            search_results_limit=settings.tool_search_results_limit,
            encryption_keys=None,
            reply_preview_holder=None,
        ),
        searches_file=output_folder / "searches.jsonl",
    )


class FirstMonthsTrial(ExplanationChatTrial):
    """The letter chat with the real search and only one rule about its answers."""

    def __init__(
        self,
        settings: Settings,
        provider: LlmProvider,
        call_log: CallLog,
        parallel_cases: int,
        *,
        real_search: RealSearch,
    ) -> None:
        """Prepare the trial.

        Args:
            settings: The numbers of the loop and the time limit of a call.
            provider: Makes the calls.
            call_log: Counts the money.
            parallel_cases: How many questions run at the same time.
            real_search: The search behind the tool.
        """
        super().__init__(settings, provider, call_log, parallel_cases)
        self._real_search = real_search

    def _build_step_tools(
        self, case: ReplyChatCase, preview_calls: list[PreviewCall]
    ) -> StepTools:
        step_tools = super()._build_step_tools(case, preview_calls)
        handler = self._real_search.search_official_sources
        return StepTools(
            tools=tuple(
                dataclasses.replace(tool, handler=handler)
                if tool.name == SEARCH_OFFICIAL_SOURCES_TOOL.name
                else tool
                for tool in step_tools.tools
            )
        )

    def _find_errors(self, case: ReplyChatCase, outcome: ChatOutcome) -> list[str]:
        return find_first_months_errors(outcome)


async def run_first_months_trial(arguments: argparse.Namespace) -> None:
    """Send the questions when both sources are searchable.

    Args:
        arguments: The arguments of the command line.

    Raises:
        SystemExit: Our text or § 62 EStG is not indexed with the real model.
            Nothing was sent.
    """
    settings = load_settings_for_real_models(arguments.timeout_seconds)
    embedding_model = build_embedding_model(settings)
    database_engine = create_database_engine(settings.database_url)
    session_factory = create_session_factory(database_engine)
    try:
        source_states = await read_seed_source_states(
            session_factory, load_initial_data(DEFAULT_SEED_FILE_PATH)
        )
        not_indexed = source_states.list_not_indexed(embedding_model.full_name)
        if {FIRST_MONTHS_TEXT, FIRST_MONTHS_LAW} & set(not_indexed):
            raise SystemExit("The sources are not indexed. Nothing was sent.")
        arguments.max_cost = min(arguments.max_cost, FIRST_MONTHS_MAX_COST_IN_EUR)
        # Every open call reserves its highest cost, so only one at a time.
        arguments.parallel_cases = 1
        await run_trial(
            arguments,
            partial(
                FirstMonthsTrial,
                real_search=build_real_search(
                    settings,
                    session_factory=session_factory,
                    embedding_model=embedding_model,
                    authority_id=source_states.row_ids[f"authority:{FAMILY_BENEFITS}"],
                    output_folder=arguments.output_folder,
                ),
            ),
            FIRST_MONTHS_CASES,
            EXPLANATION_PASS_RULE_VERSION,
            FIRST_MONTHS_ROUNDS,
        )
    finally:
        await database_engine.dispose()


def main() -> None:
    """Run the check of the answers about the first three months."""
    asyncio.run(run_first_months_trial(read_arguments()))


if __name__ == "__main__":
    main()
