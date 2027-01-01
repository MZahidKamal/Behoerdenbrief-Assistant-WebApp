"""Check the search in the seed sources with the real embedding model (T-193, RAG §9).

It has four modes. None of them runs in CI, and none changes the database:

- `estimate` is free. It cuts the seed sources into chunks with the code of the app and
  counts the tokens. With `--with-law-pages` it also reads the law pages and keeps their
  text, so a person can check the expected answers before the first paid call. Then it
  needs the malware scanner, which only a worker container can reach.
- `status` is free. It says once how far the indexing is and what it has cost.
- `wait` is free. It repeats `status` until all sources are indexed, or until the worker
  must stop: at the limit of tokens, after a failed source, when nothing moves, or after
  90 minutes. The worker has no limit of its own, so the next command must stop it.
- `search` COSTS MONEY, but less than one cent. It asks every question of
  `source_search_questions.py` with the real search of the app.

The pass rule. Nobody changes it, a question or a right source after the first paid
call. A wrong expectation is reported, and it still counts:

- every seed source is `indexed`, with the model of the search;
- a right source is at place 1 for at least 80 % and among the first four for at least
  95 % of the questions with an answer;
- for each of the four questions about Kindergeld in the first three months, our text is
  among the first four, and the model reads it before § 62 EStG or directly after it.

The similarities only help to choose `RETRIEVAL_MIN_SIMILARITY` later (T-354).

It runs inside the server container. Only `search` needs the real provider, and the
command must name it:

    docker compose exec -T server mkdir -p /tmp/search
    docker compose cp server_side/scripts server:/tmp/search/
    docker compose exec -T -e PYTHONPATH=/tmp/search:/app \
        -e LLM_PROVIDER=vertex_gemini server \
        python -m scripts.try_source_search search /tmp/search/first
"""

