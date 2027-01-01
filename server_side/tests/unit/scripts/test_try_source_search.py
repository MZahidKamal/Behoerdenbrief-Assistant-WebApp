"""Unit tests: the check of the search counts right and stops in time (T-193).

No test makes a real call. The vectors come from a fake.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import allure
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.core.config import Settings
from app.core.date_and_time import SystemClock
from app.core.search_rules import SearchRules
from app.features.knowledge.ingestion_service import IngestionTools
from app.features.knowledge.repository import FoundChunk
from app.features.knowledge.retrieval import KnowledgeSearchResult, sort_for_reading
from app.features.knowledge.text_chunking import ChunkSizes
from app.initial_data_seed import load_initial_data
from app.integrations.crawler.fake import FakeWebCrawler
from app.integrations.embeddings.base import (
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingTaskType,
    EmbeddingText,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.malware_scanner.base import MalwareScanResult
from app.integrations.storage.fake import FakeStorageAdapter
from scripts import try_source_search
from scripts.source_search_questions import (
    FIRST_MONTHS_LAW,
    FIRST_MONTHS_TEXT,
    SEARCH_QUESTIONS,
    QuestionForm,
    SearchQuestion,
)
from scripts.try_source_search import (
    EXIT_ALL_INDEXED,
    EXIT_SOME_FAILED,
    EXIT_STILL_WORKING,
    EXIT_STOP_THE_WORKER,
    QUESTION_TOKEN_LIMIT,
    SEED_TOKEN_LIMIT,
    LimitedEmbeddingProvider,
    ListedChunk,
    QuestionResult,
    SeedSourceStates,
    TokenLimitReachedError,
    ask_question,
    build_report,
    describe_estimate,
    describe_indexing,
    estimate_law_pages,
    estimate_texts,
    find_broken_rules,
    is_text_read_before_law,
    wait_for_indexing,
)
from tests.support.knowledge_ingestion import (
    ObservedMalwareScanner,
    build_html,
    crawl_html,
)

pytestmark = [allure.feature("server"), allure.story("RAG §9")]

RIGHT = "source:jobcenter:text-termine"
WRONG = "source:jobcenter:sgb-2-22"
SEED = load_initial_data(DEFAULT_SEED_FILE_PATH)


def _create_question(
    form: QuestionForm = QuestionForm.EVERYDAY, *, right_source: str | None = RIGHT
) -> SearchQuestion:
    return SearchQuestion(
        authority="jobcenter",
        form=form,
        text="Erfundene Frage?",
        right_sources=frozenset({right_source} if right_source else set()),
    )


def _create_result(
    place: int | None,
    *,
    question: SearchQuestion | None = None,
    source_order: tuple[str, ...] = (),
    similarity: float = 0.7,
) -> QuestionResult:
    return QuestionResult(
        question=question or _create_question(),
        chunks=tuple(
            ListedChunk(
                source_key=RIGHT if number == place else WRONG,
                section_title=None,
                similarity=similarity,
            )
            for number in range(1, 7)
        ),
        source_order=source_order,
        is_weak=False,
    )


def _create_results(*counts: tuple[int | None, int]) -> list[QuestionResult]:
    return [_create_result(place) for place, count in counts for _ in range(count)]


def _create_query(text: str) -> EmbeddingRequest:
    return EmbeddingRequest(
        task_type=EmbeddingTaskType.RETRIEVAL_QUERY, texts=(EmbeddingText(text=text),)
    )


def _create_states(
    *states: tuple[str, str | None, str | None], input_tokens: int = 0
) -> SeedSourceStates:
    return SeedSourceStates(
        row_ids={},
        states={f"source:{number}": state for number, state in enumerate(states)},
        input_tokens=input_tokens,
        calls_without_count=0,
    )


def _create_tools(
    crawler: FakeWebCrawler, scanner: ObservedMalwareScanner
) -> IngestionTools:
    def refuse_model() -> EmbeddingModel:
        raise AssertionError("The estimate must not build a model.")

    return IngestionTools(
        storage_adapter=FakeStorageAdapter(),
        malware_scanner=scanner,
        web_crawler=crawler,
        build_embedding_model=refuse_model,
        chunk_sizes=ChunkSizes(target_tokens=500, max_tokens=800, overlap_tokens=75),
        clock=SystemClock(),
    )


def test_every_right_source_is_a_seed_source_of_its_authority() -> None:
    seed_keys = {
        source.seed_key: source.authority
        for source in (*SEED.text_blocks, *SEED.web_pages)
    }

    wrong_keys = [
        (question.text, key)
        for question in SEARCH_QUESTIONS
        for key in (*question.right_sources, question.nearest_source)
        if key is not None and seed_keys.get(key) != question.authority_key
    ]

    assert wrong_keys == []
    assert {FIRST_MONTHS_TEXT, FIRST_MONTHS_LAW} <= seed_keys.keys()


def test_every_text_has_three_questions_in_different_forms() -> None:
    wanted_forms = {
        QuestionForm.EVERYDAY,
        QuestionForm.LETTER_QUERY,
        QuestionForm.OTHER_WORDS,
    }

    forms_by_text = {
        text.seed_key: {
            question.form
            for question in SEARCH_QUESTIONS
            if text.seed_key in question.right_sources
        }
        for text in SEED.text_blocks
    }

    assert len(forms_by_text) == 21
    assert all(wanted_forms <= forms for forms in forms_by_text.values())


def test_question_list_has_the_wanted_number_of_each_form() -> None:
    counts = Counter(question.form for question in SEARCH_QUESTIONS)

    assert counts[QuestionForm.FIRST_MONTHS] == 4
    assert counts[QuestionForm.OTHER_LANGUAGE] == 5
    assert counts[QuestionForm.LAW_ONLY] >= 5
    assert counts[QuestionForm.WITHOUT_ANSWER] >= 12
    assert len({question.text for question in SEARCH_QUESTIONS}) == len(
        SEARCH_QUESTIONS
    )
    for question in SEARCH_QUESTIONS:
        has_no_answer = question.form == QuestionForm.WITHOUT_ANSWER
        assert has_no_answer == (not question.right_sources)
        # A person has named the source that comes nearest.
        assert has_no_answer == (question.nearest_source is not None)


def test_token_limit_is_enough_for_all_questions_sent_twice() -> None:
    character_count = sum(len(question.text) for question in SEARCH_QUESTIONS)

    assert 2 * character_count <= QUESTION_TOKEN_LIMIT


@pytest.mark.parametrize(
    ("counts", "broken_count"),
    [
        # Exactly 80 % at place 1 and exactly 95 % among the first four.
        (((1, 80), (4, 15), (None, 5)), 0),
        (((1, 79), (4, 16), (None, 5)), 1),
        (((1, 80), (4, 14), (None, 6)), 1),
        # Place 5 is not among the first four.
        (((1, 80), (4, 14), (5, 6)), 1),
        (((2, 100),), 1),
        (((None, 100),), 2),
        ((), 2),
    ],
)
def test_pass_rule_counts_the_places_exactly_at_the_limits(
    counts: tuple[tuple[int | None, int], ...], broken_count: int
) -> None:
    assert len(find_broken_rules(_create_results(*counts), [])) == broken_count


def test_questions_without_an_answer_do_not_count_for_the_places() -> None:
    results = _create_results((1, 20))
    question = _create_question(QuestionForm.WITHOUT_ANSWER, right_source=None)
    results += [_create_result(None, question=question) for _ in range(20)]

    assert find_broken_rules(results, []) == []


def test_one_source_that_is_not_indexed_breaks_the_rule() -> None:
    assert find_broken_rules(_create_results((1, 1)), [WRONG]) == [
        "1 seed sources are not indexed."
    ]


@pytest.mark.parametrize(
    ("source_order", "is_right"),
    [
        ((FIRST_MONTHS_TEXT, FIRST_MONTHS_LAW), True),
        ((FIRST_MONTHS_TEXT, WRONG, FIRST_MONTHS_LAW), True),
        ((FIRST_MONTHS_LAW, FIRST_MONTHS_TEXT), True),
        ((FIRST_MONTHS_LAW, WRONG, FIRST_MONTHS_TEXT), False),
        ((WRONG, FIRST_MONTHS_TEXT), True),
        ((FIRST_MONTHS_LAW,), False),
        ((), False),
    ],
)
def test_text_must_stand_before_or_directly_after_the_law(
    source_order: tuple[str, ...], is_right: bool
) -> None:
    question = _create_question(QuestionForm.FIRST_MONTHS)
    result = _create_result(1, question=question, source_order=source_order)

    assert is_text_read_before_law(source_order) is is_right
    assert (find_broken_rules([result], []) == []) is is_right


async def test_repeated_question_is_paid_only_once() -> None:
    fake = FakeEmbeddingProvider()
    provider = LimitedEmbeddingProvider(fake, token_limit=100)

    results = [
        await provider.embed_texts(_create_query("Frage"), "model") for _ in range(6)
    ]

    assert len(fake.received_requests) == 1
    assert len(set(results)) == 1
    # Five letters are two tokens for the fake.
    assert provider.used_tokens == 2


async def test_provider_sends_at_the_limit_and_stops_over_it() -> None:
    fake = FakeEmbeddingProvider()
    exact_provider = LimitedEmbeddingProvider(fake, token_limit=5)
    small_provider = LimitedEmbeddingProvider(fake, token_limit=4)

    await exact_provider.embed_texts(_create_query("Frage"), "model")
    with pytest.raises(TokenLimitReachedError):
        await small_provider.embed_texts(_create_query("Frage"), "model")

    assert len(fake.received_requests) == 1
    assert small_provider.used_tokens == 0


async def test_failed_call_counts_with_its_highest_number() -> None:
    fake = FakeEmbeddingProvider([EmbeddingProviderUnavailableError("down")])
    provider = LimitedEmbeddingProvider(fake, token_limit=9)

    with pytest.raises(EmbeddingProviderUnavailableError):
        await provider.embed_texts(_create_query("Frage"), "model")

    assert provider.used_tokens == 5
    with pytest.raises(TokenLimitReachedError):
        await provider.embed_texts(_create_query("Frage"), "model")


async def test_places_come_from_the_order_of_the_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange: the best chunks by score are B2, A1, B1. The search gives them in
    # reading order, so B1 would stand first.
    source_a, source_b = uuid4(), uuid4()
    best_chunks = [
        _create_found_chunk(source_b, position=2, similarity=0.6),
        _create_found_chunk(source_a, position=1, similarity=0.8),
        _create_found_chunk(source_b, position=1, similarity=0.5),
    ]
    asked_counts: list[int] = []

    async def search(
        _session_factory: object, *, chunk_count: int, **_options: object
    ) -> KnowledgeSearchResult:
        asked_counts.append(chunk_count)
        return KnowledgeSearchResult(
            chunks=tuple(sort_for_reading(best_chunks[:chunk_count])),
            is_weak=chunk_count != 4,
            has_searchable_source=True,
            embedding_tokens=1,
        )

    monkeypatch.setattr(try_source_search, "search_knowledge", search)

    # Act
    result = await ask_question(
        _create_question(),
        session_factory=async_sessionmaker(),
        row_ids={"authority:jobcenter": uuid4(), RIGHT: source_a, WRONG: source_b},
        embedding_model=EmbeddingModel(
            provider=FakeEmbeddingProvider(), provider_name="fake", model_name="model"
        ),
        search_rules=SearchRules.from_settings(Settings.model_construct()),
        now=datetime(2027, 1, 1, tzinfo=UTC),
    )

    # Assert
    assert asked_counts == [1, 2, 3, 4, 5, 6]
    assert [chunk.similarity for chunk in result.chunks] == [0.6, 0.8, 0.5]
    assert result.place == 2
    assert result.best_similarity == 0.8
    assert result.source_order == (WRONG, RIGHT)
    # The mark of the tool, which gets four chunks.
    assert result.is_weak is False


def _create_found_chunk(
    source_id: UUID, *, position: int, similarity: float
) -> FoundChunk:
    return FoundChunk(
        chunk_id=uuid4(),
        knowledge_source_id=source_id,
        source_title="Erfundener Titel",
        source_url=None,
        section_title=None,
        document_url=None,
        page_number=None,
        content=f"Erfundener Text {position}",
        chunk_position=position,
        similarity=similarity,
    )


def test_report_names_places_sums_and_both_similarity_groups() -> None:
    without_answer = _create_question(QuestionForm.WITHOUT_ANSWER, right_source=None)
    results = [
        *_create_results((1, 3), (5, 1)),
        _create_result(None, question=without_answer, similarity=0.55),
    ]

    report = build_report(results, [], used_tokens=1_000)

    assert "| jobcenter | 4 | 3 | 3 | 0 |" in report
    assert "| with an answer | 0.700 | 0.700 | 0.700 |" in report
    assert "| without an answer | 0.550 | 0.550 | 0.550 |" in report
    assert "| 0.60 | 0 of 4 | 1 of 1 |" in report
    assert "place: no answer" in report
    assert "Pass rule: NOT met." in report
    assert "0.00017 EUR" in report


@pytest.mark.parametrize(
    ("states", "input_tokens", "exit_code"),
    [
        ([("indexed", None, "a/b")], SEED_TOKEN_LIMIT - 1, EXIT_ALL_INDEXED),
        ([("indexed", None, "a/b")], SEED_TOKEN_LIMIT, EXIT_STOP_THE_WORKER),
        ([("pending", None, None)], SEED_TOKEN_LIMIT, EXIT_STOP_THE_WORKER),
        ([("indexed", None, "a/b"), ("pending", None, None)], 0, EXIT_STILL_WORKING),
        ([("processing", None, None)], 0, EXIT_STILL_WORKING),
        ([("failed", "fetch_failed", None)], 0, EXIT_SOME_FAILED),
        ([("missing", None, None)], 0, EXIT_SOME_FAILED),
        # One failed source is enough, also while another one still waits.
        ([("failed", None, None), ("pending", None, None)], 0, EXIT_SOME_FAILED),
    ],
)
def test_status_tells_the_loop_when_the_worker_must_stop(
    states: Sequence[tuple[str, str | None, str | None]],
    input_tokens: int,
    exit_code: int,
) -> None:
    source_states = _create_states(*states, input_tokens=input_tokens)

    assert describe_indexing(source_states)[1] == exit_code


def test_limit_of_the_seed_is_one_and_a_half_times_the_counted_tokens() -> None:
    assert SEED_TOKEN_LIMIT == 126_558


WAITING = _create_states(("pending", None, None), ("pending", None, None))
HALF_INDEXED = _create_states(("indexed", None, "a/b"), ("pending", None, None))
HALF_WORKING = _create_states(("indexed", None, "a/b"), ("processing", None, None))
ALL_INDEXED = _create_states(("indexed", None, "a/b"), ("indexed", None, "a/b"))
ONE_FAILED = _create_states(("failed", "fetch_failed", None), ("pending", None, None))
OVER_THE_LIMIT = _create_states(("pending", None, None), input_tokens=SEED_TOKEN_LIMIT)


@pytest.mark.parametrize(
    ("states_by_minute", "exit_code", "end_minute", "last_line"),
    [
        ({0: WAITING, 18: HALF_INDEXED, 30: ALL_INDEXED}, 0, 30, "All sources are"),
        ({0: WAITING, 5: OVER_THE_LIMIT}, 11, 5, "the limit of tokens is reached"),
        ({0: WAITING, 5: ONE_FAILED}, 12, 5, "source:0 (fetch_failed)"),
        # Before the first indexed source, nothing has to move.
        ({0: WAITING}, 14, 90, "90 minutes are over"),
        ({0: WAITING, 30: HALF_INDEXED}, 13, 50, "no source has changed for 20"),
        # The change one check before the limit starts the 20 minutes again.
        ({0: HALF_INDEXED, 19.75: HALF_WORKING}, 13, 39.75, "no source has changed"),
        ({0: HALF_INDEXED, 19.75: ALL_INDEXED}, 0, 19.75, "All sources are"),
    ],
)
async def test_waiting_ends_at_the_first_reason_and_names_it(
    states_by_minute: dict[float, SeedSourceStates],
    exit_code: int,
    end_minute: float,
    last_line: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Arrange: the time goes on only while the loop sleeps.
    now = 1_000.0

    async def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds

    async def read_states() -> SeedSourceStates:
        minute = (now - 1_000) / 60
        return states_by_minute[max(key for key in states_by_minute if key <= minute)]

    # Act
    result = await wait_for_indexing(read_states, sleep=sleep, read_seconds=lambda: now)

    # Assert
    assert result == exit_code
    assert (now - 1_000) / 60 == end_minute
    assert last_line in capsys.readouterr().out.splitlines()[-1]


def test_source_with_another_model_is_not_usable_for_the_search() -> None:
    source_states = _create_states(("indexed", None, "fake/model"))

    assert source_states.list_not_indexed() == []
    assert source_states.list_not_indexed("fake/model") == []
    assert source_states.list_not_indexed("real/model") == ["source:0"]


async def test_estimate_counts_every_text_without_a_model() -> None:
    tools = _create_tools(FakeWebCrawler({}), ObservedMalwareScanner())

    estimates = await estimate_texts(SEED, tools)

    assert len(estimates) == 21
    assert all(estimate.chunk_count >= 1 for estimate in estimates)
    assert sum(estimate.token_count for estimate in estimates) > 0
    text = describe_estimate(estimates, [], law_page_count=63, max_chunk_tokens=800)
    # 63 pages with six chunks of 3,200 characters, three for each token.
    assert "at most 378 chunks, 403200 tokens" in text


async def test_estimate_reads_each_law_page_once_and_only_when_clean(
    tmp_path: Path,
) -> None:
    # Arrange: one page belongs to two authorities, the other one is infected.
    shared_pages = [
        page for page in SEED.web_pages if page.source_url.endswith("84.html")
    ]
    infected_page = next(page for page in SEED.web_pages if page not in shared_pages)
    data = SEED.model_copy(update={"web_pages": [*shared_pages[:2], infected_page]})
    shared_address = shared_pages[0].source_url
    crawler = FakeWebCrawler(
        {
            shared_address: [crawl_html("Erfundener Absatz.", shared_address)],
            infected_page.source_url: [crawl_html("Böse.", infected_page.source_url)],
        }
    )
    scanner = ObservedMalwareScanner()
    scanner.results[build_html("Böse.")] = MalwareScanResult.INFECTED

    # Act
    tools = _create_tools(crawler, scanner)
    estimates = await estimate_law_pages(data, tools, tmp_path)

    # Assert
    assert [estimate.chunk_count for estimate in estimates] == [1, 1, 0]
    texts = [path.read_text("utf-8") for path in sorted(tmp_path.iterdir())]
    assert sorted(texts) == ["", "Erfundener Absatz."]
    assert len(scanner.clean_files) == 1


def test_script_refuses_to_run_in_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.setattr(try_source_search, "load_settings", _refuse_settings)

    for mode in (["estimate"], ["status"], ["wait"], ["search", "folder"]):
        with pytest.raises(SystemExit, match="does not run in CI"):
            try_source_search.main(mode)


def _refuse_settings(**_options: object) -> Settings:
    raise AssertionError("Nothing may be read.")


@pytest.mark.parametrize("provider_name", ["fake", None])
def test_search_refuses_every_provider_but_the_real_one(
    provider_name: Literal["fake"] | None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("CI", raising=False)
    settings = Settings.model_construct(llm_provider=provider_name)
    monkeypatch.setattr(try_source_search, "load_settings", lambda **_options: settings)
    output_folder = tmp_path / "out"

    with pytest.raises(SystemExit, match="needs LLM_PROVIDER=vertex_gemini"):
        try_source_search.main(["search", str(output_folder)])

    assert not output_folder.exists()
