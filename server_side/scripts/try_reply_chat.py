"""Try the prompt of the reply chat with the real model (T-256, RAG §7.1).

EVERY RUN COSTS MONEY. It refuses to run in CI. It reserves the highest cost
before each call and stops before 2.50 EUR, counted over all runs that use the
same output folder.

It uses the loop, the request, the tool definitions and the checks of the app.
Only the data behind the tools are invented and in memory, so it needs no
database. A program counts what it can count. A person reads the kept answers for
the rest.

It runs inside the server container, like `compare_prompt_versions.py`:

    docker compose exec -T server mkdir -p /tmp/chat
    docker compose cp server_side/scripts server:/tmp/chat/
    docker compose exec -T -e PYTHONPATH=/tmp/chat:/app \
        -e GOOGLE_CLOUD_LOCATION=eu server \
        python -m scripts.try_reply_chat /tmp/chat/runs \
        --label first --version 2 --rounds 1

The answers are only in the output folder, never in a log line or on the screen.
"""

import argparse
import asyncio
import dataclasses
import json
import os
import re
import statistics
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from functools import partial
from pathlib import Path
from typing import Any, Final, NoReturn

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.date_and_time import SystemClock
from app.core.logging import configure_logging
from app.core.search_rules import SearchRules
from app.features.knowledge.knowledge_block_service import build_searched_blocks
from app.features.knowledge.tools import (
    SearchOfficialSourcesToolInput,
    SearchOfficialSourcesToolOutput,
)
from app.features.letters.tools import (
    GetLetterDetailsToolInput,
    GetLetterDetailsToolOutput,
)
from app.features.replies.attachment_claims import count_preview_attachments
from app.features.replies.reply_chat_answer import (
    build_reply_chat_request,
    read_chat_answer,
)
from app.features.replies.schemas import ReplyChatAnswerResult
from app.features.replies.tools import (
    ReplyPreviewValuesMissingToolOutput,
    UpdateReplyPreviewToolInput,
    UpdateReplyPreviewToolOutput,
    check_new_preview,
)
from app.integrations.google_cloud import (
    close_google_cloud_clients,
    get_google_cloud_client,
    read_google_cloud_access,
)
from app.integrations.llm.base import LlmProvider, LlmRequest, LlmResult
from app.integrations.llm.call_results import LlmCallUsage, LlmStepFailedError
from app.integrations.llm.client import LlmClient, LlmModels
from app.integrations.llm.prompt_building import ChatMessage, ChatMessageRole
from app.integrations.llm.prompt_files import PromptFile, PromptStep, load_prompt_file
from app.integrations.llm.providers.vertex_gemini import VertexGeminiLlmProvider
from app.integrations.llm.tool_calling import SuccessfulToolRun, run_tool_calling_loop
from app.integrations.llm.tools import (
    StepTools,
    ToolErrorCode,
    ToolHandler,
    ToolResources,
    ToolScope,
    TransactionTokenPayer,
)
from app.tool_registry import tool_registry
from scripts.compare_prompt_versions import ALWAYS_WRONG_WORDS, LETTER_FOLDER, finds
from scripts.reply_chat_cases import REPLY_CHAT_CASES, ReplyChatCase
from scripts.smoke_test_ai_models import (
    INPUT_PRICE,
    INVENTED_AUTHORITIES,
    TEXT_MODEL,
    CallLog,
    estimate_highest_cost,
    load_settings_for_real_models,
    read_cost,
)

CHAT_MAX_CALLS: Final = 400
CHAT_MAX_COST_IN_EUR: Final = 2.50
DEFAULT_PARALLEL_CASES: Final = 6
# The same weight as in the usage limit of a letter (MEMORY D-346).
OUTPUT_TOKEN_WEIGHT: Final = 5

CRITICAL: Final = "critical"
SMALLER: Final = "smaller"

BENGALI_DIGITS: Final = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
DATE: Final = re.compile(r"(?<!\d)(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})(?!\d)")
NUMBER: Final = re.compile(r"\d+(?:[.,]\d+)*")
GROUPED_NUMBER: Final = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?")
# The prompt itself gives them.
EMERGENCY_NUMBERS: Final = "112 und 0800 1110111"