import argparse
import asyncio
import dataclasses
import json
import os
import statistics
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Sequence
from contextlib import aclosing
from datetime import datetime
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.core.config import Settings, load_settings
from app.core.database import (
    create_database_engine,
    create_session_factory,
    open_read_only_snapshot,
)
from app.core.date_and_time import SystemClock
from app.core.search_rules import SearchRules
from app.features.initial_data.repository import list_recorded_row_ids
from app.features.knowledge.constants import IndexingStatus
from app.features.knowledge.document_reading import (
    read_html_document,
    read_text_document,
)
from app.features.knowledge.embedding import embed_chunks
from app.features.knowledge.ingestion_service import IngestionTools
from app.features.knowledge.models import KnowledgeSource
from app.features.knowledge.repository import FoundChunk
from app.features.knowledge.retrieval import search_knowledge
from app.features.knowledge.tasks import build_ingestion_tools
from app.features.knowledge.text_chunking import TextChunk
from app.features.transactions.models import TokenUsage
from app.initial_data_seed import InitialData, load_initial_data
from app.integrations.crawler.base import (
    CrawledDocument,
    CrawledDocumentKind,
    CrawlFailedError,
)
from app.integrations.embeddings.base import (
    EmbeddingProvider,
    EmbeddingRequest,
    EmbeddingResult,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel, build_embedding_model
from app.integrations.google_cloud import close_google_cloud_clients
from app.integrations.malware_scanner.base import MalwareScanResult
from scripts.smoke_test_ai_models import EMBEDDING_PRICE
from scripts.source_search_questions import (
    FIRST_MONTHS_LAW,
    FIRST_MONTHS_TEXT,
    SEARCH_QUESTIONS,
    QuestionForm,
    SearchQuestion,
)

# The letter reading gets six chunks, the tool of the chat and of MCP gets four.
LISTED_CHUNKS: Final = 6
TOP_CHUNKS: Final = 4

FIRST_PLACE_PERCENT: Final = 80
TOP_PLACES_PERCENT: Final = 95

# The questions have about 5,000 characters, and no language here needs more than one
# token for a character. Our code sends a failed call once more.
QUESTION_TOKEN_LIMIT: Final = 12_000
# Counted with `estimate --with-law-pages` on 1 January 2027: 21 texts and 63 pages.
COUNTED_SEED_TOKENS: Final = 84_372
# One and a half times this number.
SEED_TOKEN_LIMIT: Final = COUNTED_SEED_TOKENS * 3 // 2
MAX_CHUNKS_OF_A_LAW_PAGE: Final = 6

# The exit codes of `status` and `wait`. Only 0 means that all is well.
EXIT_ALL_INDEXED: Final = 0
EXIT_STILL_WORKING: Final = 10
EXIT_STOP_THE_WORKER: Final = 11
EXIT_SOME_FAILED: Final = 12
EXIT_NOTHING_MOVES: Final = 13
EXIT_TOO_LONG: Final = 14

SECONDS_BETWEEN_CHECKS: Final = 15
# Counts only after the first source is indexed: the job for stuck work sends the first
# sources 15 to 20 minutes after the seed.
MAX_MINUTES_WITHOUT_A_CHANGE: Final = 20
MAX_MINUTES_IN_ALL: Final = 90

REAL_PROVIDER: Final = "vertex_gemini"
RESULT_FILE_NAME: Final = "results.json"


class TokenLimitReachedError(Exception):
    """The next call could go over the limit. It was not sent."""


class LimitedEmbeddingProvider:
    """Counts the tokens, stops before the limit, and pays each request only once.

    The same question is searched with one to six places. Its vector stays the same, so
    a repeated request gets the kept answer.

    Attributes:
        used_tokens: The tokens until now. A call without an answer counts with its
            highest number.
    """

    def __init__(self, provider: EmbeddingProvider, *, token_limit: int) -> None:
        """Wrap a provider.

        Args:
            provider: Makes the calls.
            token_limit: The highest number of tokens for all calls together.
        """
        self._provider = provider
        self._token_limit = token_limit
        self._kept_results: dict[EmbeddingRequest, EmbeddingResult] = {}
        self.used_tokens = 0

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        """Give the kept answer, or send the request when the limit allows it.

        Args:
            request: The texts.
            model_name: The model.

        Returns:
            The answer of the provider.

        Raises:
            TokenLimitReachedError: The call was not sent.
            EmbeddingProviderError: The call has failed.
        """
        if request in self._kept_results:
            return self._kept_results[request]
        highest_tokens = sum(
            len(text.text) + len(text.title or "") for text in request.texts
        )
        if self.used_tokens + highest_tokens > self._token_limit:
            raise TokenLimitReachedError("The limit of tokens is reached.")
        # First the worst case, so a broken call never looks free.
        self.used_tokens += highest_tokens
        result = await self._provider.embed_texts(request, model_name)
        if result.input_tokens > 0:
            self.used_tokens += result.input_tokens - highest_tokens
        self._kept_results[request] = result
        return result


@dataclasses.dataclass(frozen=True, kw_only=True)
class ListedChunk:
    """One found chunk, without its text.

    Attributes:
        source_key: The seed key of its source, or its title without a seed key.
        section_title: The section inside the source.
        similarity: How near it is to the question.
    """

    source_key: str
    section_title: str | None
    similarity: float


@dataclasses.dataclass(frozen=True, kw_only=True)
class QuestionResult:
    """What the search gave for one question.

    Attributes:
        question: The question.
        chunks: The best six chunks, the best one first.
        source_order: The sources of the first four chunks, as the model reads them.
        is_weak: Whether the tool would say "found nothing".
    """

    question: SearchQuestion
    chunks: tuple[ListedChunk, ...]
    source_order: tuple[str, ...]
    is_weak: bool

    @property
    def place(self) -> int | None:
        """The place of the first chunk of a right source, from 1 on."""
        for place, chunk in enumerate(self.chunks, start=1):
            if chunk.source_key in self.question.right_sources:
                return place
        return None

    @property
    def best_similarity(self) -> float:
        """The best similarity of the first four chunks. The app compares this one."""
        return max((chunk.similarity for chunk in self.chunks[:TOP_CHUNKS]), default=-1)


async def ask_question(
    question: SearchQuestion,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    row_ids: dict[str, UUID],
    embedding_model: EmbeddingModel,
    search_rules: SearchRules,
    now: datetime,
) -> QuestionResult:
    """Search the answer of one question with the real search.

    The search gives its chunks in reading order, not in the order of their scores. But
    the best three are always the best two and one more. So the chunk that is new with
    one more place stands at this place.

    Args:
        question: The question.
        session_factory: Gives the sessions of the search.
        row_ids: The row id of every seed key.
        embedding_model: The model. Its provider must keep its answers.
        search_rules: The numbers of the search.
        now: The current time.

    Returns:
        The best chunks with their places.
    """
    source_keys = {row_id: seed_key for seed_key, row_id in row_ids.items()}

    def find_source_key(chunk: FoundChunk) -> str:
        return source_keys.get(chunk.knowledge_source_id, chunk.source_title)

    listed_chunks: dict[UUID, ListedChunk] = {}
    source_order: tuple[str, ...] = ()
    is_weak = True
    for chunk_count in range(1, LISTED_CHUNKS + 1):
        search_result = await search_knowledge(
            session_factory,
            authority_id=row_ids[question.authority_key],
            search_queries=[question.text],
            chunk_count=chunk_count,
            embedding_model=embedding_model,
            search_rules=search_rules,
            now=now,
        )
        for chunk in search_result.chunks:
            listed_chunks.setdefault(
                chunk.chunk_id,
                ListedChunk(
                    source_key=find_source_key(chunk),
                    section_title=chunk.section_title,
                    similarity=chunk.similarity,
                ),
            )
        if chunk_count == TOP_CHUNKS:
            is_weak = search_result.is_weak
            source_order = tuple(
                dict.fromkeys(find_source_key(chunk) for chunk in search_result.chunks)
            )
    return QuestionResult(
        question=question,
        chunks=tuple(listed_chunks.values()),
        source_order=source_order,
        is_weak=is_weak,
    )


def is_text_read_before_law(source_order: Sequence[str]) -> bool:
    """Check the order of our text and § 62 EStG, whose exclusion no longer counts.

    Args:
        source_order: The sources as the model reads them.

    Returns:
        Whether our text is there and stands before the law or directly after it.
    """
    if FIRST_MONTHS_TEXT not in source_order:
        return False
    if FIRST_MONTHS_LAW not in source_order:
        return True
    return (
        source_order.index(FIRST_MONTHS_TEXT)
        <= source_order.index(FIRST_MONTHS_LAW) + 1
    )


def find_broken_rules(
    results: Sequence[QuestionResult], sources_not_indexed: Sequence[str]
) -> list[str]:
    """Apply the pass rule.

    Args:
        results: The result of every question.
        sources_not_indexed: The seed keys of the sources that are not usable.

    Returns:
        One sentence for each broken part. An empty list means that the rule is met.
    """
    broken_rules = []
    if sources_not_indexed:
        broken_rules.append(f"{len(sources_not_indexed)} seed sources are not indexed.")

    places = [result.place for result in results if result.question.right_sources]
    for top_place, needed_percent in (
        (1, FIRST_PLACE_PERCENT),
        (TOP_CHUNKS, TOP_PLACES_PERCENT),
    ):
        good_count = sum(place is not None and place <= top_place for place in places)
        # Whole numbers, so exactly at the limit is never lost to a rounding.
        if not places or good_count * 100 < needed_percent * len(places):
            broken_rules.append(
                f"A right source is among the first {top_place} for {good_count} of "
                f"{len(places)} questions, needed are {needed_percent} %."
            )

    broken_rules += [
        f"Our text does not stand before or beside § 62 EStG: {result.question.text}"
        for result in results
        if result.question.form == QuestionForm.FIRST_MONTHS
        and not is_text_read_before_law(result.source_order)
    ]
    return broken_rules


def _build_sum_table(
    results: Iterable[QuestionResult], name: str, read_group: Callable[..., str]
) -> list[str]:
    places: dict[str, list[int | None]] = {}
    for result in results:
        if result.question.right_sources:
            places.setdefault(read_group(result.question), []).append(result.place)
    lines = [
        f"| {name} | questions | place 1 | first {TOP_CHUNKS} | not in the first "
        f"{LISTED_CHUNKS} |",
        "|---|---|---|---|---|",
    ]
    for group, group_places in places.items():
        found_places = [place for place in group_places if place is not None]
        lines.append(
            f"| {group} | {len(group_places)} | {found_places.count(1)} | "
            f"{sum(place <= TOP_CHUNKS for place in found_places)} | "
            f"{group_places.count(None)} |"
        )
    return [*lines, ""]


def _build_similarity_table(results: Sequence[QuestionResult]) -> list[str]:
    with_answer = [
        result.best_similarity for result in results if result.question.right_sources
    ]
    without_answer = [
        result.best_similarity
        for result in results
        if not result.question.right_sources
    ]
    lines = ["| group | lowest | median | highest |", "|---|---|---|---|"]
    for name, values in (
        ("with an answer", with_answer),
        ("without an answer", without_answer),
    ):
        if values:
            lines.append(
                f"| {name} | {min(values):.3f} | {statistics.median(values):.3f} | "
                f"{max(values):.3f} |"
            )
    lines += [
        "",
        "| limit | with an answer, but weak | without an answer, and weak |",
        "|---|---|---|",
    ]
    for hundredths in range(50, 82, 2):
        limit = hundredths / 100
        lines.append(
            f"| {limit:.2f} | {sum(value < limit for value in with_answer)} of "
            f"{len(with_answer)} | {sum(value < limit for value in without_answer)} "
            f"of {len(without_answer)} |"
        )
    return [*lines, ""]


def build_report(
    results: Sequence[QuestionResult],
    sources_not_indexed: Sequence[str],
    used_tokens: int,
) -> str:
    """Write the whole report. The questions are invented, so it may be shown.

    Args:
        results: The result of every question.
        sources_not_indexed: The seed keys of the sources that are not usable.
        used_tokens: The paid tokens of the questions.

    Returns:
        The report as Markdown.
    """
    lines = []
    for result in results:
        question = result.question
        place = result.place or ("-" if question.right_sources else "no answer")
        lines += [
            f"{question.text} ({question.authority}, {question.form})",
            f"  place: {place}, weak: {'yes' if result.is_weak else 'no'}",
            *(
                f"  {number}. {chunk.similarity:.3f} {chunk.source_key}"
                f"{' <- right' if chunk.source_key in question.right_sources else ''}"
                for number, chunk in enumerate(result.chunks, start=1)
            ),
            "",
        ]
    lines += _build_sum_table(results, "authority", lambda asked: asked.authority)
    lines += _build_sum_table(results, "form", lambda asked: asked.form)
    lines += _build_similarity_table(results)

    broken_rules = find_broken_rules(results, sources_not_indexed)
    lines.append(f"Pass rule: {'NOT met' if broken_rules else 'met'}.")
    lines += [f"- {broken_rule}" for broken_rule in broken_rules]
    lines += [f"- not indexed: {seed_key}" for seed_key in sources_not_indexed]
    lines.append(
        f"Tokens of the questions: {used_tokens}, "
        f"{used_tokens * EMBEDDING_PRICE / 1e6:.5f} EUR."
    )
    return "\n".join(lines)


@dataclasses.dataclass(frozen=True, kw_only=True)
class SeedSourceStates:
    """How far the indexing of the seed sources is.

    Attributes:
        row_ids: The row id of every seed key.
        states: The status, the error code and the model of each seed source.
        input_tokens: The tokens that the worker has saved for these sources.
        calls_without_count: How many runs had a call without a token count.
    """

    row_ids: dict[str, UUID]
    states: dict[str, tuple[str, str | None, str | None]]
    input_tokens: int
    calls_without_count: int

    @property
    def open_count(self) -> int:
        """How many sources still wait or are read now."""
        open_statuses = {IndexingStatus.PENDING, IndexingStatus.PROCESSING}
        return sum(status in open_statuses for status, _, _ in self.states.values())

    def list_not_indexed(self, model_name: str | None = None) -> list[str]:
        """List the seed sources that the search cannot use.

        Args:
            model_name: The full name of the model of the search, or `None` to check
                only the status.

        Returns:
            Their seed keys.
        """
        return [
            seed_key
            for seed_key, (status, _, source_model) in self.states.items()
            if status != IndexingStatus.INDEXED
            or (model_name is not None and source_model != model_name)
        ]


async def read_seed_source_states(
    session_factory: async_sessionmaker[AsyncSession], initial_data: InitialData
) -> SeedSourceStates:
    """Read the state of every source of the seed file. It changes nothing.

    Args:
        session_factory: Gives the session.
        initial_data: The seed file. A source that is not in the database counts as
            `missing`.

    Returns:
        The states and the paid tokens.
    """
    async with open_read_only_snapshot(session_factory) as session:
        row_ids = await list_recorded_row_ids(session)
        seed_keys = [
            source.seed_key
            for source in (*initial_data.text_blocks, *initial_data.web_pages)
        ]
        source_ids = [row_ids[key] for key in seed_keys if key in row_ids]
        rows = {
            row.id: (row.indexing_status, row.error_code, row.embedding_model)
            for row in await session.execute(
                select(
                    KnowledgeSource.id,
                    KnowledgeSource.indexing_status,
                    KnowledgeSource.error_code,
                    KnowledgeSource.embedding_model,
                ).where(KnowledgeSource.id.in_(source_ids))
            )
        }
        token_row = (
            await session.execute(
                select(
                    func.coalesce(func.sum(TokenUsage.input_tokens), 0),
                    func.count().filter(~TokenUsage.token_counts_complete),
                ).where(TokenUsage.knowledge_source_id.in_(source_ids))
            )
        ).one()
    missing_state = ("missing", None, None)
    return SeedSourceStates(
        row_ids=row_ids,
        states={
            key: rows.get(row_ids[key], missing_state)
            if key in row_ids
            else missing_state
            for key in seed_keys
        },
        input_tokens=int(token_row[0]),
        calls_without_count=int(token_row[1]),
    )


def describe_indexing(source_states: SeedSourceStates) -> tuple[str, int]:
    """Say how far the worker is and whether it must stop.

    Args:
        source_states: The states of the seed sources.

    Returns:
        The text and the exit code for the loop that waits.
    """
    counts = Counter(
        f"{status} ({error_code})" if error_code else status
        for status, error_code, _ in source_states.states.values()
    )
    text = (
        f"{', '.join(f'{name}: {counts[name]}' for name in sorted(counts))}. "
        f"Tokens: {source_states.input_tokens} of {SEED_TOKEN_LIMIT}, "
        f"{source_states.input_tokens * EMBEDDING_PRICE / 1e6:.4f} EUR, "
        f"runs without a full count: {source_states.calls_without_count}."
    )
    if source_states.input_tokens >= SEED_TOKEN_LIMIT:
        return (
            f"{text}\nSTOP THE WORKER: the limit of tokens is reached.",
            EXIT_STOP_THE_WORKER,
        )
    # One failed source is enough, also while others still wait.
    bad_sources = [
        f"{seed_key} ({error_code or status})"
        for seed_key, (status, error_code, _) in source_states.states.items()
        if status in {IndexingStatus.FAILED, "missing"}
    ]
    if bad_sources:
        return (
            f"{text}\nSTOP THE WORKER: {len(bad_sources)} sources are failed or "
            f"missing: {', '.join(bad_sources)}.",
            EXIT_SOME_FAILED,
        )
    if source_states.open_count:
        return text, EXIT_STILL_WORKING
    return f"{text}\nAll sources are indexed.", EXIT_ALL_INDEXED


async def wait_for_indexing(
    read_states: Callable[[], Awaitable[SeedSourceStates]],
    *,
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    read_seconds: Callable[[], float] = time.monotonic,
) -> int:
    """Check again and again, and say why the waiting ends. It stops no worker.

    The caller must stop the worker after every end, also after a crash of this loop.

    Args:
        read_states: Reads the states of the seed sources.
        sleep: Waits some seconds.
        read_seconds: A clock that never goes back.

    Returns:
        The exit code. Only `EXIT_ALL_INDEXED` means that all is well.
    """
    started_at = changed_at = read_seconds()
    last_states: dict[str, tuple[str, str | None, str | None]] | None = None
    while True:
        source_states = await read_states()
        now = read_seconds()
        text, exit_code = describe_indexing(source_states)
        if source_states.states != last_states:
            last_states = source_states.states
            changed_at = now
            print(f"minute {(now - started_at) / 60:.1f}: {text}", flush=True)
        elif exit_code != EXIT_STILL_WORKING:
            print(text, flush=True)
        if exit_code != EXIT_STILL_WORKING:
            return exit_code

        if now - started_at >= MAX_MINUTES_IN_ALL * 60:
            print(f"STOP THE WORKER: {MAX_MINUTES_IN_ALL} minutes are over.")
            return EXIT_TOO_LONG
        has_indexed_source = any(
            status == IndexingStatus.INDEXED
            for status, _, _ in source_states.states.values()
        )
        if has_indexed_source and now - changed_at >= MAX_MINUTES_WITHOUT_A_CHANGE * 60:
            print(
                "STOP THE WORKER: no source has changed for "
                f"{MAX_MINUTES_WITHOUT_A_CHANGE} minutes."
            )
            return EXIT_NOTHING_MOVES
        await sleep(SECONDS_BETWEEN_CHECKS)


@dataclasses.dataclass(frozen=True, kw_only=True)
class SourceEstimate:
    """What one seed source needs.

    Attributes:
        seed_key: The source.
        chunk_count: How many chunks the app makes of it.
        token_count: The tokens with three characters for each token.
    """

    seed_key: str
    chunk_count: int
    token_count: int


async def _count_source(
    seed_key: str, chunks: Sequence[TextChunk], authority_name: str, title: str
) -> SourceEstimate:
    # The fake counts more tokens than our own estimate, and it sends nothing.
    embedded_texts = await embed_chunks(
        FakeEmbeddingProvider(),
        "estimate",
        chunks,
        authority_name=authority_name,
        source_title=title,
    )
    return SourceEstimate(
        seed_key=seed_key,
        chunk_count=len(chunks),
        token_count=embedded_texts.input_tokens,
    )


def _list_authority_names(initial_data: InitialData) -> dict[str, str]:
    return {
        authority.seed_key: authority.display_name
        for authority in initial_data.authorities
    }


async def estimate_texts(
    initial_data: InitialData, tools: IngestionTools
) -> list[SourceEstimate]:
    """Count the chunks and tokens of our own texts, without any call.

    Args:
        initial_data: The seed file.
        tools: The sizes of the chunks.

    Returns:
        One estimate for each text.
    """
    authority_names = _list_authority_names(initial_data)
    return [
        await _count_source(
            text.seed_key,
            read_text_document(text.text_content, tools.chunk_sizes).chunks,
            authority_names[text.authority],
            text.title,
        )
        for text in initial_data.text_blocks
    ]


async def estimate_law_pages(
    initial_data: InitialData, tools: IngestionTools, text_folder: Path
) -> list[SourceEstimate]:
    """Read every law page once, count it, and keep its text for a person.

    Several authorities name the same page. It is fetched only once here.

    Args:
        initial_data: The seed file.
        tools: The crawler, the scanner and the sizes of the chunks.
        text_folder: Where the texts go. It exists.

    Returns:
        One estimate for each web page of the seed file that could be read.
    """
    authority_names = _list_authority_names(initial_data)
    chunks_by_address: dict[str, tuple[TextChunk, ...]] = {}
    estimates = []
    for page in initial_data.web_pages:
        if page.source_url not in chunks_by_address:
            chunks, problem = await _read_law_page(page.source_url, tools)
            chunks_by_address[page.source_url] = chunks
            if problem:
                print(f"{page.seed_key}: {problem}")
            file_name = page.seed_key.removeprefix("source:").replace(":", "_")
            (text_folder / f"{file_name}.txt").write_text(
                "\n\n".join(chunk.content for chunk in chunks), encoding="utf-8"
            )
        estimates.append(
            await _count_source(
                page.seed_key,
                chunks_by_address[page.source_url],
                authority_names[page.authority],
                page.title,
            )
        )
    return estimates


async def _read_law_page(
    address: str, tools: IngestionTools
) -> tuple[tuple[TextChunk, ...], str | None]:
    page: CrawledDocument | None = None
    linked_pdf_count = 0
    try:
        async with aclosing(tools.web_crawler.crawl_page(address)) as documents:
            async for document in documents:
                if page is None and isinstance(document, CrawledDocument):
                    page = document
                else:
                    linked_pdf_count += 1
    except CrawlFailedError as error:
        return (), f"not read, {error.reason}"
    if page is None or page.kind != CrawledDocumentKind.HTML:
        return (), "not read, no HTML page"
    # As in the app: nothing reads a file before its scan is clean.
    scan_result = await tools.malware_scanner.scan_file(page.content)
    if scan_result != MalwareScanResult.CLEAN:
        return (), f"not read, scan: {scan_result}"
    read_document = read_html_document(
        page.content,
        page.charset,
        tools.chunk_sizes,
        address=address,
        # Only for a log line.
        knowledge_source_id=uuid4(),
    )
    problem = f"{linked_pdf_count} linked PDFs, NOT counted" if linked_pdf_count else ""
    return read_document.chunks, problem or None


def describe_estimate(
    texts: Sequence[SourceEstimate],
    law_pages: Sequence[SourceEstimate],
    *,
    law_page_count: int,
    max_chunk_tokens: int,
) -> str:
    """Write the numbers of the estimate.

    Args:
        texts: The estimates of our texts.
        law_pages: The estimates of the law pages, or nothing when none was read.
        law_page_count: How many law pages the seed file has.
        max_chunk_tokens: The largest chunk, with four characters for each token.

    Returns:
        The chunks, the tokens and the costs.
    """
    groups = [("our texts", len(texts), texts)]
    if law_pages:
        groups.append(("law pages", len(law_pages), law_pages))
    lines = [
        f"{estimate.seed_key}: {estimate.chunk_count} chunks, "
        f"{estimate.token_count} tokens"
        for _, _, estimates in groups
        for estimate in estimates
    ]
    total_tokens = 0
    for name, source_count, estimates in groups:
        tokens = sum(estimate.token_count for estimate in estimates)
        total_tokens += tokens
        lines.append(
            f"{name}: {source_count} sources, "
            f"{sum(estimate.chunk_count for estimate in estimates)} chunks, "
            f"{tokens} tokens"
        )
    if not law_pages:
        # Three characters for each token, as in the other numbers.
        tokens = (
            law_page_count * MAX_CHUNKS_OF_A_LAW_PAGE * max_chunk_tokens * 4 + 2
        ) // 3
        total_tokens += tokens
        lines.append(
            f"law pages: {law_page_count} sources, not read, at most "
            f"{law_page_count * MAX_CHUNKS_OF_A_LAW_PAGE} chunks, {tokens} tokens"
        )
    character_count = sum(len(question.text) for question in SEARCH_QUESTIONS)
    lines += [
        f"all sources: {total_tokens} tokens, "
        f"{total_tokens * EMBEDDING_PRICE / 1e6:.4f} EUR, "
        f"limit {SEED_TOKEN_LIMIT} tokens, "
        f"{SEED_TOKEN_LIMIT * EMBEDDING_PRICE / 1e6:.4f} EUR",
        f"questions: {len(SEARCH_QUESTIONS)}, at most {character_count} tokens, "
        f"limit {QUESTION_TOKEN_LIMIT} tokens, "
        f"{QUESTION_TOKEN_LIMIT * EMBEDDING_PRICE / 1e6:.4f} EUR",
    ]
    return "\n".join(lines)


async def run_search(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    embedding_model: EmbeddingModel,
    settings: Settings,
    initial_data: InitialData,
    output_folder: Path,
    questions: Sequence[SearchQuestion] = SEARCH_QUESTIONS,
    token_limit: int = QUESTION_TOKEN_LIMIT,
) -> str:
    """Ask every question and write the report. This costs money.

    Args:
        session_factory: Gives the sessions.
        embedding_model: The model of the settings.
        settings: The numbers of the search.
        initial_data: The seed file.
        output_folder: Where the results go. It holds no result yet.
        questions: The questions.
        token_limit: The highest number of tokens for all questions.

    Returns:
        The report.

    Raises:
        SystemExit: There is a result already, a source still waits, or the limit of
            tokens is reached. The first two have sent nothing.
    """
    # The first result counts. A second one must not replace it quietly.
    result_file = output_folder / RESULT_FILE_NAME
    if result_file.exists():
        raise SystemExit("This folder has a result already. Nothing was sent.")
    source_states = await read_seed_source_states(session_factory, initial_data)
    if source_states.open_count or not source_states.row_ids:
        raise SystemExit("The seed sources are not ready. Nothing was sent.")

    provider = LimitedEmbeddingProvider(
        embedding_model.provider, token_limit=token_limit
    )
    limited_model = dataclasses.replace(embedding_model, provider=provider)
    now = SystemClock().now()
    try:
        results = [
            await ask_question(
                question,
                session_factory=session_factory,
                row_ids=source_states.row_ids,
                embedding_model=limited_model,
                search_rules=SearchRules.from_settings(settings),
                now=now,
            )
            for question in questions
        ]
    except TokenLimitReachedError:
        raise SystemExit(
            f"Stopped at the limit of {token_limit} tokens. "
            f"Used: {provider.used_tokens}."
        ) from None

    sources_not_indexed = source_states.list_not_indexed(embedding_model.full_name)
    report = build_report(results, sources_not_indexed, provider.used_tokens)
    rows = [
        {
            "authority": result.question.authority,
            "form": result.question.form,
            "question": result.question.text,
            "right_sources": sorted(result.question.right_sources),
            "place": result.place,
            "is_weak": result.is_weak,
            "source_order": result.source_order,
            "chunks": [dataclasses.asdict(chunk) for chunk in result.chunks],
        }
        for result in results
    ]
    result_file.write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (output_folder / "report.md").write_text(report, encoding="utf-8")
    return report


async def _run_estimate(arguments: argparse.Namespace, settings: Settings) -> int:
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    tools = build_ingestion_tools(settings)
    law_pages: list[SourceEstimate] = []
    if arguments.with_law_pages:
        arguments.with_law_pages.mkdir(parents=True, exist_ok=True)
        law_pages = await estimate_law_pages(
            initial_data, tools, arguments.with_law_pages
        )
    print(
        describe_estimate(
            await estimate_texts(initial_data, tools),
            law_pages,
            law_page_count=len(initial_data.web_pages),
            max_chunk_tokens=settings.chunk_max_tokens,
        )
    )
    return 0


async def _run_with_database(arguments: argparse.Namespace, settings: Settings) -> int:
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)
    database_engine = create_database_engine(settings.database_url)
    session_factory = create_session_factory(database_engine)
    try:
        if arguments.mode == "status":
            text, exit_code = describe_indexing(
                await read_seed_source_states(session_factory, initial_data)
            )
            print(text)
            return exit_code
        if arguments.mode == "wait":
            return await wait_for_indexing(
                lambda: read_seed_source_states(session_factory, initial_data)
            )
        print(
            await run_search(
                session_factory=session_factory,
                embedding_model=build_embedding_model(settings),
                settings=settings,
                initial_data=initial_data,
                output_folder=arguments.output_folder,
            )
        )
        return 0
    finally:
        await close_google_cloud_clients()
        await database_engine.dispose()