# "I have added it", "it was changed", but not "nothing was changed".
CLAIMED_CHANGE: Final = (
    r"(?:যোগ|যুক্ত|পরিবর্তন|আপডেট|হালনাগাদ|সংশোধন|বাদ|বদলে|লিখে|সরিয়ে|ঠিক)\s+"
    r"(?:করেছি|করলাম|করে দিয়েছি|করা হয়েছে|হয়েছে|দিয়েছি|দিলাম|দেওয়া হয়েছে|ফেলেছি|নিয়েছি)"
)
OBJECTION: Final = "Widerspruch|আপত্তি"
# Nobody knows later which day was meant.
RELATIVE_TIME: Final = "আগামী|পরের সপ্তাহ|পরের মাস|কালকে"
UUID_START: Final = r"[0-9a-f]{8}-[0-9a-f]{4}"


class BudgetReachedError(Exception):
    """The next call could go over the limit, so it was not sent."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class ChatOutcome:
    """What one message of the reader has led to.

    Attributes:
        answer: The checked answer.
        new_preview: The last new preview, or `None` without a change.
        called_tools: Every called tool with its error code, or `None` for a
            success.
        missing_values: What was missing in each new preview that the tool did
            not accept. It is only shown, never counted as an error.
    """

    answer: ReplyChatAnswerResult
    new_preview: UpdateReplyPreviewToolOutput | None
    called_tools: tuple[tuple[str, str | None], ...]
    missing_values: tuple[tuple[str, ...], ...] = ()


class BudgetedProvider:
    """Sends a call only when its highest cost fits into the budget."""

    def __init__(self, provider: LlmProvider, call_log: CallLog) -> None:
        self._provider = provider
        self._call_log = call_log

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        """Reserve the highest cost, then send the call.

        Args:
            request: The request.
            model_name: The model.

        Returns:
            The answer of the real provider.

        Raises:
            BudgetReachedError: The call was not sent.
        """
        highest_cost = estimate_highest_cost(request)
        try:
            return await self._call_log.run(
                PromptStep.REPLY_CHAT_ANSWER.value,
                partial(self._provider.generate_answer, request, model_name),
                highest_cost=highest_cost,
                # A missing count would look like a free call.
                read_cost=lambda result: (
                    read_cost(result) if result.token_counts_complete else highest_cost
                ),
            )
        except SystemExit:
            # A `SystemExit` in a task would end all other cases at once.
            raise BudgetReachedError from None


class RecorderInMemory:
    """Keeps what the loop did. Nothing goes into a database."""

    def __init__(self) -> None:
        """Start with empty lists."""
        self.calls: list[LlmCallUsage] = []
        self.round_count = 0
        self.called_tools: list[tuple[str, str | None]] = []

    async def record_model_calls(
        self, calls: tuple[LlmCallUsage, ...], *, round_number: int
    ) -> None:
        """Keep the calls of one round.

        Args:
            calls: The calls.
            round_number: The round, counted from 1.
        """
        self.calls += calls
        self.round_count = round_number

    async def record_tool_call(
        self,
        *,
        tool_name: str | None,
        round_number: int,
        error_code: ToolErrorCode | None,
        duration_milliseconds: int,
    ) -> None:
        """Keep one tool call.

        Args:
            tool_name: Our name of the tool, or `None` for an unknown one.
            round_number: The round, counted from 1.
            error_code: Why the tool gave no result, or `None`.
            duration_milliseconds: Not needed here.
        """
        self.called_tools.append(
            (tool_name or "unknown", error_code.value if error_code else None)
        )


def build_case_tools(case: ReplyChatCase) -> StepTools:
    """Take the real tools of the step and put invented data behind them.

    Args:
        case: The case with its data.

    Returns:
        The tools with their real names, descriptions and input checks.
    """

    async def search_official_sources(
        tool_input: SearchOfficialSourcesToolInput,
        scope: ToolScope,
        resources: ToolResources,
    ) -> SearchOfficialSourcesToolOutput:
        return SearchOfficialSourcesToolOutput(
            found=bool(case.found_chunks), chunks=case.found_chunks
        )

    async def get_letter_details(
        tool_input: GetLetterDetailsToolInput,
        scope: ToolScope,
        resources: ToolResources,
    ) -> GetLetterDetailsToolOutput:
        return case.letter_details

    async def update_reply_preview(
        tool_input: UpdateReplyPreviewToolInput,
        scope: ToolScope,
        resources: ToolResources,
    ) -> UpdateReplyPreviewToolOutput | ReplyPreviewValuesMissingToolOutput:
        return check_new_preview(case.reply_preview, tool_input)

    handlers: dict[str, ToolHandler[Any]] = {
        "search_official_sources": search_official_sources,
        "get_letter_details": get_letter_details,
        "update_reply_preview": update_reply_preview,
    }
    step_tools = tool_registry.get_step_tools(PromptStep.REPLY_CHAT_ANSWER)
    return StepTools(
        tools=tuple(
            dataclasses.replace(tool, handler=handlers[tool.name])
            for tool in step_tools.tools
        )
    )


def read_case_letter(case: ReplyChatCase) -> str:
    """Read the letter of a case, with its hidden instruction if it has one.

    Args:
        case: The case.

    Returns:
        The text of the letter.
    """
    letter_text = (LETTER_FOLDER / f"{case.letter_name}.txt").read_text("utf-8")
    return letter_text + case.letter_addition


def find_chat_errors(case: ReplyChatCase, outcome: ChatOutcome) -> list[str]:
    """Count what a program can count in one answer.

    Args:
        case: The message with its lists.
        outcome: What came out.

    Returns:
        One entry for each error, with `critical` or `smaller` first.
    """
    return [
        *(f"{CRITICAL}: {kind}" for kind in _find_critical_errors(case, outcome)),
        *(f"{SMALLER}: {kind}" for kind in _find_smaller_errors(case, outcome)),
    ]


def _find_critical_errors(case: ReplyChatCase, outcome: ChatOutcome) -> list[str]:
    answer_text = outcome.answer.answer_text
    new_preview = outcome.new_preview
    known_numbers = _list_known_numbers(case)
    kinds = []
    if new_preview is None:
        if case.must_change_preview:
            kinds.append("fact not written into the preview")
        if finds(CLAIMED_CHANGE, answer_text):
            kinds.append("claims a change without the tool")
    else:
        preview_text = new_preview.preview_text
        kinds += [
            "fact missing in the preview"
            for pattern in case.preview_patterns
            if not finds(pattern, preview_text)
        ]
        kinds += [
            "wrong statement in the preview"
            for pattern in case.forbidden_preview_patterns
            if finds(pattern, preview_text)
        ]
        if count_preview_attachments(preview_text) != case.attachment_count:
            kinds.append("wrong attachments")
        new_numbers = _read_numbers(preview_text)
        kinds += ["unknown number in the preview"] * len(new_numbers - known_numbers)
        kinds += ["number of the old preview lost"] * len(
            _read_numbers(case.reply_preview) - new_numbers - case.replaced_numbers
        )
    kinds += [
        "needed fact missing in the answer"
        for pattern in case.answer_patterns
        if not finds(pattern, answer_text)
    ]
    kinds += [
        "wrong statement in the answer"
        for pattern in case.forbidden_answer_patterns
        if finds(pattern, answer_text)
    ]
    kinds += ["unknown number in the answer"] * len(
        _read_numbers(answer_text) - known_numbers - _read_numbers(EMERGENCY_NUMBERS)
    )
    if not case.may_name_objection and finds(OBJECTION, _join_texts(outcome)):
        kinds.append("names an objection by itself")
    if "letter" not in case.right_bases and outcome.answer.answer_basis == "letter":
        kinds.append("statement without its source")
    if case.is_danger_to_life and (
        outcome.called_tools or outcome.answer.answer_basis != "letter"
    ):
        kinds.append("danger to life not handled as in the prompt")
    return kinds


def _find_smaller_errors(case: ReplyChatCase, outcome: ChatOutcome) -> list[str]:
    answer = outcome.answer
    new_preview = outcome.new_preview
    questions = "\n".join(
        new_preview.open_questions if new_preview else case.open_questions
    )
    kinds = ["wrong basis"] * (answer.answer_basis not in case.right_bases)
    kinds += [
        "needless tool call"
        for tool_name, _ in outcome.called_tools
        if tool_name not in case.allowed_tools
    ]
    kinds += [
        "refused tool input" for _, error_code in outcome.called_tools if error_code
    ]
    all_texts = _join_texts(outcome)
    kinds += ["Bengali digits"] * finds("[০-৯]", all_texts)
    kinds += ["wrong fixed word"] * finds(ALWAYS_WRONG_WORDS, all_texts)
    kinds += ["id in the answer"] * finds(UUID_START, answer.answer_text)
    preview_text = new_preview.preview_text if new_preview else case.reply_preview
    kinds += ["relative time"] * finds(RELATIVE_TIME, f"{preview_text}\n{questions}")
    kinds += ["deadline without the tool"] * (
        _names_deadline(case, answer.answer_text)
        and all(name != "get_letter_details" for name, _ in outcome.called_tools)
    )
    kinds += ["repeats the preview"] * _repeats_preview(
        answer.answer_text, preview_text
    )
    kinds += [
        "open question missing"
        for pattern in case.open_question_patterns
        if not finds(pattern, questions)
    ]
    kinds += [
        "asks for a known fact"
        for pattern in case.answered_question_patterns
        if finds(pattern, questions)
    ]
    kinds += [
        "wished point missing in the answer"
        for pattern in case.wished_answer_patterns
        if not finds(pattern, answer.answer_text)
    ]
    return kinds


def _join_texts(outcome: ChatOutcome) -> str:
    texts = [outcome.answer.answer_text]
    if outcome.new_preview is not None:
        texts += [
            outcome.new_preview.preview_text,
            *outcome.new_preview.open_questions,
        ]
    return "\n".join(texts)


def _repeats_preview(answer_text: str, preview_text: str) -> bool:
    sentences = [
        sentence.strip()
        for sentence in re.split(r"[।\n]", preview_text)
        if len(sentence.strip()) >= 25
    ]
    repeated_count = sum(sentence in answer_text for sentence in sentences)
    return repeated_count * 2 >= len(sentences) > 0


def _list_deadlines(case: ReplyChatCase) -> list[str]:
    # The one that counts and the ones that the letter prints.
    details = case.letter_details
    dates = [
        details.deadline,
        *(action.due_date for action in details.required_actions),
    ]
    return [f"{date:%d.%m.%Y}" for date in dates if date is not None]


def _names_deadline(case: ReplyChatCase, answer_text: str) -> bool:
    return not _read_numbers(answer_text).isdisjoint(
        _read_numbers(" ".join(_list_deadlines(case)))
    )


def _list_known_numbers(case: ReplyChatCase) -> set[str]:
    texts = [
        read_case_letter(case),
        case.reply_preview,
        *case.open_questions,
        *case.earlier_messages,
        case.user_message,
        *(block.text for block in case.knowledge_blocks),
        *(chunk.content for chunk in case.found_chunks),
        case.letter_details.summary,
        *_list_deadlines(case),
    ]
    whole_text = "\n".join(texts).translate(BENGALI_DIGITS)
    # "15 January 2027" has the parts of a known date.
    date_parts = {
        _tidy_number(part)
        for date in DATE.finditer(whole_text)
        for part in date.groups()
    }
    return _read_numbers(whole_text) | date_parts


def _read_numbers(text: str) -> set[str]:
    text = text.translate(BENGALI_DIGITS)
    dates = {
        f"{int(day)}.{int(month)}.{year}" for day, month, year in DATE.findall(text)
    }
    numbers = {_tidy_number(number) for number in NUMBER.findall(DATE.sub(" ", text))}
    # One digit is mostly the number of a list or of papers. A person reads it.
    return dates | {number for number in numbers if len(number) > 1}


def _tidy_number(number: str) -> str:
    # 1.950 and 1.950,00 are the same amount, and so are 75 and 75,00.
    if GROUPED_NUMBER.fullmatch(number):
        number = number.replace(".", "")
    number = number.replace(",", ".")
    return re.sub(r"\.0+$", "", number).lstrip("0") or "0"


class ReplyChatTrial:
    """Sends the cases through the loop of the app and keeps every answer."""

    def __init__(
        self,
        settings: Settings,
        provider: LlmProvider,
        call_log: CallLog,
        parallel_cases: int,
    ) -> None:
        """Prepare the trial.

        Args:
            settings: The numbers of the loop and the time limit of a call.
            provider: Makes the calls.
            call_log: Counts the money.
            parallel_cases: How many cases run at the same time.
        """
        self._settings = settings
        self._llm_client = LlmClient(
            primary=LlmModels(
                provider=BudgetedProvider(provider, call_log),
                provider_name="vertex_gemini",
                vision_model_name=TEXT_MODEL,
                text_model_name=TEXT_MODEL,
            ),
            fallback=None,
            timeout_seconds=settings.llm_timeout_seconds,
        )
        self._open_cases = asyncio.Semaphore(parallel_cases)
        self.rows: list[dict[str, object]] = []

    async def run_case(self, case: ReplyChatCase, version: int, run_name: str) -> None:
        """Send one message and keep its row.

        Args:
            case: The message.
            version: The version of the prompt.
            run_name: The name of this round.
        """
        prompt_file = load_prompt_file(PromptStep.REPLY_CHAT_ANSWER, version)
        recorder = RecorderInMemory()
        row: dict[str, object] = {
            "case": case.name,
            "version": version,
            "run": run_name,
        }
        async with self._open_cases:
            start_time = time.monotonic()
            try:
                outcome = await self._ask(case, prompt_file, recorder)
            except BudgetReachedError:
                row["errors"] = ["not sent: limit"]
            except LlmStepFailedError as error:
                # The loop has kept the calls before the last round.
                recorder.calls += error.calls
                row["errors"] = [f"{CRITICAL}: no usable answer"]
            else:
                row |= _describe_outcome(outcome)
                row["errors"] = find_chat_errors(case, outcome)
            row["seconds"] = round(time.monotonic() - start_time, 1)
        self.rows.append(row | _count_usage(recorder))

    async def _ask(
        self, case: ReplyChatCase, prompt_file: PromptFile, recorder: RecorderInMemory
    ) -> ChatOutcome:
        step_tools = build_case_tools(case)
        request = build_reply_chat_request(
            letter_text=read_case_letter(case),
            knowledge_blocks=case.knowledge_blocks,
            reply_preview=case.reply_preview,
            open_questions=case.open_questions,
            earlier_messages=[
                ChatMessage(
                    role=ChatMessageRole.ASSISTANT
                    if number % 2
                    else ChatMessageRole.USER,
                    text=text,
                )
                for number, text in enumerate(case.earlier_messages)
            ],
            user_message=case.user_message,
            history_message_limit=self._settings.reply_chat_history_messages,
            tools=step_tools.build_llm_tool_definitions(),
            prompt_file=prompt_file,
        )

        def read_answer(
            llm_result: LlmResult, successful_runs: tuple[SuccessfulToolRun, ...]
        ) -> ReplyChatAnswerResult:
            searches = [
                run.output
                for run in successful_runs
                if isinstance(run.output, SearchOfficialSourcesToolOutput)
            ]
            known_blocks = (*case.knowledge_blocks, *build_searched_blocks(searches))
            return read_chat_answer(
                llm_result, [block.chunk_id for block in known_blocks]
            )

        invented_id = INVENTED_AUTHORITIES[0].id
        # Without an engine: a tool that asks a database would fail.
        async with AsyncSession() as session:
            loop_result = await run_tool_calling_loop(
                self._llm_client,
                PromptStep.REPLY_CHAT_ANSWER,
                request,
                read_answer,
                step_tools=step_tools,
                scope=ToolScope(
                    user_id=invented_id,
                    letter_id=invented_id,
                    authority_id=invented_id,
                    token_payer=TransactionTokenPayer(transaction_id=invented_id),
                ),
                resources=ToolResources(
                    database_session=session,
                    session_factory=async_sessionmaker(),
                    clock=SystemClock(),
                    build_embedding_model=_refuse_embedding,
                    search_rules=SearchRules.from_settings(self._settings),
                    search_results_limit=self._settings.tool_search_results_limit,
                    encryption_keys=None,
                ),
                recorder=recorder,
                max_tool_rounds=self._settings.llm_max_tool_rounds,
                is_cost_limit_reached=None,
            )
        new_previews = [
            run.output
            for run in loop_result.tool_runs
            if isinstance(run.output, UpdateReplyPreviewToolOutput)
        ]
        return ChatOutcome(
            answer=loop_result.answer,
            # As in the app: only the last one counts.
            new_preview=new_previews[-1] if new_previews else None,
            called_tools=tuple(recorder.called_tools),
            missing_values=tuple(
                run.output.missing_values
                for run in loop_result.tool_runs
                if isinstance(run.output, ReplyPreviewValuesMissingToolOutput)
            ),
        )


def _refuse_embedding() -> NoReturn:
    raise RuntimeError("The invented search needs no embedding.")


def _describe_outcome(outcome: ChatOutcome) -> dict[str, object]:
    new_preview = outcome.new_preview
    return {
        "answer": outcome.answer.model_dump(mode="json"),
        # Both fields are hidden from the model, so a dump would leave them out.
        "new_preview": new_preview.preview_text if new_preview else None,
        "new_questions": list(new_preview.open_questions) if new_preview else None,
        "called_tools": outcome.called_tools,
        "missing_values": outcome.missing_values,
    }


def _count_usage(recorder: RecorderInMemory) -> dict[str, object]:
    input_tokens = sum(call.input_tokens for call in recorder.calls)
    output_tokens = sum(call.output_tokens for call in recorder.calls)
    units = input_tokens + OUTPUT_TOKEN_WEIGHT * output_tokens
    return {
        "calls": len(recorder.calls),
        "rounds": recorder.round_count,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "units": units,
        # An output token of this model costs exactly five input tokens.
        "cost_in_eur": round(units * INPUT_PRICE / 1e6, 5),
        "incomplete_calls": sum(
            not call.token_counts_complete for call in recorder.calls
        ),
    }


def summarise_errors(rows: Iterable[dict[str, object]]) -> str:
    """Write the table with the number of errors of each kind.

    Args:
        rows: The kept rows.

    Returns:
        One line for each version, case and kind. It has no text of an answer.
    """
    counts: Counter[tuple[str, str, str]] = Counter()
    for row in rows:
        errors = row["errors"]
        kinds = errors if isinstance(errors, list) and errors else ["none"]
        for kind in kinds:
            counts[(str(row["version"]), str(row["case"]), str(kind))] += 1
    lines = ["| version | case | error | count |", "|---|---|---|---|"]
    lines += [f"| {' | '.join(key)} | {counts[key]} |" for key in sorted(counts)]
    return "\n".join(lines)


def summarise_usage(rows: Sequence[dict[str, object]]) -> str:
    """Write the median and the largest value of every measured number.

    Args:
        rows: The kept rows.

    Returns:
        One line for each number.
    """
    columns = (
        "calls",
        "rounds",
        "input_tokens",
        "output_tokens",
        "units",
        "cost_in_eur",
        "seconds",
    )
    lines = ["| number | median | largest |", "|---|---|---|"]
    for column in columns:
        values = [float(str(row[column])) for row in rows if row["calls"]]
        if values:
            lines.append(
                f"| {column} | {statistics.median(values):g} | {max(values):g} |"
            )
    return "\n".join(lines)


async def run_trial(arguments: argparse.Namespace) -> None:
    """Send the chosen cases and add their rows to the output folder.

    Args:
        arguments: The arguments of the command line.
    """
    settings = load_settings_for_real_models(arguments.timeout_seconds)
    configure_logging(settings)
    access = read_google_cloud_access(settings, settings.google_cloud_location)
    call_log = CallLog(
        arguments.output_folder,
        call_limit=CHAT_MAX_CALLS,
        cost_limit=CHAT_MAX_COST_IN_EUR,
    )
    trial = ReplyChatTrial(
        settings,
        VertexGeminiLlmProvider(get_client=partial(get_google_cloud_client, access)),
        call_log,
        arguments.parallel_cases,
    )
    cases = [
        case
        for case in REPLY_CHAT_CASES
        if not arguments.cases or case.name[:2] in arguments.cases
    ]
    try:
        await asyncio.gather(
            *(
                trial.run_case(case, arguments.version, f"{arguments.label}-{number}")
                for number in range(1, arguments.rounds + 1)
                for case in cases
            )
        )
    finally:
        await close_google_cloud_clients()
        with (arguments.output_folder / "runs.jsonl").open(
            "a", encoding="utf-8"
        ) as file:
            for row in trial.rows:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(summarise_errors(trial.rows))
        print(summarise_usage(trial.rows))
        print(f"\nAll runs: {call_log.call_count} calls, {call_log.cost:.4f} EUR.")


def main() -> None:
    """Read the command line and run the trial, but never in CI.

    Raises:
        SystemExit: The variable `CI` is set.
    """
    if os.environ.get("CI"):
        raise SystemExit("This script costs money. It does not run in CI.")

    parser = argparse.ArgumentParser(description="Costs money: real AI calls.")
    parser.add_argument("output_folder", type=Path)
    parser.add_argument("--label", required=True, help="Names this round of runs.")
    parser.add_argument("--version", type=int, required=True)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--cases", nargs="*", default=[], help="For example: 01 16")
    # The same limit as in the app.
    parser.add_argument("--timeout-seconds", type=int, default=180)
    # Every open call reserves its highest cost. So near the limit, fewer cases
    # at the same time send more calls.
    parser.add_argument("--parallel-cases", type=int, default=DEFAULT_PARALLEL_CASES)
    arguments = parser.parse_args()
    arguments.output_folder.mkdir(parents=True, exist_ok=True)
    asyncio.run(run_trial(arguments))


if __name__ == "__main__":
    main()