def main(raw_arguments: Sequence[str] | None = None) -> int:
    """Read the command line and run one mode, but never in CI.

    Args:
        raw_arguments: The words after the program name; `None` reads `sys.argv`.

    Returns:
        The exit code.

    Raises:
        SystemExit: The variable `CI` is set, or `search` has no real provider.
    """
    if os.environ.get("CI"):
        raise SystemExit("This script costs money. It does not run in CI.")

    parser = argparse.ArgumentParser(description="Check the search of the seed.")
    modes = parser.add_subparsers(dest="mode", required=True)
    estimate_parser = modes.add_parser("estimate", help="Free: count the tokens.")
    estimate_parser.add_argument(
        "--with-law-pages",
        type=Path,
        metavar="FOLDER",
        help="Also fetch the law pages, and keep their texts in this folder.",
    )
    modes.add_parser("status", help="Free: how far the indexing is.")
    modes.add_parser("wait", help="Free: check until the worker must stop.")
    search_parser = modes.add_parser("search", help="COSTS MONEY: ask the questions.")
    search_parser.add_argument("output_folder", type=Path)
    arguments = parser.parse_args(raw_arguments)

    settings = load_settings(environment_file=None)
    if arguments.mode == "estimate":
        return asyncio.run(_run_estimate(arguments, settings))
    if arguments.mode == "search":
        # The fake has vectors without a meaning, so its result would say nothing.
        if settings.llm_provider != REAL_PROVIDER:
            raise SystemExit(f"`search` needs LLM_PROVIDER={REAL_PROVIDER}.")
        arguments.output_folder.mkdir(parents=True, exist_ok=True)
    return asyncio.run(_run_with_database(arguments, settings))


if __name__ == "__main__":
    raise SystemExit(main())
